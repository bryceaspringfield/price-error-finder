"""Read a deal post's own price and usual price, and tell a single-product post from a sale, roundup, or promotion."""
import re

MONEY = r'\$\s?(\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)'
PRICE_RX = re.compile(MONEY)
CENTS_RX = re.compile(r'\b(\d{1,2}) cents\b', re.I)
TOFROM_RX = re.compile(r'to ' + MONEY + r' from ' + MONEY, re.I)
# A price right after one of these words is a usual price, a coupon amount, or a spending threshold, never the deal's price.
NOT_PRICE_BEFORE = re.compile(r'(was|reg\.?|regular(ly)?|list|msrp|retail|orig\w*|from|save|saving|off|spend|get|over|'
                              r'on|orders?|of|extra|plus|\+|cash|credit|reward|bonus)\s*:?\s*$', re.I)
USUAL_RX = re.compile(r'(?:was|reg\.?|regular(?:ly)?|list|msrp|retail|orig(?:inal(?:ly)?)?|typically|usually|normally)\s*'
                      r'(?:price)?\s*:?\s*' + MONEY, re.I)
MULTI_RX = re.compile(r'\bup to \d+ ?%|\bsale\b|\bdeals\b|& more|and more|\bsitewide\b|\bstorewide\b|\beverything\b|\bselect\b|'
                      r'\bsavings event\b|\bevent\b|\bclearance\b|\bbunch\b|\broundup\b|\bcollection\b|\bpromo\b|\bcoupons?\b|'
                      r'\bcodes?\b|\bgift cards?\b|\bcredit card\b|\bcheck(ing)? account\b|\bbonus\b|\bcash ?back\b|\bpoints\b|'
                      r'\bmiles\b|\btransfer\b|\bmembership\b|\bsubscription\b|% off (orders|your|all|purchase)|\bspend \$|'
                      r'\bbuy \d+,? get\b|\bvarious (styles|items|brands)\b|\bbrands\b|\bstores?\b', re.I)


# Usual prices stated in a post's body: a pre-coupon price, an earlier selling price, or a list price.
BODY_USUAL_RX = re.compile(r'(?:for|at|is) ' + MONEY + r' ?(?:after [^-=]{0,40})?(?:-|minus) ?(?:\$[\d.]+|\d+ ?%) off'
                           r'|(?:was|were|been) (?:selling|priced|listed) (?:for|at) ?' + MONEY + r'|'
                           r'(?:regularly|normally|usually|typically|originally|list price|list|msrp|retail price|retails for|compare at|reg\.?)'
                           r':? ?(?:sells for |priced at |for |at )?' + MONEY, re.I)
BODY_SAVING_RX = re.compile(r"(?:that's|it's|is|also) (?:also )?an? " + MONEY + r" (?:low|drop|savings)|" + MONEY +
                            r" under (?:our|the|its)|\bsave " + MONEY + r"(?! on| when| with| off orders)", re.I)


def money(s):
    return float(s.replace(',', ''))


def prices(title, summary=''):
    """The deal's price, read from the title, and the usual price stated in the title or else the post's body, either None."""
    tf = TOFROM_RX.search(title)
    if tf:
        return money(tf.group(1)), money(tf.group(2))
    usual = USUAL_RX.search(title)
    price = None
    for m in PRICE_RX.finditer(title):
        if NOT_PRICE_BEFORE.search(title[max(0, m.start() - 12):m.start()]):
            continue
        price = money(m.group(1))
        break
    if price is None:
        c = CENTS_RX.search(title)
        if c:
            price = int(c.group(1)) / 100
    u = money(usual.group(1)) if usual else None
    body = (summary or '')[:800]
    if u is None and price is not None and body:
        m = BODY_USUAL_RX.search(body)
        if m:
            u = money(next(g for g in m.groups() if g))
        else:
            m = BODY_SAVING_RX.search(body)
            if m:
                u = round(price + money(next(g for g in m.groups() if g)), 2)
    if price is not None and u is not None and u <= price:
        u = None
    return price, u


def single_product(title, price):
    """True for a post about one product (one item, one fare) at one price."""
    return price is not None and not MULTI_RX.search(re.sub(r'\([^)]*\)', ' ', title))  # "($0.49 Sale)" is one product's sale price
