#!/usr/bin/env python3
"""Craigslist Boston: used road and hybrid bikes, $130 or less, within 3 miles of 02139, medium or large, working.

Called by check.py each hour; `python3 bikes.py --dry` prints each new listing's parse and verdict and stores nothing.
"""
import html
import json
import math
import re
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / '10_deals' / 'output' / 'items.sqlite'
UA = 'Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0'
HOME = (42.3647, -71.1042)     # 02139 centroid
MAX_MI = 3.0
MAX_PRICE = 130
PAGE_GAP_S = 3                 # pause between two listing pages
# Type is judged from each listing page, since Craigslist's bicycle_type filter drops every listing whose seller left the field blank
# (2026-11-08: none of the listings within 3 mi passed it).
TYPES_OK = ('road', 'hybrid/comfort')
ROADISH_RX = re.compile(r'\b(road|hybrid|commuter|touring|city bike|fitness|cyclocross|gravel|\d{1,2}[- ]?speed|700 ?c|drop bars?|flat bar|fx ?\d|escape|sirrus|crosstrail|verza|cypress|dual sport|multitrack|cadent|allant|roam|volpe|allez|defy|domane|contend|cross ?check|varsity|le tour|peugeot|motobecane|centurion|nishiki|univega|miyata|bianchi|raleigh|fuji)\b', re.I)
NOT_BIKE_RX = re.compile(r'\b(trainers?|racks?|helmets?|pack|bags?|scooter|hovertrax|massager|frame only|frameset|wheelset|wheels|tires?|tubes?|pump|lock|lights?|stand|saddle|seat|pedals|parts|trailers?|cylcles|kickstand|accessor\w*|shoes|jersey|car rack)\b', re.I)
DEALER_RX = re.compile(r'\d{2,} (other |high end |mid-level )*bikes|these .{0,20}bikes|high end .{0,20}bikes|\$\d+ ?(&|and) ?up', re.I)  # one shop reposts a multi-bike ad under many titles
OTHER_RX = re.compile(r'\b(cruiser|bmx|kids?|youth|child|folding|tandem|cargo|recumbent|trike|unicycle|fat ?bike)\b', re.I)
SEARCH = ('https://sapi.craigslist.org/web/v8/postings/search/full?batch=4-0-360-0-0&cc=US&lang=en&searchPath=bia'
          '&postal=02139&search_distance=3&radius=3&max_price=%d' % MAX_PRICE)

BROKEN_RX = re.compile(r'needs? (some |a little |minor )?(work|repair|tlc|tune|fix|new|brake|tire|tube|chain|cable|adjust)|'
                       r'for parts|parts only|not (working|rideable|ridable)|doesn.?t (work|shift|brake)|'
                       r'\bflat\b|\bproject\b|\bas[- ]is\b|\bbroken\b|\bseized\b|\brusted\b|\bbent\b|missing', re.I)
SMALL_RX = re.compile(r'\b(xx?s|x-?small|extra small|small|kids?|youth|child|women.?s small|petite)\b|\b(12|14|16|20|24)(\"|\s?in(ch)?)\s?(wheel|tire)', re.I)
MOUNTAIN_RX = re.compile(r'\b(mountain|mtb|full suspension|downhill|bmx)\b', re.I)
CM_RX = re.compile(r'\b(4[4-9]|5\d|6[0-6])\s?cm\b', re.I)
IN_RX = re.compile(r'\b(1[3-9]|2[0-5])(?:\.5)?\s?(?:"|in\b|inch)', re.I)
LETTER_RX = re.compile(r'\b(medium|large|x-?large|xl|\bm\b|\bl\b|m/l)\b', re.I)
HEIGHT_RX = re.compile(r"\b([56])\s?'\s?(\d{1,2})")
SINGLE_RX = re.compile(r'single[- ]?speed|\bfixed[- ]?gear\b|\bfixie\b|\bfixed\b|\b1[- ]?speed\b|one[- ]speed|coaster brake|\bsingle gear', re.I)
GEARS_RX = re.compile(r'\b([2-9]|[1-3]\d)[- ]?(speed|spd|gears?)\b|\b\d ?x ?\d{1,2}\b|derailleur|shifters?|shimano|sram|campagnolo|claris|sora|tiagra|105|ultegra|acera|altus|tourney|alivio|deore|sturmey|nexus|3[- ]speed hub', re.I)
WEIGHT_RX = re.compile(r'\b(\d{2}(?:\.\d)?)\s?(?:lbs?|pounds)\b', re.I)
# Lighter frames rank first: the material sets the base, a stated weight overrides it.
MATERIAL = [('carbon', 4), ('titanium', 4), ('aluminum', 3), ('alloy', 3), ('chromoly', 2), ('cro-?mo', 2),
            ('reynolds', 2), ('columbus', 2), ('hi[- ]?ten', 0), ('steel', 1)]


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=30) as r:
        return r.read().decode('utf-8', 'replace')


