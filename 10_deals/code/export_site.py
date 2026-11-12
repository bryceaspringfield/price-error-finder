#!/usr/bin/env python3
"""Write the site's data file (99_overall/writeup/site/items.json) from 10_deals/output/items.sqlite: every deal first seen in the last 14 days, with its
category, and publish the site folder to its GitHub repository when the data changed.

Usage: export_site.py [--no-push]
"""
import base64
import json
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from categories import NAMES, category  # noqa: E402
from product import prices, single_product  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / '10_deals' / 'output' / 'items.sqlite'
SITE = ROOT / '99_overall' / 'writeup' / 'site'
REPO = ROOT / '99_overall' / 'output' / 'site_repo'                       # the Pages repository's clone; data/ stays out of the code repository
REMOTE = 'https://github.com/bryceaspringfield/price-error-finder.git'  # public GitHub Pages site
DAYS = 14


def export():
    con = sqlite3.connect(str(DB), timeout=60)
    since = time.time() - DAYS * 86400
    rows = con.execute('''SELECT link, feed, kind, title, summary, published, first_seen, discount, honor, seller, error, deal, img FROM items
                          WHERE first_seen >= ? ORDER BY COALESCE(published, first_seen) DESC''', (since,)).fetchall()
    try:   # each deal's check on the store's own page (20_verify/code/verify.py)
        checks = {l: (st, pr, u, t) for l, st, pr, u, t in con.execute('SELECT link, status, price, url, checked FROM verify')}
    except sqlite3.OperationalError:
        checks = {}
    items, dropped = [], 0
    for link, feed, kind, title, summary, pub, seen, disc, honor, seller, err, deal, img in rows:
        price, usual = prices(title, summary)
        if not single_product(title, price):
            dropped += 1  # the site lists single products with a price; sales, roundups, and promotions stay out
            continue
        if usual:
            disc = 1 - price / usual          # the post's own two prices decide the discount when both are stated
        elif disc is not None and 0 < disc < 1:
            usual = round(price / (1 - disc), 2)  # a stated percentage off gives the usual price
        items.append({'t': title[:220], 'u': deal or link, 'src': link, 'f': feed, 'c': category(title, kind, feed), 'pr': price, 'was': usual,
                      'd': None if disc is None else round(disc, 3),
                      'h': round(honor, 2), 's': seller, 'e': int(err), 'p': int(pub or seen)})
        am = re.search(r'/dp/([A-Z0-9]{10})', deal or '')
        if img or am:   # the post's photo, else Amazon's picture of the product the deal links to
            items[-1]['i'] = img or 'https://m.media-amazon.com/images/P/%s.01._SX300_.jpg' % am.group(1)
        v = checks.get(link)
        if v:   # a deal the store's own page shows gone is no longer listed
            if v[0] == 'gone':
                items.pop()
                continue   # v: active, changed, gone, unverified, or n/a; vp: the price the store page showed; vu: the store page; vt: when
            items[-1].update({'v': v[0], 'vp': v[1], 'vu': v[2] if v[2] and v[2].startswith('http') else None, 'vt': int(v[3] or 0)})
    data = {'built': int(time.time()), 'days': DAYS, 'categories': NAMES, 'items': items}
    (SITE / 'items.json').write_text(json.dumps(data, separators=(',', ':')))
    try:   # the used-bike listings (bikes.py), for the unlisted page bikes.html
        bikes = [{'u': u, 't': (ti or '')[:200], 'p': pr, 'd': d, 'c': c or '', 's': s or '', 'w': w or '', 'k': int(k or 0), 'r': r or '', 'f': int(f or 0), 'i': json.loads(im or '[]')[:6]}
                 for u, ti, pr, d, c, s, w, k, r, f, im in con.execute(
                     'SELECT url, title, price, dist_mi, condition, size, weight_note, keep, reason, first_seen, imgs FROM bikes WHERE live=1 ORDER BY first_seen DESC')]
    except sqlite3.OperationalError:
        bikes = []
    (SITE / 'bikes.json').write_text(json.dumps({'built': int(time.time()), 'bikes': bikes}, separators=(',', ':')))
    return '%d single products (%d posts without one product and price left out)' % (len(items), dropped)


def git(*args, check=True):
    tok = subprocess.run(['gh', 'auth', 'token'], stdout=subprocess.PIPE, universal_newlines=True, check=True).stdout.strip()
    hdr = 'http.extraHeader=Authorization: Basic ' + base64.b64encode(('x-access-token:' + tok).encode()).decode()
    return subprocess.run(['git', '-c', hdr, '-C', str(REPO)] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, check=check)


def publish():
    if not (REPO / '.git').exists():
        REPO.mkdir(parents=True, exist_ok=True)
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(REPO)], check=True)
        git('remote', 'add', 'origin', REMOTE)
        git('config', 'user.name', 'bryceaspringfield')
        git('config', 'user.email', 'bryceaspringfield@users.noreply.github.com')
    for f in ('index.html', 'app.js', 'items.json', 'bikes.html', 'bikes.json'):
        (REPO / f).write_bytes((SITE / f).read_bytes())
    (REPO / '.nojekyll').write_text('')
    git('add', '-A')
    if not git('status', '--porcelain').stdout.strip():
        return 'unchanged'
    amend = ['--amend'] if git('rev-parse', '-q', '--verify', 'HEAD', check=False).returncode == 0 else []
    git('commit', '-q', *amend, '-m', 'Data as of %s' % time.strftime('%Y-%m-%d %H:%M'))
    r = git('push', '-q', '-f', 'origin', 'main', check=False)  # one amended commit, so hourly data files never pile up in history
    return 'pushed' if r.returncode == 0 else 'push failed: ' + r.stderr.strip()[-200:]


if __name__ == '__main__':
    n = export()
    print('items', n, publish() if '--no-push' not in sys.argv else 'not pushed')
