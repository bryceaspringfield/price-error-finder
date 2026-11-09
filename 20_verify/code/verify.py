#!/usr/bin/env python3
"""Check that each deal the site lists is still up on the store's own page (Bryce, 2026-11-09).

For each deal the site publishes (first seen in the last 14 days, one product at one price), the job follows the post's link to the
store page, reads the page, and writes one row of 10_deals/output/items.sqlite's `verify` table:

- active:     the page loads and shows the deal price (or a lower one), with no "unavailable" or "sold out" notice
- changed:    the page loads and shows a higher price; `price` holds the price seen
- gone:       the page answers 404 or 410, or says the item is unavailable, sold out, or no longer offered
- unverified: every cell of the grid drew a bot check or an error, or the page states no price; `note` says which
- n/a:        the deal names no store page (a fare, a bank bonus, a forum post)

A page is fetched through the egress pool (wb_gate, which paces each site and egress pair at the broker's limits and pauses a pair at
its first refusal) and, on a refusal or bot check, again on the next cell of the /quality grid: another egress, then another TLS
client (curl_cffi as Chrome, Safari, or Firefox, or plain HTTP with a Firefox User-Agent), on up to EGRESS_TRIES egresses. A refusal is recorded with
ratelimit.record, and a bot check marks the egress blocked for that site. The order of clients per host is learned from the
`verify_cells` table (successes first). Deals checked within RECHECK_H hours are skipped; a gone deal is not checked again.

    verify.py [--limit N] [--host HOST] [--dry]
"""
import json, os, re, sqlite3, sys, threading, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '10_deals' / 'code'))
sys.path.insert(0, '/home/baspring/.claude/skills/efficiency')
import wb_gate                                    # noqa: E402
from ratelimit import record                      # noqa: E402
from product import prices, single_product        # noqa: E402
import links                                      # noqa: E402
from curl_cffi import requests as creq            # noqa: E402

DB = ROOT / '10_deals' / 'output' / 'items.sqlite'
DAYS = 14
RECHECK_H = 4
EGRESS_TRIES = 3     # egresses a page gets, each with every client, before it stays unverified
WORKERS = 32          # 2026-11-09: threads wait on the broker's pacing, not on the CPU; the broker's per-pair limits bind first
FF = 'Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0'
# Grid probe 2026-11-09 (20_verify/output/grid_*.tsv): Amazon answered curl_cffi as Chrome and plain HTTP 10 of 12 each, but Safari's
# fingerprint drew its CAPTCHA page 8 of 12; dealnews, Ben's Bargains, Slickdeals, and The Flight Deal answered every client.
CLIENTS = {'cffi_chrome': ('chrome', None), 'plain_ff_ua': (None, FF), 'cffi_firefox': ('firefox', None), 'cffi_safari': ('safari', None)}
SOCIAL = re.compile(r'(^|\.)(facebook|twitter|x|instagram|whatsapp|t\.me|youtube|pinterest|linkedin|tiktok|reddit|google|apple|wp|gravatar|wordpress)\.(com|me|org)$', re.I)
NO_STORE = re.compile(r'(^|\.)(reddit\.com|doctorofcredit\.com|theflightdeal\.com|fly4free\.com|albert\.com|getsavewise\.com)$')
from verify_parse import BOT_RX, CHALLENGE_URL, POST_HOSTS, blocked, judge, redirect_target   # noqa: E402
DB_LOCK = threading.RLock()   # one connection serves every thread; sqlite3 needs the calls serialized


def ensure(con):
    con.execute('''CREATE TABLE IF NOT EXISTS verify(link TEXT PRIMARY KEY, url TEXT, status TEXT, price REAL, checked REAL,
                   egress TEXT, client TEXT, tries INTEGER, note TEXT)''')
    con.execute('''CREATE TABLE IF NOT EXISTS verify_cells(host TEXT, client TEXT, ok INTEGER, blocked INTEGER, PRIMARY KEY(host, client))''')


def targets(con, host=None):
    """The deals export_site.py publishes, with the URL to check: (link, url, deal price)."""
    since = time.time() - DAYS * 86400
    done = {l: (s, c) for l, s, c in con.execute('SELECT link, status, checked FROM verify')}
    out = []
    for link, feed, title, summary, deal in con.execute('SELECT link, feed, title, summary, deal FROM items WHERE first_seen >= ?', (since,)):
        price, _ = prices(title, summary)
        if not single_product(title, price):
            continue
        st, at = done.get(link, (None, 0))
        if st in ('gone', 'n/a') or time.time() - (at or 0) < RECHECK_H * 3600:
            continue
        url = deal or link
        if host and host not in url:
            continue
        out.append((link, url, price))
    return out


