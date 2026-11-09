"""Grade a store page for verify.py and verify_browser.py: the challenge-page markers, the "gone" notices, and the page's price.
Standard library only, since the browser pass runs in another environment."""
import re

# Markers found only on a challenge page. Cloudflare's passive "challenge-platform" script and the words "captcha" or "DataDome" also
# appear on ordinary pages (2026-11-09: Ben's Bargains and Slickdeals threads loaded in full with them), so they are no sign alone.
BOT_RX = re.compile(r'<title>\s*(just a moment|attention required|access denied|robot check|are you a robot)|cf-chl-opt|'
                    r'enter the characters you see below|validateCaptcha|px-captcha|geo\.captcha-delivery\.com/captcha', re.I)
CHALLENGE_URL = re.compile(r'splashui/mitigation|/captcha|/challenge|validateCaptcha|/blocked', re.I)
# A script or meta-refresh redirect to a quoted address; Slickdeals' click page names it in a JSON string (var merch_url = "https\u003A\/\/...").
JS_REDIRECT = re.compile(r'(?:location\.replace\(\s*|location(?:\.href)?\s*=\s*)["\'](https?:[^"\']+)["\']|'
                         r'http-equiv=["\']refresh["\'][^>]*url=([^"\'>\s]+)|var merch_url\s*=\s*("https?[^"]+")', re.I)


def redirect_target(text):
    """The address a script or meta-refresh page forwards to, or None."""
    import json
    m = JS_REDIRECT.search(text)
    if not m:
        return None
    if m.group(3):
        return json.loads(m.group(3))
    u = m.group(1) or m.group(2)
    if re.match(r'https?%3A', u, re.I):   # Slickdeals names some stores percent-encoded ("https%3A%2F%2Fwww.shutterfly.com...")
        import urllib.parse
        u = urllib.parse.unquote(u)
    return u
# Deal sites whose pages are posts or click links, never the store page itself.
POST_HOSTS = re.compile(r'(^|\.)(slickdeals\.net|bensbargains\.com|dealnews\.com|dansdeals\.com|camelcamelcamel\.com)$')
GONE_RX = re.compile(r'currently unavailable|out of stock|sold out|no longer available|item is unavailable|this item is no longer|'
                     r'deal (has )?expired|this deal is no longer|page not found|product not found|discontinued', re.I)
PRICE_PATTERNS = [   # the store's own buy-box price first, then structured data
    re.compile(r'"priceToPay"[^$]{0,400}?\$(\d[\d,]*\.\d\d)', re.I),                                 # Amazon
    re.compile(r'id="corePrice[^"]*"[^$]{0,800}?class="a-offscreen">\$(\d[\d,]*\.\d\d)<', re.I | re.S),
    re.compile(r'"price"\s*:\s*"?(\d[\d,]*\.?\d*)', re.I),                                         # JSON-LD offers
    re.compile(r'(?:product|og):price:amount"\s+content="(\d[\d,]*\.?\d*)', re.I),
    re.compile(r'itemprop="price"[^>]*content="(\d[\d,]*\.?\d*)', re.I),
    re.compile(r'class="a-offscreen">\$(\d[\d,]*\.\d\d)<', re.I),
    re.compile(r'"current_retail"\s*:\s*(\d[\d,]*\.?\d*)', re.I),                                 # Target
    re.compile(r'"(?:salePrice|currentPrice|finalPrice|lowPrice)"\s*:\s*\{?[^}]{0,40}?"?(\d[\d,]*\.\d\d)', re.I),
]


def blocked(status, final_url, text):
    """True when the answer is a refusal or a bot check, so the next cell of the grid should try: a 4xx or 5xx other than 404 and
    410 (Lululemon answered the node's address with a 55-byte 400 on 2026-11-09), a 202, a challenge page or URL (eBay's splashui),
    or a page under 15 KB with no price and no redirect (Adidas's Akamai script page through WARP)."""
    if status in (404, 410):
        return False
    if status >= 400 or status == 202 or CHALLENGE_URL.search(final_url or '') or BOT_RX.search(text[:300000]):
        return True
    return len(text) < 15000 and not redirect_target(text) and not any(p.search(text) for p in PRICE_PATTERNS)


def page_price(text, deal):
    """The deal price when the page shows it, else the first price the page's markup gives, else None."""
    if deal:
        shown = ('%d' % deal) if deal % 1 == 0 else '%.2f' % deal
        if re.search(r'\$\s?%s(?![\d])' % re.escape(shown), text):
            return deal
    for rx in PRICE_PATTERNS:
        for m in rx.finditer(text):
            try:
                v = float(m.group(1).replace(',', ''))
            except ValueError:
                continue
            if v > 0:
                return v
    return None


def judge(status, text, deal):
    """(status, price seen, note): gone on 404 or 410 or an unavailable notice with no price, active at or below the deal price
    (3% allowed for tax and rounding), changed above it, unverified when the page states no price."""
    if status in (404, 410):
        return 'gone', None, 'HTTP %d' % status
    body = re.sub(r'<script.*?</script>|<style.*?</style>', ' ', text[:800000], flags=re.S | re.I)
    m = GONE_RX.search(body)
    seen = page_price(text, deal)
    if m and seen is None:
        return 'gone', None, m.group(0)
    if seen is None:
        return 'unverified', None, 'page states no price'
    if deal and seen > deal * 50 and seen / 100 <= deal * 2.5:
        seen = round(seen / 100, 2)   # a price given in cents (59990 for $599.90)
    if deal and seen > deal * 2.5:
        return 'unverified', seen, 'page price %.2f is over 2.5 times the deal price %.2f: likely another product or option' % (seen, deal)
    if deal is None or seen <= deal * 1.03:
        return 'active', seen, ''
    return 'changed', seen, 'page price %.2f vs deal %.2f' % (seen, deal)
