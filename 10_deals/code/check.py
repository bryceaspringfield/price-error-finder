#!/usr/bin/env python3
"""Hourly price-error check: read public deal and fare feeds, score each new item, mail one digest.

Usage: check.py [--probe] [--no-mail]
  --probe    print each feed's HTTP status and item count, store nothing, mail nothing
  --no-mail  store and score, print the digest to stdout instead of mailing it
"""
import concurrent.futures as cf
import os
import email.utils
import html
import re
import sqlite3
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import bikes
import links

ROOT = Path(__file__).resolve().parents[2]
FEEDS = ROOT / '10_deals' / 'input' / 'feeds.tsv'
DB = ROOT / '10_deals' / 'output' / 'items.sqlite'
STATUS = ROOT / '10_deals' / 'output' / 'status.txt'
MAIL_TO = (ROOT / '00_common' / 'input' / 'mail_to').read_text().strip()  # the recipient lives outside the repository
UA = 'linux:price-errors-digest:0.1 (personal hourly RSS reader)'
DIGEST_HOUR = 8              # one digest a day, at the first hourly run at or after 08:00 ET
MAX_AGE_H = 72               # items older than this at first sight are stored, never mailed
MAX_ITEMS = 60               # rows in one digest
MAX_RESOLVE = int(os.environ.get('PE_MAX_RESOLVE', 60))  # store-link lookups a run, 3 s apart, within the job's time limit
RELINK_DAYS = 14             # items still in a feed and first seen this recently get their store link looked up
HOST_GAP_S = 3               # pause between two feeds of one host
HOST_GAP = {'www.reddit.com': 30}  # 2026-11-08: Reddit answered 429 to a second feed 3 s after the first
ALERT_SCORE = 0.25           # discount x honor probability needed to alert
ALERT_DISCOUNT = 0.70        # a deal this deep alerts with no error keyword

ERROR_RX = re.compile(r'price[ -]?(error|mistake|glitch)|pricing (error|mistake|glitch)|error[ -]?(fare|price|pricing)|'
                      r'mistake[ -]?(fare|price)|\bglitch\b', re.I)
HONORED_RX = re.compile(r'\b(honou?red|(order|it|mine) (has )?shipped|delivered|confirmed shipping|got mine)\b', re.I)  # bare "shipped" means shipping included
CANCEL_RX = re.compile(r'\b(cancel+ed|cancel+ation|dead|expired|fixed|no longer)\b', re.I)
PCT_RX = re.compile(r'(?:(\d{2,3})\s?% (?:off|savings|discount)|(?:save|down|-)\s?(\d{2,3}(?:\.\d+)?)\s?%)', re.I)
SAVE_RX = re.compile(r'\$(\d+(?:\.\d{1,2})?) (?:savings|off list|low)\b', re.I)  # dealnews: "That's a $39 savings"
MONEY = r'\$\s?(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)'
REF_RX = re.compile(r'(?:was|reg\.?|regular(?:ly)?|list|msrp|retail|orig(?:inal(?:ly)?)?|typically|usually|normally|from)'
                    r'\s*(?:price)?\s*:?\s*' + MONEY, re.I)
PRICE_RX = re.compile(MONEY)
TOFROM_RX = re.compile(r'to ' + MONEY + r' from ' + MONEY, re.I)  # camelcamelcamel: down 6.98% ($6.13) to $81.69 from $87.82

# Prior probability that the seller honors a mistaken price, before the thread's own evidence. Priors set 2026-11-08
# from the pattern deal forums report: airlines often ticket and honor fares bought directly, hotels and large US
# retailers usually cancel, and a third-party marketplace seller rarely ships at a loss.
SELLERS = [
    ('airline', 0.55, r'\b(airlines?|airways|delta|united|american airlines|alaska|jetblue|southwest|lufthansa|klm|'
                      r'air france|british airways|qatar|emirates|iberia|aer lingus|icelandair|tap|swiss|finnair|'
                      r'turkish|cathay|ana|jal|singapore|virgin)\b|error fare|mistake fare|round[- ]?trip|\bnonstop\b'),
    ('hotel', 0.30, r'\b(hotel|marriott|hilton|hyatt|ihg|accor|resort|booking\.com|expedia|hotels\.com|agoda)\b'),
    ('costco', 0.50, r'\bcostco\b'),
    ('ebay', 0.40, r'\bebay\b'),
    ('amazon', 0.30, r'\bamazon\b|amzn\.to|woot'),
    ('walmart', 0.25, r'\bwalmart\b'),
    ('target', 0.25, r'\btarget\b'),
    ('home depot', 0.30, r'\bhome ?depot\b'),
    ('lowes', 0.30, r"\blowe'?s\b"),
    ('best buy', 0.20, r'\bbest ?buy\b'),
    ('newegg', 0.25, r'\bnewegg\b'),
]
SELLERS = [(n, p, re.compile(rx, re.I)) for n, p, rx in SELLERS]
UNKNOWN_HONOR = 0.30
FARE_RX = re.compile(r'\b(flights?|fares?|airfare|round[- ]?trip|one[- ]?way|nonstop)\b', re.I)
TRAVEL_ERROR_DISCOUNT = 0.60   # an error fare with no reference price is assumed to be 60% below the usual fare


