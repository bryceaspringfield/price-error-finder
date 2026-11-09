#!/usr/bin/env python3
"""The headless-Chrome cell of the /quality grid, for the deals verify.py left unverified because every curl cell drew a refusal or
a bot check (e.g., Adidas's Akamai check, eBay's splashui page). Runs in the browser environment.

Each page loads in headless Chromium through an egress the broker grants (wb_gate paces each site and egress pair), with images,
media, and fonts cut and the page's own scripts left to run, waits for the network to settle, and is graded by verify_parse.judge.
A page still showing a challenge is left unverified with the note "bot check in headless Chrome"; the job never solves a CAPTCHA.

    verify_browser.py [--limit N] [--dry]
"""
import os, sqlite3, sys, time, urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, '/home/baspring/.claude/skills/efficiency')
import wb_gate                                             # noqa: E402
from verify_parse import blocked, judge                    # noqa: E402
from playwright.sync_api import sync_playwright           # noqa: E402

DB = ROOT / '10_deals' / 'output' / 'items.sqlite'
TRIES = 3          # egresses a page gets in the browser before it stays unverified
CUT = {'image', 'media', 'font'}


def todo(con):
    return con.execute('''SELECT v.link, v.url, i.title, i.summary FROM verify v JOIN items i ON i.link = v.link
                          WHERE v.status = 'unverified' AND v.client != 'chrome_headless'
                          AND (v.note LIKE 'bot check%' OR v.note LIKE 'error%' OR v.note LIKE 'stopped%')''').fetchall()


def load(pw, url, proxy):
    kw = {'headless': True, 'args': ['--disable-blink-features=AutomationControlled']}
    if proxy:
        p = urllib.parse.urlsplit(proxy)
        kw['proxy'] = {'server': '%s://%s:%s' % (p.scheme, p.hostname, p.port), 'username': p.username or '', 'password': p.password or ''}
    b = pw.chromium.launch(**kw)
    try:
        page = b.new_context(locale='en-US', viewport={'width': 1366, 'height': 900}).new_page()
        page.route('**/*', lambda r: r.abort() if r.request.resource_type in CUT else r.continue_())
        resp = page.goto(url, timeout=45000, wait_until='domcontentloaded')
        try:
            page.wait_for_load_state('networkidle', timeout=12000)
        except Exception:
            pass
        return (resp.status if resp else 0), page.url, page.content()
    finally:
        b.close()


def main():
    sys.path.insert(0, str(ROOT / '10_deals' / 'code'))
    from product import prices
    con = sqlite3.connect(str(DB), timeout=120)
    rows = todo(con)
    if '--limit' in sys.argv:
        rows = rows[:int(sys.argv[sys.argv.index('--limit') + 1])]
    print('%d pages for the browser' % len(rows), flush=True)
    counts = {}
    with sync_playwright() as pw:
        for link, url, title, summary in rows:
            deal, _ = prices(title, summary)
            host = urllib.parse.urlsplit(url).hostname or ''
            res = ('unverified', None, 'bot check in headless Chrome', '')
            for _ in range(TRIES):
                with wb_gate.gate(url, route=host + ('/click' if '/click' in url else '/page')) as g:
                    try:
                        st, final, text = load(pw, url, g.proxy or None)
                    except Exception as e:
                        g.done(-1)
                        res = ('unverified', None, 'error %s in headless Chrome' % type(e).__name__, g.egress)
                        continue
                    if blocked(st, final, text):
                        g.done('blocked')
                        continue
                    g.done(st)
                    status, seen, why = judge(st, text, deal)
                    res = (status, seen, why, g.egress)
                    break
            counts[res[0]] = counts.get(res[0], 0) + 1
            print(res[0], res[1], res[2], '|', url[:100], flush=True)
            if '--dry' not in sys.argv:
                con.execute("UPDATE verify SET status=?, price=?, note=?, egress=?, client='chrome_headless', checked=? WHERE link=?",
                            (res[0], res[1], res[2], res[3], time.time(), link))
                con.commit()
    print('browser pass: %s' % counts, flush=True)


if __name__ == '__main__':
    main()
