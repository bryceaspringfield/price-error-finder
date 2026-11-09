"""Assign each deal a category from its title (and the feed's kind), by keyword rules; the first matching rule wins."""
import re

RULES = [
    ('Travel', r'\b(flights?|fares?|airlines?|airways|round[- ]?trip|one[- ]?way|nonstop|hotels?|resorts?|cruise|marriott|hilton|'
               r'hyatt|ihg|airbnb|vrbo|amtrak|car rental|award|miles|points|lounge|business class|first class|economy)\b'),
    ('Gift cards and finance', r'\b(gift ?cards?|egift|cash ?back|credit card|bank|bonus|checking|savings account|brokerage|visa|'
                               r'mastercard|amex|paypal|venmo|rebate)\b'),
    ('Electronics', r'\b(tvs?|television|oled|qled|4k|8k|monitors?|laptops?|notebook|chromebook|macbook|ipad|iphone|pixel|galaxy|'
                    r'android|tablets?|phones?|smartphone|airpods|earbuds|headphones?|headsets?|speakers?|soundbar|bluetooth|'
                    r'ssd|hdd|nvme|hard drive|flash drive|microsd|sd card|ram|ddr[45]|gpu|graphics card|rtx|radeon|cpu|ryzen|'
                    r'intel|motherboard|router|mesh|wi-?fi|modem|camera|gopro|drone|kindle|e-?reader|smart ?watch|apple watch|'
                    r'fitbit|garmin|chargers?|power bank|usb|hdmi|keyboard|mouse|webcam|projector|printer|playstation|ps5|'
                    r'xbox|nintendo|switch 2|switch oled|console|vr|quest|echo|alexa|ring|blink|roku|fire tv|chromecast|'
                    r'apple|samsung|lg|sony|dell|lenovo|asus|acer|hp|anker|jbl|bose|beats|power station|ecoflow|jackery|generator|thermometer|'
                    r'red light|electric|battery|batteries)\b'),
    ('Video games, streaming, and software', r'\b(steam|games?|pc game|digital|dlc|software|vpn|antivirus|subscription|xbox game pass|'
                                 r'playstation plus|app|paramount\+?|netflix|hulu|disney\+|peacock|max|spotify|streaming)\b'),
    ('Home and kitchen', r'\b(vacuum|roomba|air fryer|instant pot|blender|coffee|espresso|keurig|kitchen|cookware|knife|knives|'
                         r'mattress|pillows?|sheets|towels?|furniture|chair|desk|lamp|rug|candle|decor|storage|appliance|'
                         r'microwave|refrigerator|washer|dryer|dishwasher|purifier|humidifier|heater|fan|throw|blanket|garland|christmas|tree|'
                         r'aquarium|night light|frying pan|skillet|pan|pot|sandwich maker|toaster|cooler|hose)\b'),
    ('Tools and outdoor', r'\b(dewalt|milwaukee|ryobi|makita|craftsman|drill|saw|impact driver|tool|wrench|socket|grill|'
                          r'lawn|mower|garden|propane|camping|tent|kayak|bikes?|bicycle|scooter|ladder|platform|tape measure|clamp|bit holder|'
                          r'duct tape|tape|turbine|jack|rv)\b'),
    ('Clothing and shoes', r'\b(shoes?|sneakers?|boots?|jackets?|coat|hoodie|shirts?|pants|jeans|shorts|socks|dress|apparel|'
                           r'nike|adidas|under armour|lululemon|north face|columbia|backpack|wallet|watch|sunglasses|sweatshirts?|sweaters?|pullover|'
                           r'fleece|loafers|crocs|jibbitz|victoria.s secret|underwear|leggings)\b'),
    ('Grocery and health', r'\b(snacks?|food|grocery|coffee beans|candy|chips|cookies|drink|energy drink|soda|vitamins?|'
                           r'supplements?|protein|gummies|tablets|medicine|toothpaste|shampoo|razor|diapers?|wipes|detergent|'
                           r'paper towels|toilet paper|cleaner|mix|tuna|juice|frosting|apricots|meal|gravy|deodorant|antiperspirant|sauce|cereal|'
                           r'nuts|jerky|tea|wine|beer)\b'),
    ('Toys and kids', r'\b(lego|toys?|kids?|baby|stroller|car seat|puzzle|board game|doll|nerf|little tikes|ride on|'
                      r'melissa (&|and) doug|vtech|action figure|marvel legends|bubble|hot wheels|barbie|funko)\b'),
]
RULES = [(name, re.compile(rx, re.I)) for name, rx in RULES]
NAMES = [n for n, _ in RULES] + ['Books', 'Other']


def category(title, kind='', feed=''):
    if kind == 'travel':
        return 'Travel'
    for name, rx in RULES:
        if rx.search(title):
            return name
    if feed == 'ccc_top_drops' or re.search(r' - down \d', title):  # camelcamelcamel's top drops are mostly books
        return 'Books'
    return 'Other'