def miles(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def search():
    """Return dicts (id, title, price, lat, lon, slug, sub) from Craigslist's search API."""
    d = json.loads(get(SEARCH))['data']
    base, locs = d['decode']['minPostingId'], d['decode']['locations']
    out = []
    for it in d['items']:
        strs = [x for x in it if isinstance(x, str)]
        tagged = {x[0]: x[1:] for x in it if isinstance(x, list) and x and isinstance(x[0], int)}
        geo = strs[0].split('~')
        li = int(geo[0].split(':')[0]) if ':' in geo[0] else 0
        sub = locs[li][2] if li and li < len(locs) and len(locs[li]) > 2 else ''
        out.append(dict(id=base + it[1], title=strs[-1], price=it[3], lat=float(geo[1]), lon=float(geo[2]),
                        slug=(tagged.get(6) or [''])[0], sub=sub, token=(tagged.get(13) or [''])[0]))
    return out


def page(b):
    """Fetch a listing page; return (url, attributes dict, body text) or (None, {}, '')."""
    # Listing pages moved to www.craigslist.org/view/d/SLUG/TOKEN (2026-11-08); the old boston.craigslist.org paths answer 404.
    for url in ['https://www.craigslist.org/view/d/%s/%s' % (b['slug'], b['token'])] if b['token'] else []:
        try:
            h = get(url)
        except Exception:
            continue
        attrs = {}
        for lab, val in re.findall(r'class="labl">\s*(.*?)\s*:?\s*</span>\s*<span class="valu">(.*?)</span>', h, re.S):
            attrs[re.sub(r'<[^>]+>|:', '', lab).strip().lower()] = html.unescape(re.sub(r'<[^>]+>', '', val)).strip().lower()
        m = re.search(r'<section id="postingbody">(.*?)</section>', h, re.S)
        body = html.unescape(re.sub(r'<[^>]+>', ' ', m.group(1) if m else ''))
        body = re.sub(r'\s+', ' ', body.replace('QR Code Link to This Post', '')).strip()
        return url, attrs, body
    return None, {}, ''


def size_class(text, attrs):
    """'ok' (medium or large), 'small', or 'unknown'."""
    s = ' '.join(v for k, v in attrs.items() if 'size' in k) + ' ' + text
    if SMALL_RX.search(attrs.get('frame size', '') + ' ' + attrs.get('bicycle frame size', '')):
        return 'small'
    m = CM_RX.search(s)
    if m:
        return 'ok' if int(m.group(1)) >= 52 else 'small'
    m = HEIGHT_RX.search(s)
    if m:
        return 'ok' if int(m.group(1)) * 12 + int(m.group(2)) >= 67 else 'small'
    m = IN_RX.search(s)
    if m and int(m.group(1)) < 26:
        return 'ok' if int(m.group(1)) >= 17 else 'small'
    if LETTER_RX.search(s):
        return 'ok'
    if SMALL_RX.search(s):
        return 'small'
    return 'unknown'


def lightness(text, attrs):
    w = WEIGHT_RX.search(text)
    if w and 12 <= float(w.group(1)) <= 60:
        return float(w.group(1)), 'stated %s lb' % w.group(1)
    s = (attrs.get('bicycle frame material', '') + ' ' + attrs.get('frame material', '') + ' ' + text).lower()
    for name, score in MATERIAL:
        if re.search(name, s):
            return {4: 18, 3: 24, 2: 27, 1: 30, 0: 34}[score], re.sub(r'\[- \]\?|-\?', '-', name)
    return 30, 'material unknown'


def judge(b, url, attrs, body):
    """Return (keep, reason, size, weight_lb, weight_note)."""
    text = b['title'] + ' ' + body
    size = size_class(text, attrs)
    wt, note = lightness(text, attrs)
    cond = attrs.get('condition', '')
    if url is None:
        return False, 'listing page unavailable', size, wt, note
    if miles(HOME, (b['lat'], b['lon'])) > MAX_MI + 0.25:
        return False, 'farther than 3 mi', size, wt, note
    if cond in ('salvage',):
        return False, 'condition salvage', size, wt, note
    if attrs.get('electric assist', '') in ('pedal assist', 'throttle') or re.search(r'electric|e-?bike', b['title'], re.I):
        return False, 'electric', size, wt, note
    if NOT_BIKE_RX.search(b['title']):
        return False, 'not a bike', size, wt, note
    if DEALER_RX.search(b['title']) or DEALER_RX.search(body[:400]):
        return False, 'multi-bike ad', size, wt, note
    btype = attrs.get('bicycle type', '')
    if not btype and not ROADISH_RX.search(b['title']):
        return False, 'not shown road or hybrid', size, wt, note
    if btype and btype not in TYPES_OK:
        return False, 'type %s' % btype, size, wt, note
    if not btype and (MOUNTAIN_RX.search(b['title']) or OTHER_RX.search(b['title'])):
        return False, 'type from title', size, wt, note
    if SINGLE_RX.search(text) or attrs.get('bicycle type', '') == 'track':
        return False, 'single speed', size, wt, note
    if not GEARS_RX.search(text):
        note += ', gears not stated'
    m = BROKEN_RX.search(text)
    if m:
        return False, 'repair: %s' % m.group(0), size, wt, note
    if size == 'small':
        return False, 'small frame', size, wt, note
    return True, 'ok', size, wt, note


def ensure(con):
    con.execute('''CREATE TABLE IF NOT EXISTS bikes(id INTEGER PRIMARY KEY, url TEXT, title TEXT, price REAL, dist_mi REAL,
                   condition TEXT, size TEXT, weight_lb REAL, weight_note TEXT, keep INTEGER, reason TEXT, attrs TEXT,
                   first_seen REAL, mailed REAL)''')
    if 'body' not in [r[1] for r in con.execute('PRAGMA table_info(bikes)')]:
        con.execute('ALTER TABLE bikes ADD COLUMN body TEXT')


def run(con, dry=False):
    """Store new listings; return the number of new listings and a list of failures."""
    ensure(con)
    try:
        found = search()
    except Exception as e:
        return 0, ['craigslist_search:%s' % type(e).__name__]
    new = 0
    limit = int(sys.argv[sys.argv.index('--limit') + 1]) if '--limit' in sys.argv else 10 ** 6
    for b in found:
        if new >= limit:
            break
        if b['price'] > MAX_PRICE or con.execute('SELECT 1 FROM bikes WHERE id=?', (b['id'],)).fetchone():
            continue
        if miles(HOME, (b['lat'], b['lon'])) > MAX_MI + 0.25:
            continue  # the search API returns listings past its radius; those are skipped unstored and unfetched
        if new:
            time.sleep(PAGE_GAP_S)
        url, attrs, body = page(b)
        keep, reason, size, wt, note = judge(b, url, attrs, body)
        norm = re.sub(r'\W+', ' ', b['title'].lower()).strip()
        if keep and any(re.sub(r'\W+', ' ', t.lower()).strip() == norm for (t,) in con.execute('SELECT title FROM bikes WHERE keep=1')):
            keep, reason = False, 'repeat of a kept title'
        d = round(miles(HOME, (b['lat'], b['lon'])), 1)
        if dry and '--attrs' in sys.argv:
            print(attrs, '|', body[:300])
        if dry:
            print('%s %-24s $%-4d %.1fmi %-8s %-7s %-16s %s | %s' % ('KEEP' if keep else 'drop', reason[:24], b['price'], d,
                  attrs.get('condition', '?'), size, note, b['title'][:60], url))
            new += 1
            continue
        con.execute('INSERT INTO bikes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,?)',
                    (b['id'], url, b['title'], b['price'], d, attrs.get('condition', ''), size, wt, note, int(keep), reason,
                     json.dumps(attrs), time.time(), body))
        new += 1
    con.commit()
    return new, []


def pending(con):
    ensure(con)
    return con.execute('''SELECT id, url, title, price, dist_mi, condition, size, weight_note FROM bikes WHERE keep=1 AND mailed IS NULL
                          ORDER BY (size='ok') DESC, (weight_note NOT LIKE '%gears not stated%') DESC, weight_lb, price LIMIT 60''').fetchall()


def digest_lines(rows):
    out = ['', 'Used road and hybrid bikes, $130 or less, within 3 miles of 02139 (Craigslist), lightest first:']
    for _id, url, title, price, d, cond, size, note in rows:
        out.append('- [$%d, %.1f mi, condition %s, size %s, %s] %s\n  %s' % (price, d, cond or 'not stated',
                   'medium/large' if size == 'ok' else 'not stated', note, title, url))
    return out


if __name__ == '__main__':
    con = sqlite3.connect(str(DB), timeout=60)
    print(run(con, dry='--dry' in sys.argv))
