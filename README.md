# Price errors

An hourly Slurm job (`10_deals/code/hourly.sbatch`, job name `prices_hourly`) reads 14 public feeds (`10_deals/input/feeds.tsv`):
Slickdeals searches for "price error", "pricing error", and "glitch", its front page and popular deals, Reddit searches for
price errors and error fares, Doctor of Credit, DansDeals, dealnews, Ben's Bargains, camelcamelcamel's top drops, The Flight
Deal, and Fly4free's error fares. `10_deals/code/check.py` stores each item once in `10_deals/output/items.sqlite` and scores it.

- **Discount**: from "% off", "was/reg./list/from $Y", "to $A from $B", or "$X savings"; an error fare with no reference price is
  set to 60%.
- **Honor probability**: a prior by seller (airline 55%, Costco 50%, eBay 40%, Amazon 30%, hotel 30%, Best Buy 20%, unknown 30%),
  plus 30 points when the text reports a shipped or honored order, minus 20 when it reports a cancellation.
- **Alert**: an error keyword with discount x honor of at least 0.25 (or no discount found), or any discount of 70% or more, on an
  item under 72 hours old.

One digest a day, at the first hourly run at or after 08:00 ET, goes to the address in `00_common/input/mail_to`. `10_deals/output/status.txt` holds the last run's one-line status, and
`logs/hourly.out` its log. To stop the job, `touch 10_deals/output/STOP`; `python3 10_deals/code/check.py --probe` tests every feed.
## Used bikes near 02139 (Craigslist, since 2026-11-08)

`10_deals/code/bikes.py` runs inside the same hourly job. It reads Craigslist's search API (Boston, all bicycles, $130 or less, within
3 miles of 02139) and fetches each new listing's page once, 3 seconds apart. Rules set on 2026-11-08:

- **Kept**: road or hybrid bikes sized for a 5'9" (175 cm) rider (Bryce, 2026-11-09), in working order, $130 or less, within 3 miles of 02139.
- **Dropped**: a title naming a trainer, rack, helmet, bag, scooter, frame only, or another part or accessory; one shop's
  multi-bike ads ("20 High End & Mid-level Bikes", "$49 & up"); a listing with no road or hybrid type field and no road or
  hybrid word or model in its title; a title repeating a kept listing's title; a bicycle-type field other than road or hybrid/comfort; with no type set, "mountain", "BMX", "kids", "cruiser",
  "folding", and similar words in the title; electric assist; condition "salvage"; text such as "needs work", "for parts",
  "flat", "as is", "broken", "dry rot", or "damaged"; single speed, fixed gear, fixie, or coaster brake (multiple gears required); frames too small or too large for 5'9" (outside the near-fit bands below); wheels of 24" or smaller.
- **Fit for 5'9"**: the seller's frame-size field first, then a size word in the title, then the description.

  | Size stated as | Fits | Near fit (kept, ranked lower) |
  |---|---|---|
  | Road frame, cm | 53 to 57 | 52, 58 |
  | Hybrid seat tube, cm | 46 to 50 | 44, 45, 51 |
  | Frame, inches | 17 to 20 | 16, 21 |
  | Letter | M, M/L | S/M, L |
  | Rider height | 5'7" to 5'11" | 5'5", 5'6", 6'0" |

- **Ranked**: fitting frames first, then near fits, then unstated sizes; then 700c or 29" wheels, then 27" or 650b, then 26"
  or unstated; then a stated gear count, derailleur, or groupset, then lighter (a stated weight, else the frame material: carbon or titanium, then
  aluminum, then chromoly, then steel, then hi-ten steel), then cheaper. A listing with no stated size is kept, below the near fits.

The bikes go into the same daily digest. Facebook Marketplace stays manual: its "Notify me" alert in the app, if turned on in the app.

## Store-page checks (20_verify, since 2026-11-09)

