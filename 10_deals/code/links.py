"""Find the store page a deal post points to: pick the post's deal link from its HTML, follow redirects (without fetching the store
page), and strip affiliate and tracking parameters."""
import html
import re
import time
import urllib.error
import urllib.request
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse, unquote

UA = 'Mozilla/5.0 (X11; Linux x86_64) price-error-finder/0.2'
GAP_S = 3          # seconds between redirect lookups, the same low rate as the feeds
MAX_HOPS = 8
# Hosts which only forward to a store; a redirect is followed while the URL sits on one of these.
REDIRECTORS = re.compile(r'(^|\.)(slickdeals\.net|jdoqocy\.com|anrdoezrs\.net|tkqlhce\.com|dpbolvw\.net|kqzyfj\.com|'
                         r'redirectingat\.com|linksynergy\.com|amzn\.to|link\.amazon|howl\.me|shop-links\.co|prf\.hn|'
                         r'sjv\.io|pxf\.io|ojrq\.net|i\d+\.net|evyy\.net|go\.skimresources\.com|bit\.ly|tidd\.ly|'
                         r'avantlink\.com|shareasale\.com|awin1\.com|impact\.com|ebay\.us|rover\.ebay\.com|click\.\w+\.com)$', re.I)
WRAP_KEYS = ('url', 'u', 'murl', 'mpre', 'dest', 'destination', 'u1', 'r', 'redirect', 'redirect_url', 'ued', 'lnk')
TRACK_KEY = re.compile(r'^(utm_\w+|tag|ascsubtag|linkcode|camp|creative|creativeasin|ref|ref_|th|psc|smid|sr|qid|keywords|ie|'
                       r'_encoding|irclickid|irgwc|clickid|afsrc|affid|aff\w*|sub\w*|cjevent|cjdata|ranmid|raneaid|ransiteid|'
                       r'sharedid|mpid|wmlspartner|veh|sourceid|adid|campaign\w*|mkevt|mkcid|mkrid|toolid|customid|siteid|'
                       r'clk_rvr_id|ufes_redirect|epid|_trkparms|_trksid|hash|amdata|loc|cid|icid|lid|intl|skuid_ref|ved|gclid|fbclid)$', re.I)
ASIN_RX = re.compile(r'/(?:dp|gp/product|gp/aw/d|product)/([A-Z0-9]{10})(?:[/?]|$)', re.I)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def hrefs(raw):
    return [html.unescape(h) for h in re.findall(r'href=["\']([^"\']+)', html.unescape(raw or ''))]


def candidate(feed, raw, link):
    """The post's own link to the deal, or None when the feed's HTML has none."""
    hs = hrefs(raw)
    if feed.startswith('sd_'):
        return next((h for h in hs if 'slickdeals.net/click' in h), None)
    if feed == 'dealnews':
        m = re.search(r'dealnews\.com/(\d{6,})\.html', raw or '')
        return 'https://www.dealnews.com/lw/click.html?20,2,%s' % m.group(1) if m else None
    if feed == 'ccc_top_drops':
        m = re.search(r'camelcamelcamel\.com/product/([A-Z0-9]{10})', link)
        return 'https://www.amazon.com/dp/%s' % m.group(1) if m else None
    if feed in ('bensbargains', 'doc', 'dansdeals'):
        own = urlparse(link).netloc.replace('www.', '')
        return next((h for h in hs if h.startswith('http') and own not in h and 'pubsubhubbub' not in h and 'websubhub' not in h
                     and not re.search(r'\.(jpg|png|webp|gif)$', h, re.I)), None)
    return None


BAD_IMG = re.compile(r'gravatar|emoji|smilies|pixel|1x1|feedburner|doubleclick|/ads?/|\.gif(\?|$)|logo|avatar', re.I)


def image(raw, link=''):
    """The post's own photo: the feed's media element, else the first usable image in its HTML, else Amazon's picture for a product ASIN; '' when none."""
    m = re.search(r'<imgurl>([^<]+)</imgurl>', raw or '')
    cands = [html.unescape(m.group(1))] if m else []
    cands += [html.unescape(u) for u in re.findall(r'<img[^>]+?src=["\']([^"\']+)', html.unescape(raw or ''))]
    for u in cands:
        u = 'https:' + u if u.startswith('//') else u
        if u.startswith('http') and not BAD_IMG.search(u):
            return u
    a = re.search(r'camelcamelcamel\.com/product/([A-Z0-9]{10})', link or '')
    return 'https://m.media-amazon.com/images/P/%s.01._SX300_.jpg' % a.group(1) if a else ''


def unwrap(url):
    """A redirector URL which names its destination in a query parameter gives that destination directly."""
    for k, v in parse_qsl(urlparse(url).query):
        if k.lower() in WRAP_KEYS and re.match(r'https?(:|%3A)', v, re.I):
            return unquote(v) if '%3A' in v[:8].upper() else v
    return None


def clean(url):
    """The store URL without affiliate and tracking parameters; an Amazon product becomes its /dp/ASIN page."""
    p = urlparse(url)
    host = p.netloc.lower()
    if 'amazon.' in host:
        m = ASIN_RX.search(p.path)
        if m:
            return 'https://www.amazon.com/dp/%s' % m.group(1).upper()
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not TRACK_KEY.match(k)]
    return urlunparse((p.scheme or 'https', p.netloc, p.path, '', urlencode(q), ''))


def resolve(url):
    """Follow redirects while the URL sits on a redirector host and return the cleaned store URL, or None."""
    for _ in range(MAX_HOPS):
        if not url or not url.startswith('http'):
            return None
        if not REDIRECTORS.search(urlparse(url).netloc.lower()) and '/lw/click' not in url:
            return clean(url)
        inner = unwrap(url)
        if inner:
            url = inner
            continue
        time.sleep(GAP_S)
        try:
            r = OPENER.open(urllib.request.Request(url, headers={'User-Agent': UA}, method='GET'), timeout=20)
            body = r.read(20000).decode('utf-8', 'replace')  # a 200 from a redirector forwards by script or meta refresh
            m = re.search(r'(?:http-equiv=["\']refresh["\'][^>]*url=|location(?:\.href)?\s*=\s*["\']|window\.location\.replace\(["\'])'
                          r'([^"\'>]+)', body, re.I)
            url = urljoin(url, html.unescape(m.group(1))) if m else None
        except urllib.error.HTTPError as e:
            loc = e.headers.get('Location')
            url = urljoin(url, loc) if e.code in (301, 302, 303, 307, 308) and loc else None
        except Exception:
            return None
    return None


def store_url(feed, raw, link):
    """The store page, or the post's own outbound link, which forwards a visitor's browser to the store, when the redirect cannot be
    followed from here (Slickdeals answers automated clients with a Cloudflare check, 403, on 2026-11-09)."""
    c = candidate(feed, raw, link)
    if not c:
        return None
    if feed.startswith('sd_'):
        return c
    return resolve(c) or (c if '/lw/click' in c else None)
