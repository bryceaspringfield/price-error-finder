# Price errors

An hourly Slurm job (`code/hourly.sbatch`, job name `prices_hourly`) reads 14 public feeds (`code/feeds.tsv`):
Slickdeals searches for "price error", "pricing error", and "glitch", its front page and popular deals, Reddit searches for
price errors and error fares, Doctor of Credit, DansDeals, dealnews, Ben's Bargains, camelcamelcamel's top drops, The Flight
Deal, and Fly4free's error fares. `code/check.py` stores each item once in `data/items.sqlite` and scores it.

- **Discount**: from "% off", "was/reg./list/from $Y", "to $A from $B", or "$X savings"; an error fare with no reference price is
  set to 60%.
- **Honor probability**: a prior by seller (airline 55%, Costco 50%, eBay 40%, Amazon 30%, hotel 30%, Best Buy 20%, unknown 30%),
  plus 30 points when the text reports a shipped or honored order, minus 20 when it reports a cancellation.
- **Alert**: an error keyword with discount x honor of at least 0.25 (or no discount found), or any discount of 70% or more, on an
  item under 72 hours old.

One digest a day, at the first hourly run at or after 08:00 ET, goes to the address in `data/mail_to`. `data/status.txt` holds the last run's one-line status, and
`logs/hourly.out` its log. To stop the job, `touch data/STOP`; `python3 code/check.py --probe` tests every feed.
## Used bikes near 02139 (Craigslist, since 2026-11-08)

`code/bikes.py` runs inside the same hourly job. It reads Craigslist's search API (Boston, all bicycles, $130 or less, within
3 miles of 02139) and fetches each new listing's page once, 3 seconds apart. Rules set on 2026-11-08:

- **Kept**: road or hybrid bikes, medium or large frames, in working order, $130 or less, within 3 miles of 02139.
- **Dropped**: a title naming a trainer, rack, helmet, bag, scooter, frame only, or another part or accessory; one shop's
  multi-bike ads ("20 High End & Mid-level Bikes", "$49 & up"); a listing with no road or hybrid type field and no road or
  hybrid word or model in its title; a title repeating a kept listing's title; a bicycle-type field other than road or hybrid/comfort; with no type set, "mountain", "BMX", "kids", "cruiser",
  "folding", and similar words in the title; electric assist; condition "salvage"; text such as "needs work", "for parts",
  "flat", "as is", or "broken"; single speed, fixed gear, fixie, or coaster brake (multiple gears required); frames under 52 cm, under 17 in, for riders under 5'7", or marked small.
- **Ranked**: medium or large frames first, then a stated gear count, derailleur, or groupset, then lighter (a stated weight, else the frame material: carbon or titanium, then
  aluminum, then chromoly, then steel, then hi-ten steel), then cheaper. A listing with no stated size is kept, below the sized ones.

The bikes go into the same daily digest. Facebook Marketplace stays manual: its "Notify me" alert in the app, if turned on in the app.

## Public site

https://bryceaspringfield.github.io/price-error-finder/ (repository `bryceaspringfield/price-error-finder`, public, data only).
Each hourly run calls `code/export_site.py`, which writes `site/items.json` (every deal first seen in the last 14 days, with
its category from `code/categories.py`, its price and usual price from `code/product.py`), keeps only posts naming one product
or fare at one price (sales, roundups, promotions, and card or bank bonuses are left out), and pushes `site/` to that repository as one amended commit. The page filters in the
browser by category (Electronics and Travel by default), price errors only, minimum discount, minimum honor chance, posting age,
seller, and title words, and keeps each visitor's choices in the browser and the page address. The bikes stay out of the site.