def client_order(con, host):
    with DB_LOCK:
        stats = {c: (ok, bl) for c, ok, bl in con.execute('SELECT client, ok, blocked FROM verify_cells WHERE host=?', (host,))}
    return sorted(CLIENTS, key=lambda c: (-(stats.get(c, (0, 0))[0] - stats.get(c, (0, 0))[1]), list(CLIENTS).index(c)))


def note_cell(con, host, client, ok):
    with DB_LOCK:
        con.execute('INSERT OR IGNORE INTO verify_cells VALUES(?,?,0,0)', (host, client))
        con.execute('UPDATE verify_cells SET %s = %s + 1 WHERE host=? AND client=?' % (('ok',) * 2 if ok else ('blocked',) * 2), (host, client))
        con.commit()


def fetch(con, url, data=None):
    """Fetch through the grid, following script and meta-refresh redirects (dealnews forwards with location.replace); return
    (status, final url, text, egress, client, tries), or (None, url, note, '', '', tries) when every cell failed."""
    tries = 0
    for _ in range(5):
        res = fetch1(con, url, data)
        tries += res[5]
        st, final, text = res[0], res[1], res[2]
        if st != 200 or len(text) > 20000:
            return res[:5] + (tries,)
        nxt = redirect_target(text)
        if not nxt:
            return res[:5] + (tries,)
        nxt = urllib.parse.urljoin(final, nxt.replace('&amp;', '&'))
        url, data = links.unwrap(nxt) or nxt, None
    return res[:5] + (tries,)


def fetch1(con, url, data=None):
    """One page through the grid: the broker grants an egress, and every client tries on that egress before the next egress.
    A site often refuses one TLS fingerprint and answers another on the same address (Slickdeals' click links refused curl_cffi's
    Chrome and answered its Safari, 2026-11-09), so an egress is reported blocked for the site only once every client has drawn a
    challenge there; a 429 or 503 is reported as such (the broker pauses the pair), and any other refusal as its plain status."""
    host = urllib.parse.urlsplit(url).hostname or ''
    cell = host + ('/click' if '/click' in urllib.parse.urlsplit(url).path else '')   # click links take other clients than pages
    route = host + ('/click' if '/click' in url else '/page')
    order = client_order(con, cell)
    last, tries = 'no answer', 0
    for _ in range(EGRESS_TRIES):
        addr, px, challenged = None, None, 0
        for client in order:
            imp, ua = CLIENTS[client]
            t0 = time.time()
            with wb_gate.gate(url, route=route, egress=addr) as g:   # addr None: the pool picks; then the same egress for each client
                t1 = time.time()
                if addr is None:
                    addr, px = g.egress, (g.proxy or None)
                tries += 1
                try:
                    kw = dict(timeout=40, allow_redirects=True, proxies={'http': px, 'https': px} if px else None)
                    if not imp:
                        kw['headers'] = {'User-Agent': ua}
                    r = creq.post(url, data=data, impersonate=imp, **kw) if data else creq.get(url, impersonate=imp, **kw)
                    text = r.text[:4_000_000]
                except Exception as e:
                    g.done('timeout' if 'imeout' in type(e).__name__ else 'error')
                    last = 'error %s' % type(e).__name__
                    break                      # a dead tunnel: the next egress
                if os.environ.get('VERIFY_TRACE'):
                    print('  trace %s %s %d wait %.1fs fetch %.1fs %s' % (client, addr, r.status_code, t1 - t0, time.time() - t1, r.url[:70]), flush=True)
                if not blocked(r.status_code, r.url, text):
                    g.done(r.status_code)
                    note_cell(con, cell, client, True)
                    return r.status_code, r.url, text, addr or 'node', client, tries
                challenge = bool(BOT_RX.search(text[:300000]) or CHALLENGE_URL.search(r.url or ''))
                challenged += challenge
                if r.status_code in (429, 503):
                    g.done(r.status_code)
                elif challenge and challenged == len(order):
                    g.done('blocked')          # every client drew the challenge on this egress
                else:
                    g.done(r.status_code if r.status_code != 200 else 'challenge')
                record(host, r.status_code, note='price_errors verify, %s via %s' % (client, addr or 'node'))
                note_cell(con, cell, client, False)
                last = 'bot check or refusal %d (%s)' % (r.status_code, client)
                if r.status_code in (429, 503):
                    break                      # the site's rate refusal: the broker pauses this pair; the next egress
    return None, url, last, '', '', tries


