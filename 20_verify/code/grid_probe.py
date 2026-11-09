#!/usr/bin/env python3
"""Measure which egress, client, and User-Agent each deal host answers (the /quality grid for a blocked site, 2026-10-16).

Fetches a few sample deal links per host on each cell, paced through wb_gate (3 s apart and 1 in flight an address per host), and
writes 20_verify/output/grid_<date>.tsv: host, url, egress, client, status, final host, bytes, bot check seen, price seen.
"""
import csv, glob, json, os, re, sys, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, '/home/baspring/.claude/skills/efficiency')
import wb_gate
from curl_cffi import requests as creq

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EGRESSES = ['', 'oci1', 'proton4', 'warp1', 'laptop_proton1', 'work_mit']   # '' is the node's own NAT address
FF = 'Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0'
CLIENTS = [('curl_ff_ua', None, FF), ('cffi_chrome', 'chrome', None), ('cffi_safari', 'safari', None)]
BOT_RX = re.compile(r'just a moment|cf-chl|challenge-platform|captcha|robot check|are you a human|access denied|px-captcha|datadome|perimeterx', re.I)


def proxy_of(name):
    for f in glob.glob(os.path.expanduser('~/.cache/wb_broker/egresses.d/*')):
        for line in open(f):
            p = line.rstrip('\n').split('\t')
            if p[0] == name:
                return p[1]
    return None


def fetch(url, cell, eg):
    name, imp, ua = cell
    px = proxy_of(eg) if eg else None
    if eg and not px:
        return 'no-egress', '', 0, '', ''
    with wb_gate.gate(url, route='site/' + urllib.parse.urlsplit(url).hostname, egress=eg or None, gap=3, inflight=1) as g:
        try:
            kw = dict(timeout=40, allow_redirects=True, proxies={'http': px, 'https': px} if px else None)
            r = creq.get(url, impersonate=imp, **kw) if imp else creq.get(url, headers={'User-Agent': ua}, **kw)
            body = r.text[:3_000_000]
            bot = bool(BOT_RX.search(body[:200000])) and r.status_code in (403, 429, 503, 202, 200) and len(body) < 400000
            g.done('blocked' if bot and r.status_code != 200 else r.status_code)
            return r.status_code, urllib.parse.urlsplit(r.url).hostname, len(body), int(bot), r.url[:200]
        except Exception as e:
            g.done(-1)
            return 'err:' + type(e).__name__, '', 0, '', ''


def main():
    items = json.load(open(os.path.join(ROOT, '99_overall/writeup/site/items.json')))['items']
    per, sample = {}, []
    for x in items:
        h = urllib.parse.urlsplit(x['u']).hostname
        if per.get(h, 0) < 2:
            per[h] = per.get(h, 0) + 1
            sample.append((h, x['u'], x['pr']))
    jobs = [(h, u, pr, eg, c) for (h, u, pr) in sample for eg in EGRESSES for c in CLIENTS]
    out = os.path.join(ROOT, '20_verify/output/grid_%s.tsv' % time.strftime('%Y%m%d_%H%M'))
    with ThreadPoolExecutor(24) as ex, open(out, 'w') as f:
        w = csv.writer(f, delimiter='\t'); w.writerow(['host', 'url', 'egress', 'client', 'status', 'final_host', 'bytes', 'bot', 'final_url'])
        for (h, u, pr, eg, c), res in zip(jobs, ex.map(lambda j: fetch(j[1], j[4], j[3]), jobs)):
            w.writerow([h, u[:120], eg or 'node', c[0]] + list(res)); f.flush()
    print(out)


if __name__ == '__main__':
    main()