def now_ts():
    return time.time()


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/rss+xml, application/atom+xml, */*'})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b''
    except Exception as e:  # network errors are reported in the status line, never raised
        return type(e).__name__, b''


def strip_tags(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', s or ''))).strip()


def parse_date(s):
    if not s:
        return None
    try:
        return email.utils.parsedate_to_datetime(s).timestamp()
    except Exception:
        pass
    try:
        return datetime.strptime(s[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=timezone.utc).timestamp()
    except Exception:
        return None


def parse_feed(body):
    """Return (link, title, summary, published_ts, raw_summary_html) for each RSS item or Atom entry."""
    root = ET.fromstring(body)
    out = []
    for it in root.iter():
        tag = it.tag.rsplit('}', 1)[-1]
        if tag not in ('item', 'entry'):
            continue
        f = {}
        for ch in it:
            t = ch.tag.rsplit('}', 1)[-1]
            if t == 'link' and ch.get('href'):
                f.setdefault('link', ch.get('href'))
            elif t in ('content', 'thumbnail', 'enclosure') and ch.get('url'):
                f.setdefault('media', ch.get('url'))
            elif t in ('link', 'title', 'description', 'summary', 'content', 'encoded', 'pubDate', 'updated', 'published', 'guid', 'id'):
                f.setdefault(t, (ch.text or '').strip())
        summary = f.get('description') or f.get('summary') or f.get('content') or f.get('encoded') or ''
        out.append((f.get('link', ''), strip_tags(f.get('title', '')), strip_tags(summary)[:2000],
                    parse_date(f.get('pubDate') or f.get('published') or f.get('updated')),
                    (f.get('encoded') or summary) + ' <guid>%s</guid> <imgurl>%s</imgurl>' % (f.get('guid') or f.get('id') or '', f.get('media', ''))))
    return out


def money(s):
    return float(s.replace(',', ''))


def score(kind, title, summary, feed=''):
    """Return (discount or None, honor probability, seller, error flag)."""
    text = title + ' ' + summary[:600]
    err = bool(ERROR_RX.search(title)) or (not feed.startswith('rd_') and bool(ERROR_RX.search(summary[:600])))
    disc = None
    m = PCT_RX.search(title) or PCT_RX.search(summary[:600])
    if m and float(m.group(1) or m.group(2)) < 100:
        disc = float(m.group(1) or m.group(2)) / 100
    tf = TOFROM_RX.search(title)
    ref = None if tf else (REF_RX.search(title) or REF_RX.search(summary[:600]))
    if tf and money(tf.group(2)) > 0:
        disc = 1 - money(tf.group(1)) / money(tf.group(2))
    if ref:
        prices = [money(p) for p in PRICE_RX.findall(title)] or [money(p) for p in PRICE_RX.findall(summary[:600])]
        r = money(ref.group(1))
        lows = [p for p in prices if 0 <= p < r]
        if r > 0 and lows:
            disc = max(disc or 0, 1 - min(lows) / r)
    sv = SAVE_RX.search(summary[:600])
    pr = PRICE_RX.findall(title)
    if sv and pr and disc is None:
        sav = money(sv.group(1)); pmin = min(money(x) for x in pr)
        if sav > 0:
            disc = sav / (pmin + sav)
    seller, honor = 'unknown', UNKNOWN_HONOR
    # Retail posts try the store names first, and take airline or hotel only from the title, since summaries mention travel in passing.
    order = SELLERS if kind == 'travel' else SELLERS[2:] + SELLERS[:2]
    for n, p, rx in order:
        if kind != 'travel' and n == 'airline' and not FARE_RX.search(title):
            continue  # an airline name alone ("EcoFlow DELTA 3") is no fare
        if rx.search(title if (kind != 'travel' and n in ('airline', 'hotel')) else text):
            seller, honor = n, p
            break
    if kind == 'travel' and seller == 'unknown':
        seller, honor = 'airline', SELLERS[0][1]
    if kind == 'travel' and err and disc is None:
        disc = TRAVEL_ERROR_DISCOUNT
    if HONORED_RX.search(text):
        honor = min(0.9, honor + 0.3)
    if CANCEL_RX.search(text):
        honor = max(0.05, honor - 0.2)
    return disc, honor, seller, err


def alert_worthy(disc, honor, err):
    if disc is None:
        return err
    return (err and disc * honor >= ALERT_SCORE) or disc >= ALERT_DISCOUNT


def load_feeds():
    rows = [l.rstrip('\n').split('\t') for l in FEEDS.read_text().splitlines()[1:] if l.strip()]
    return [dict(name=a, kind=b, url=c) for a, b, c in rows]


def fetch_host(feeds):
    # Feeds of one host run in sequence with a pause, since each host limits requests per address; hosts run in parallel.
    res = []
    for i, f in enumerate(feeds):
        if i:
            time.sleep(HOST_GAP.get(urllib.parse.urlparse(f['url']).netloc, HOST_GAP_S))
        res.append((f, ) + fetch(f['url']))
    return res


def fetch_all(feeds):
    by_host = {}
    for f in feeds:
        by_host.setdefault(urllib.parse.urlparse(f['url']).netloc, []).append(f)
    out = []
    with cf.ThreadPoolExecutor(max_workers=len(by_host)) as ex:  # one thread a host: I/O bound, 8 hosts on 2026-11-08
        for r in ex.map(fetch_host, by_host.values()):
            out.extend(r)
    return out


def db():
    con = sqlite3.connect(str(DB), timeout=60)
    con.executescript('''
      CREATE TABLE IF NOT EXISTS items(link TEXT PRIMARY KEY, feed TEXT, kind TEXT, title TEXT, summary TEXT,
        published REAL, first_seen REAL, discount REAL, honor REAL, seller TEXT, error INTEGER, alert INTEGER, mailed REAL);
      CREATE TABLE IF NOT EXISTS runs(ts REAL, feeds_ok INTEGER, feeds_failed TEXT, new_items INTEGER, mailed INTEGER);
      CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);''')
    if 'deal' not in [r[1] for r in con.execute('PRAGMA table_info(items)')]:
        con.execute('ALTER TABLE items ADD COLUMN deal TEXT')  # the store page; '' once looked up without a result
    if 'img' not in [r[1] for r in con.execute('PRAGMA table_info(items)')]:
        con.execute('ALTER TABLE items ADD COLUMN img TEXT')  # the post's own photo; '' when the feed has none
    return con


def digest_text(rows):
    lines = ['Price errors and deep discounts found since the last daily digest, highest expected value first.',
             'Score = discount x prior probability the seller honors it.', '']
    for link, feed, kind, title, disc, honor, seller in rows:
        d = '?' if disc is None else '%d%%' % round(disc * 100)
        lines.append('- [%s off, honor %d%%, %s, %s] %s\n  %s' % (d, round(honor * 100), seller, feed, title, link))
    return '\n'.join(lines) + '\n'


def send_mail(subject, body):
    msg = 'To: %s\nSubject: %s\nContent-Type: text/plain; charset=utf-8\n\n%s' % (MAIL_TO, subject, body)
    p = subprocess.run(['/usr/sbin/sendmail', '-t', '-oi'], input=msg.encode(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return p.returncode, p.stderr.decode()[-300:]


def main():
    probe, no_mail = '--probe' in sys.argv, True   # 2026-11-10: the daily digest mail ended; the site lists the deals and bikes
    feeds = load_feeds()
    results = fetch_all(feeds)
    t = now_ts()
    parsed, failed = [], []
    for f, status, body in results:
        try:
            items = parse_feed(body) if body else []
        except ET.ParseError:
            items = []
        if not items:
            failed.append('%s:%s' % (f['name'], status))
        if probe:
            print('%-22s %-6s %7d bytes %3d items' % (f['name'], status, len(body), len(items)))
        parsed.extend((f, it) for it in items)
    if probe:
        return
    con = db()
    if '--rescore' in sys.argv:  # recompute every item's scores after a rule change; a mailed item keeps its alert flag
        rows = con.execute('SELECT link, feed, kind, title, summary, published, first_seen FROM items').fetchall()
        for link, feed, kind, title, summary, pub, fs in rows:
            disc, honor, seller, err = score(kind, title, summary, feed)
            if '/advertisement/' in link:
                err, disc = False, None
            fresh = pub is None or fs - pub < MAX_AGE_H * 3600
            con.execute('UPDATE items SET discount=?, honor=?, seller=?, error=?, alert=CASE WHEN mailed IS NULL THEN ? ELSE alert END WHERE link=?',
                        (disc, honor, seller, int(err), int(fresh and alert_worthy(disc, honor, err)), link))
        con.commit()
    new = 0
    for f, (link, title, summary, pub, raw) in parsed:
        if not link or con.execute('SELECT 1 FROM items WHERE link=?', (link,)).fetchone():
            continue
        disc, honor, seller, err = score(f['kind'], title, summary, f['name'])
        if '/advertisement/' in link:
            err, disc = False, None
        fresh = pub is None or t - pub < MAX_AGE_H * 3600
        con.execute('INSERT INTO items(link,feed,kind,title,summary,published,first_seen,discount,honor,seller,error,alert,img) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (link, f['name'], f['kind'], title, summary, pub, t, disc, honor, seller, int(err),
                     int(fresh and alert_worthy(disc, honor, err)), links.image(raw, link)))
        new += 1
    for f, (link, title, summary, pub, raw) in parsed:   # photos for posts stored before the img column existed
        con.execute('UPDATE items SET img=? WHERE link=? AND img IS NULL', (links.image(raw, link), link))
    con.commit()
    # Store links, looked up one after another: nearly every lookup goes to slickdeals.net, whose per-address rate sets the pace.
    looked = 0
    for f, (link, title, summary, pub, raw) in parsed:
        if looked >= MAX_RESOLVE:
            break
        row = con.execute('SELECT deal, first_seen FROM items WHERE link=?', (link,)).fetchone()
        if not row or row[0] is not None or row[1] < t - RELINK_DAYS * 86400 or not links.candidate(f['name'], raw, link):
            continue
        looked += 1
        con.execute('UPDATE items SET deal=? WHERE link=?', (links.store_url(f['name'], raw, link) or '', link))
        con.commit()
    bnew, bfail = bikes.run(con)
    failed.extend(bfail)
    bpend = bikes.pending(con)
    last = float((con.execute("SELECT v FROM meta WHERE k='last_digest'").fetchone() or ['0'])[0])
    pending = con.execute('''SELECT link, feed, kind, title, discount, honor, seller FROM items WHERE alert=1 AND mailed IS NULL
                             ORDER BY COALESCE(discount, 0.5) * honor DESC LIMIT ?''', (MAX_ITEMS,)).fetchall()
    sent = 0
    due = datetime.now().hour >= DIGEST_HOUR and datetime.fromtimestamp(last).date() < datetime.now().date()
    if (pending or bpend) and due:
        body = (digest_text(pending) if pending else '') + ('\n'.join(bikes.digest_lines(bpend)) + '\n' if bpend else '')
        subj = 'Daily digest: %d price errors, %d bikes (%s)' % (len(pending), len(bpend), datetime.now().strftime('%b %d'))
        if no_mail:
            print(subj + '\n' + body)
        else:
            rc, err = send_mail(subj, body)
            if rc:
                failed.append('sendmail:%d:%s' % (rc, err.strip()))
            else:
                sent = len(pending) + len(bpend)
                con.executemany('UPDATE items SET mailed=? WHERE link=?', [(t, r[0]) for r in pending])
                con.executemany('UPDATE bikes SET mailed=? WHERE id=?', [(t, r[0]) for r in bpend])
                con.execute("INSERT OR REPLACE INTO meta VALUES('last_digest', ?)", (str(t),))
    con.execute('INSERT INTO runs VALUES(?,?,?,?,?)', (t, len(feeds) - len(failed), ' '.join(failed), new, sent))
    con.commit()
    STATUS.write_text('%s ok=%d/%d new=%d bikes_new=%d pending=%d mailed=%d failed=%s\n' % (
        datetime.now().strftime('%Y-%m-%d %H:%M ET'), len(feeds) - len([x for x in failed if not x.startswith('sendmail')]),
        len(feeds), new, bnew, len(pending) + len(bpend), sent, ' '.join(failed) or '-'))
    print(STATUS.read_text().strip())


if __name__ == '__main__':
    main()