def store_link(con, url):
    """The store page a post or click link leads to: (store url, None) or (None, note), with the fetch's egress, client, and tries."""
    host = (urllib.parse.urlsplit(url).hostname or '').lower()
    m = re.search(r'camelcamelcamel\.com/product/([A-Z0-9]{10})', url)
    if m:
        return 'https://www.amazon.com/dp/' + m.group(1), None
    if host.endswith('slickdeals.net') and '/f/' in url:
        st, final, text, *_ = fetch(con, url)
        if st != 200:
            return None, 'thread: ' + (text if st is None else 'HTTP %s' % st)
        m = re.search(r'(https://slickdeals\.net/click\?trd=Get[^"\'\s<]+)', text) or re.search(r'(https://slickdeals\.net/click\?[^"\'\s<]+)', text)
        return (m.group(1).replace('&amp;', '&'), None) if m else (None, 'thread names no store link')
    if host.endswith('bensbargains.com') and '/bargain/' in url:
        st, final, text, *_ = fetch(con, url)
        m = re.search(r'name="clicktrack-params"[^>]*value="([^"]+)"', text or '') if st == 200 else None
        if not m:
            return None, 'bargain page: ' + ('no store form' if st == 200 else str(text if st is None else st))
        return ('POST https://coupons.bensbargains.com/redirects/clickTrack ' + html_unescape(m.group(1))), None
    if host.endswith('dansdeals.com'):
        st, final, text, *_ = fetch(con, url)
        body = text[text.find('class="td-post-content'):][:6000] if 'class="td-post-content' in (text or '') else ''   # the post's own text; the sidebar links other deals
        c = next((h for h in links.hrefs(body) if h.startswith('http') and not SOCIAL.search(urllib.parse.urlsplit(h).netloc)
                  and 'dansdeals.com' not in h and not re.search(r'\.(jpg|png|webp|gif|css|js)(\?|$)', h, re.I)
                  and (links.REDIRECTORS.search(urllib.parse.urlsplit(h).netloc) or re.search(r'amazon\.|walmart\.|target\.|bestbuy\.|ebay\.|'
                  r'costco\.|homedepot\.|lowes\.|newegg\.|woot\.|kohls\.|macys\.|nike\.|adidas\.', h))), None) if st == 200 else None
        return (c, None) if c else (None, 'post names no store link')
    return url, None


def html_unescape(x):
    import html
    return html.unescape(x)


def check(con, link, url, deal):
    with DB_LOCK:
        prev = con.execute('SELECT url FROM verify WHERE link=?', (link,)).fetchone()
    if prev and prev[0] and not POST_HOSTS.search((urllib.parse.urlsplit(prev[0]).hostname or '').lower()) \
            and not links.REDIRECTORS.search((urllib.parse.urlsplit(prev[0]).hostname or '').lower()):
        url = prev[0]          # the store page found on an earlier check; the post and click links are not fetched again
    host = (urllib.parse.urlsplit(url).hostname or '').lower()
    if NO_STORE.search(host):
        return link, url, 'n/a', None, '', '', 0, 'no store page'
    url, why = store_link(con, links.unwrap(url) or url)
    if url is None:
        return link, link, 'unverified', None, '', '', 0, why
    data = None
    if url.startswith('POST '):
        _, url, q = url.split(' ', 2)
        data = {'clicktrack-params': q}
    st, final, text, eg, cl, n = fetch(con, url, data)
    if st is None:
        return link, url, 'unverified', None, eg, cl, n, text
    final = links.clean(final)
    fh = urllib.parse.urlsplit(final).netloc.lower()
    if links.REDIRECTORS.search(fh) or POST_HOSTS.search(fh):
        return link, final, 'unverified', None, eg, cl, n, 'stopped before the store page'
    status, seen, why = judge(st, text, deal)
    return link, final, status, seen, eg, cl, n, why


def main():
    con = sqlite3.connect(str(DB), timeout=120, check_same_thread=False)
    ensure(con)
    host = sys.argv[sys.argv.index('--host') + 1] if '--host' in sys.argv else None
    todo = targets(con, host)
    if '--limit' in sys.argv:
        todo = todo[:int(sys.argv[sys.argv.index('--limit') + 1])]
    print('%d deals to check' % len(todo), flush=True)
    t0, counts, lock = time.time(), {}, DB_LOCK

    def one(t):
        row = check(con, *t)
        with lock:
            counts[row[2]] = counts.get(row[2], 0) + 1
            if '--dry' in sys.argv:
                print(row[2], row[3], row[4], row[5], row[6], row[7], '|', row[1][:100], flush=True)
            else:
                con.execute('INSERT OR REPLACE INTO verify VALUES(?,?,?,?,?,?,?,?,?)',
                            (row[0], row[1], row[2], row[3], time.time(), row[4], row[5], row[6], row[7]))
                con.commit()
        return row

    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(one, todo))
    print('checked %d deals in %.0f s: %s' % (len(todo), time.time() - t0, json.dumps(counts)), flush=True)


if __name__ == '__main__':
    main()
