#!/usr/bin/env python3
"""Craigslist Boston: used road and hybrid bikes, $130 or less, within 3 miles of 02139, working, sized for a 5'9" rider.

Fit (Bryce, 2026-11-09: "focus on heights and wheel sizes good for a 5'9 man"): each listing gets a fit grade from its stated
frame size or rider height (fit, near, small, large, or unknown; FIT below), and a wheel grade (700c or 29" first, 27" and 650b
next, 26" last; 24" and smaller dropped as kids' sizes). Small and large frames are dropped, and the digest lists fit before near
before unknown, then the better wheel, then the lighter bike.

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
NOT_BIKE_RX = re.compile(r'\b(trainers?|racks?|helmets?|pack|packs|waist|fanny|hiking|shoulder|backpack|sling|bags?|scooter|hovertrax|massager|frame only|frameset|wheelset|wheels|tires?|tubes?|pump|lock|lights?|stand|saddle|seat|pedals|parts|trailers?|cylcles|kickstand|accessor\w*|shoes|jersey|car rack)\b', re.I)
DEALER_RX = re.compile(r'\d{2,} (other |high end |mid-level )*bikes|these .{0,20}bikes|high end .{0,20}bikes|\$\d+ ?(&|and) ?up', re.I)  # one shop reposts a multi-bike ad under many titles
OTHER_RX = re.compile(r'\b(cruiser|bmx|kids?|youth|child|folding|tandem|cargo|recumbent|trike|unicycle|fat ?bike)\b', re.I)
SEARCH = ('https://sapi.craigslist.org/web/v8/postings/search/full?batch=4-0-360-0-0&cc=US&lang=en&searchPath=bia'
          '&postal=02139&search_distance=3&radius=3&max_price=%d' % MAX_PRICE)

BROKEN_RX = re.compile(r'needs? (some |a little |minor )?(work|repair|tlc|tune|fix|new|brake|tire|tube|chain|cable|adjust)|'
                       r'for parts|parts only|not (working|rideable|ridable)|doesn.?t (work|shift|brake)|'
                       r'dry[- ]?rot|damaged|\bflat\b|\bproject\b|\bas[- ]is\b|\bbroken\b|\bseized\b|\brusted\b|\bbent\b|missing', re.I)
SMALL_RX = re.compile(r'\b(xx?s|x-?small|extra small|small|kids?|youth|child|women.?s small|petite)\b|\b(12|14|16|20|24)(\"|\s?in(ch)?)\s?(wheel|tire)', re.I)
RIDER_IN = 69                  # 5'9", 175 cm
# Fit bands for a 5'9" rider (standard size charts: road 54-56 cm, hybrid seat tube 17-20 in or about 46-50 cm, letter M or M/L;
# 5'9" sits between Trek FX's 17.5" and 20" frames).
# Each band: (good low, good high, near low, near high); outside the near band the frame is small or large.
FIT = {'road_cm': (53, 57, 52, 58), 'hybrid_cm': (46, 50, 44, 51), 'in': (17, 20, 16, 21), 'height_in': (67, 71, 65, 72)}
LETTER_FIT = [(r'\b(xx?l|x-?large|extra large)\b', 'large'), (r'\bsmall\s*[-/]\s*med', 'near'), (r'\b(m/l|medium|med|\bm\b)\b', 'fit'),
              (r'\b(s/m|large|\bl\b)\b', 'near'), (r'\b(xx?s|x-?small|extra small|small|\bs\b)\b', 'small')]
WHEEL_RX = re.compile(r'\b(700 ?c|29(?:er|\s?(?:"|in(?:ch)?|\'\'))|27(?:\.5)?\s?(?:"|in(?:ch)?|\'\')|650 ?b|622|630|584|559|26\s?(?:"|in(?:ch)?|\'\')|'
                      r'(?:12|14|16|18|20|24)\s?(?:"|in(?:ch)?|\'\')\s?(?:wheels?|tires?|bike))', re.I)
WHEEL_RANK = {'700c': 0, '27': 1, '650b': 1, '26': 2, 'unknown': 2, 'kids': 9}
FIT_RANK = {'fit': 0, 'ok': 0, 'near': 1, 'unknown': 2}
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
                        slug=(tagged.get(6) or [''])[0], sub=sub, token=(tagged.get(13) or [''])[0],
                        imgs=[re.sub(r'^\d+:', '', x) for x in (tagged.get(4) or [])]))   # '3:00v0v_cJGc_07K0ak' -> '00v0v_cJGc_07K0ak'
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


def band(v, key):
    lo, hi, nlo, nhi = FIT[key]
    return 'fit' if lo <= v <= hi else 'near' if nlo <= v <= nhi else 'small' if v < nlo else 'large'


INCH_RX = re.compile(r'\b([89]|1\d|2[0-5])(?:\.\d+)?\s?(?:"|in\b|inch(?:es)?)', re.I)
TEXT_LETTER_RX = re.compile(r'\b(xx?l|x-?large|m/l|s/m|medium|large|small|xx?s|[sml])\s+(?:frame|size)\b|'
                            r'\b(?:frame|size)\s*(?:is\s*)?:?\s*(xx?l|x-?large|m/l|s/m|medium|large|small|xx?s|[sml])\b', re.I)


def letter(w):
    for rx, grade in LETTER_FIT:
        if re.search(rx, w, re.I):
            return grade
    return None


def measured(s, hybrid):
    """The fit read from a frame size in cm, a stated rider height, or a frame size in inches; None when s states none."""
    m = CM_RX.search(s)
    if m:
        v = int(m.group(1))
        return band(v, 'hybrid_cm' if hybrid and v <= 52 else 'road_cm')
    m = HEIGHT_RX.search(s)
    if m:
        return band(int(m.group(1)) * 12 + int(m.group(2)), 'height_in')
    for m in INCH_RX.finditer(s):
        if not re.match(r'\s*(wheels?|tires?|rims?)', s[m.end():m.end() + 12], re.I):
            return band(float(m.group(0).split('"')[0].split('i')[0].strip()), 'in')
    return None


def size_class(text, attrs, title=''):
    """Fit for a 5'9" rider: 'fit', 'near', 'small', 'large', or 'unknown'.

    The seller's frame-size field comes first (cm, rider height, inches, then a letter), then the title and description, where a
    letter counts only beside "frame" or "size" ("medium frame", "size L"), since "small scratches" is no size."""
    norm = lambda x: re.sub(r'[\u201c\u201d\u2033]|\'\'', '"', x)
    field = norm(' '.join(v for k, v in attrs.items() if 'frame size' in k))
    text = norm(text)
    hybrid = attrs.get('bicycle type', '') == 'hybrid/comfort' or re.search(r'hybrid|flat bar|comfort|fx ?\d|sirrus|escape', text, re.I)
    g = measured(field, hybrid) or letter(field) or measured(text, hybrid)
    if g:
        return g
    m = re.search(r'\b(x-?large|xl|m/l|s/m|medium|large|small)\b', norm(title), re.I)  # a size word in the title is the size
    if m:
        return letter(m.group(1).lower()) or 'unknown'
    m = TEXT_LETTER_RX.search(text)
    if m:
        return letter((m.group(1) or m.group(2)).lower()) or 'unknown'
    if re.search(r'\b(kids?|youth|child)\b', text, re.I):
        return 'small'
    return 'unknown'


def wheel_class(text, attrs):
    """'700c' (also 29" and 622 mm), '27' (630 mm), '650b' (also 27.5" and 584 mm), '26', 'kids' (24" and smaller), or 'unknown'."""
    s = attrs.get('wheel size', '') + ' ' + attrs.get('bicycle wheel size', '') + ' ' + text
    m = WHEEL_RX.search(s)
    if not m:
        return 'unknown'
    w = m.group(1).lower().replace(' ', '')
    if w.startswith(('700', '29', '622')):
        return '700c'
    if w.startswith(('27.5', '650', '584')):
        return '650b'
    if w.startswith(('27', '630')):
        return '27'
    if w.startswith(('26', '559')):
        return '26'
    return 'kids'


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
    """Return (keep, reason, size, weight_lb, weight_note); the note also names the wheel size."""
    text = b['title'] + ' ' + body
    size = size_class(text, attrs, b['title'])
    wt, note = lightness(text, attrs)
    wheel = wheel_class(text, attrs)
    note = 'wheel %s, %s' % (wheel, note)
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
    if size in ('small', 'large'):
        return False, '%s frame for 5\'9"' % size, size, wt, note
    if wheel == 'kids':
        return False, 'kids wheel size', size, wt, note
    return True, 'ok', size, wt, note


def ensure(con):
    con.execute('''CREATE TABLE IF NOT EXISTS bikes(id INTEGER PRIMARY KEY, url TEXT, title TEXT, price REAL, dist_mi REAL,
                   condition TEXT, size TEXT, weight_lb REAL, weight_note TEXT, keep INTEGER, reason TEXT, attrs TEXT,
                   first_seen REAL, mailed REAL)''')
    if 'body' not in [r[1] for r in con.execute('PRAGMA table_info(bikes)')]:
        con.execute('ALTER TABLE bikes ADD COLUMN body TEXT')
    if 'live' not in [r[1] for r in con.execute('PRAGMA table_info(bikes)')]:
        con.execute('ALTER TABLE bikes ADD COLUMN live INTEGER')   # 1 while Craigslist's search still lists the posting
    if 'imgs' not in [r[1] for r in con.execute('PRAGMA table_info(bikes)')]:
        con.execute('ALTER TABLE bikes ADD COLUMN imgs TEXT')   # JSON list of images.craigslist.org photo ids


def run(con, dry=False):
    """Store new listings; return the number of new listings and a list of failures."""
    ensure(con)
    try:
        found = search()
    except Exception as e:
        return 0, ['craigslist_search:%s' % type(e).__name__]
    new = 0
    limit = int(sys.argv[sys.argv.index('--limit') + 1]) if '--limit' in sys.argv else 10 ** 6
    if not dry:   # a kept listing whose title the not-a-bike rule now matches is dropped
        for i, t in con.execute('SELECT id, title FROM bikes WHERE keep=1').fetchall():
            if NOT_BIKE_RX.search(t):
                con.execute("UPDATE bikes SET keep=0, reason='not a bike' WHERE id=?", (i,))
    if not dry and found:   # a posting missing from the current search is gone or past the radius or price
        con.execute('UPDATE bikes SET live=0')
        con.executemany('UPDATE bikes SET live=1 WHERE id=?', [(x['id'],) for x in found])
    if not dry:   # photos for listings stored before the imgs column existed, from the same search answer
        for b in found:
            con.execute('UPDATE bikes SET imgs=? WHERE id=? AND imgs IS NULL', (json.dumps(b['imgs']), b['id']))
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
        con.execute('INSERT INTO bikes(id,url,title,price,dist_mi,condition,size,weight_lb,weight_note,keep,reason,attrs,first_seen,mailed,body,imgs) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,?,?)',
                    (b['id'], url, b['title'], b['price'], d, attrs.get('condition', ''), size, wt, note, int(keep), reason,
                     json.dumps(attrs), time.time(), body, json.dumps(b['imgs'])))
        new += 1
    con.commit()
    return new, []


def pending(con):
    ensure(con)
    return con.execute('''SELECT id, url, title, price, dist_mi, condition, size, weight_note FROM bikes WHERE keep=1 AND mailed IS NULL
                          ORDER BY CASE WHEN size IN ('fit', 'ok') THEN 0 WHEN size='near' THEN 1 ELSE 2 END,
                                   CASE WHEN weight_note LIKE 'wheel 700c%' THEN 0 WHEN weight_note LIKE 'wheel 27,%'
                                        OR weight_note LIKE 'wheel 650b%' THEN 1 ELSE 2 END,
                                   (weight_note NOT LIKE '%gears not stated%') DESC, weight_lb, price LIMIT 60''').fetchall()


def digest_lines(rows):
    out = ['', 'Used road and hybrid bikes, $130 or less, within 3 miles of 02139 (Craigslist), for a 5\'9" rider: '
           'fitting frames first, then near fits, then unstated sizes; 700c wheels first; lightest first:']
    for _id, url, title, price, d, cond, size, note in rows:
        out.append('- [$%d, %.1f mi, condition %s, size %s, %s] %s\n  %s' % (price, d, cond or 'not stated',
                   {'fit': 'fits 5\'9"', 'ok': 'medium/large', 'near': 'near fit'}.get(size, 'not stated'), note, title, url))
    return out


if __name__ == '__main__':
    con = sqlite3.connect(str(DB), timeout=60)
    print(run(con, dry='--dry' in sys.argv))