`20_verify/code/verify.sbatch` (job `prices_verify`, hourly) checks each deal the site lists on the store's own page and writes one row
of `items.sqlite`'s `verify` table. The site shows the result in its Store check column, hides gone deals, and filters to deals live when
last checked; the Open Coupons extension lists a store's live deals and links to the site.

- **Statuses**: active (the page shows the deal price or less), changed (a higher price, shown), gone (404 or 410, or an
  unavailable, sold-out, or expired notice with no price), unverified (every cell refused, the page states no price, or the page
  price is over 2.5 times the deal price, a sign of another product), and n/a (fares, bank bonuses, and forum posts).
- **Store link**: Slickdeals' thread "Get Deal" click link (its click page names the store in `merch_url`), Ben's Bargains' click
  form (one POST), dealnews' script redirect, the link in a DansDeals post's own text, and camelcamelcamel's Amazon ID. The store
  URL found is kept and reused, and the deal sites' click links are not fetched again. A deal is checked again after 4 hours; a gone
  deal is not.
- **Egresses and clients** (/quality's grid): each request goes through wb_gate's egress pool, paced per site and egress by the broker.
  A refusal or bot check (a 4xx other than 404 and 410, a challenge page, or a page under 15 KB with no price) marks that egress
  blocked for the site, is recorded with `ratelimit.record`, and the next try takes another egress and the next client: curl_cffi
  as Chrome, plain HTTP with a Firefox User-Agent, curl_cffi as Firefox, then as Safari, up to 8 tries. The client order per site is
  learned from the `verify_cells` table. Pages every curl cell refused then load in headless Chromium through granted egresses
  (`verify_browser.py`, 3 egresses a page). No CAPTCHA is solved: a page still behind one stays unverified.
- **Measured 2026-11-09** (`20_verify/code/grid_probe.py`, `20_verify/output/grid_*.tsv`): Amazon answered curl_cffi as Chrome and
  plain HTTP, and drew its CAPTCHA page for Safari's fingerprint; Slickdeals, Ben's Bargains, and dealnews answered curl_cffi on every
  egress tested; Adidas drew Akamai's 403 on curl cells, and Lululemon a 400 from the node's own address but the full page through WARP.

## Public site

https://bryceaspringfield.github.io/price-error-finder/ (repository `bryceaspringfield/price-error-finder`, public, data only).
Each hourly run calls `10_deals/code/export_site.py`, which writes `99_overall/writeup/site/items.json` (every deal first seen in the last 14 days, with
its category from `10_deals/code/categories.py`, its price and usual price from `10_deals/code/product.py`), keeps only posts naming one product
or fare at one price (sales, roundups, promotions, and card or bank bonuses are left out), and pushes `99_overall/writeup/site/` to that repository as one amended commit. The page filters in the
browser by category (Electronics and Travel by default), price errors only, minimum discount, minimum honor chance, posting age,
seller, and title words, and keeps each visitor's choices in the browser and the page address. The bikes stay out of the site.

- **Deal links** (`10_deals/code/links.py`, since 2026-11-09): the title links to the store when the post links to one. Ben's Bargains and
  Doctor of Credit posts give the store link directly; camelcamelcamel's product ID is the Amazon product ID; Slickdeals and dealnews
  posts give their own outbound link, which forwards a visitor's browser to the store (Slickdeals answers automated clients with a
  Cloudflare check, so the cluster leaves that redirect unresolved). Affiliate and tracking parameters are removed. DansDeals, Reddit, and
  fare posts link to the post. The Source column links to the post.
- **Usual price**: the title's regular, list, or earlier price, else the body's pre-coupon price ("for $17.99 - $9 off"), earlier
  selling price ("was selling for $57.99"), list price, or saving ("a $14 low" adds $14 to the price); a stated percentage off gives the
  implied price. The page hides deals with no discount found unless the visitor ticks the box, and filters by a price range.
- **Hourly updates**: each run queues the next run before doing its work, so a failed or timed-out run leaves the schedule going.
