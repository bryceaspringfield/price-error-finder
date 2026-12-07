# Price error finder

Retail deals and error fares with estimated discounts and store price checks.

![Deals page showing category filters, prices, and source posts](docs/images/deals.png)

[Browse deals](https://bryceaspringfield.github.io/price-error-finder/) · [Browse used bikes](https://bryceaspringfield.github.io/price-error-finder/bikes.html)

## Features

- Filter deals by category, price, discount, seller, age, estimated chance of fulfillment, and store check status.
- Follow store links when available, or open the original deal post.
- Browse Craigslist Boston bike listings with price, distance, size, and condition checks.

## Run on ORCD

Use the configured project workspace and website request broker. The export command needs an existing deals database.

```bash
python3 10_deals/code/check.py --probe
python3 10_deals/code/export_site.py --no-push
python3 -m http.server --bind 127.0.0.1 --directory 99_overall/writeup/site
```

## Layout

| Path | Contents |
| --- | --- |
| `10_deals/` | Feed configuration, collection, scoring, and site export |
| `20_verify/` | Store price and availability checks |
| `99_overall/writeup/site/` | Deals and bike pages |

## Data and publishing

- Slickdeals, Reddit, retailer deal feeds, and fare trackers supply deal posts. [Feed list](10_deals/input/feeds.tsv)
- Store pages supply price and availability checks. Craigslist supplies bike listings.
- The checked-in Slurm jobs schedule the next run for 07:00 ET when the host uses ET. GitHub Pages serves the export.

## License

- [PolyForm Noncommercial 1.0.0](LICENSE.md): people, nonprofits, schools, public research, and government bodies may use, copy, change, and share it; commercial use is not allowed.
- Credit is appreciated but not required.
- The license covers this repository's code. Data gathered from other sites stays with its sources.
