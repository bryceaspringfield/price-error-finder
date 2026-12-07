# Price errors

This project collects retail deals and error fares, estimates their discounts, and checks prices on store pages. The project also tracks used road and hybrid bikes near ZIP code 02139 and publishes separate pages for deals and bikes.

| Stage | Code and outputs |
|---|---|
| `10_deals/` | `code/check.py` reads `input/feeds.tsv`, deduplicates posts, and stores scores in `output/items.sqlite`. `code/bikes.py` adds Craigslist listings to the same database. `check.py` writes `output/status.txt`. `links.py` resolves outbound links, while `product.py` and `categories.py` extract prices and classify posts for `export_site.py`. |
| `20_verify/` | `code/verify.py` checks store pages. `verify_browser.py` checks remaining pages in Chromium, and `verify_parse.py` interprets the result. The checks write to the `verify` table in `10_deals/output/items.sqlite`. `grid_probe.py` writes fetch diagnostics under `20_verify/output/`. |
| `99_overall/` | `10_deals/code/export_site.py` writes `writeup/site/items.json` and `writeup/site/bikes.json`. `index.html` and `app.js` display deals, and `bikes.html` displays bike listings. The exporter copies the site to `output/site_repo/` for publishing. |

## Run

The Slurm jobs use `/home/baspring/projects/independent/price_errors` and the configured Python environments and website request broker. `check.py` also reads the local `00_common/input/mail_to` file.

- `10_deals/code/hourly.sbatch` runs the feed and bike check, then exports and publishes the site. `20_verify/code/verify.sbatch` runs the store checks, then publishes a new export. Each script queues a successor for 7:00 a.m. ET the next day on an Eastern Time host, unless a successor is pending, `SIDE_DAILY` is set, or `10_deals/output/STOP` exists.
- `python3 10_deals/code/check.py --probe` reports the response and parse status of each configured feed. Run `python3 10_deals/code/export_site.py --no-push` to rebuild the local site from an existing database.
- Logs are in `.temp/logs/hourly.out` and `.temp/logs/verify.out`. The GitHub Pages site serves the export. [Deals](https://bryceaspringfield.github.io/price-error-finder/), [Bikes](https://bryceaspringfield.github.io/price-error-finder/bikes.html).

## Scoring and display

- The feed check estimates discounts from stated percentages, reference prices, or dollar savings. For an error fare with no reference price, `check.py` uses a 60% discount. Its estimate for the chance a seller honors a price starts from a seller-specific value and adjusts for reports of fulfilled or canceled orders.
- A post qualifies for the digest if the score is at least 0.25 for an error post, a discount of at least 70% applies, or an error post has no discount estimate. The score multiplies the discount by the estimated chance of fulfillment. Discounts compare the listed price with the stated usual price. The check applies a 72-hour age limit when a post has a publication time and prints the due digest at or after 8:00 a.m. ET on an Eastern Time host. The checked-in code sets `no_mail` to `True`.
- The deals page covers posts first seen in the prior 14 days and keeps individual products or fares with a price. The page defaults to Electronics and Travel and filters by category, price, discount, estimated chance of fulfillment, seller, age, and store status.
- Store checks report active, changed, gone, unverified, or n/a. The checker rechecks eligible deals after four hours, and the export omits gone deals. The page links to the store when the exporter has a deal link and keeps a separate link to the source post.
- The bike search requests listings at $130 or less within 3 miles of ZIP code 02139. The digest favors road or hybrid bikes in working order sized for a 5-foot-9-inch rider. The bike page also shows live listings flagged by the fit and condition rules.

## Data sources

- `10_deals/input/feeds.tsv` lists Slickdeals and Reddit searches, retailer deal feeds, and fare feeds. [Slickdeals](https://slickdeals.net/newsearch.php?q=price+error&searcharea=deals&searchin=first&rss=1), [Reddit](https://www.reddit.com/search.rss?q=%22price+error%22+OR+%22pricing+error%22+OR+%22price+mistake%22&sort=new), [Doctor of Credit](https://www.doctorofcredit.com/feed/), [DansDeals](https://www.dansdeals.com/feed/), [dealnews](https://www.dealnews.com/?rss=1), [Ben's Bargains](https://bensbargains.com/rss/), [camelcamelcamel](https://camelcamelcamel.com/top_drops/feed), [The Flight Deal](https://www.theflightdeal.com/feed/), [Fly4free](https://www.fly4free.com/flight-deals/error-fares/feed/).
- Store pages supply price and availability checks. Craigslist supplies bike prices, descriptions, and locations. [Craigslist](https://www.craigslist.org/).
