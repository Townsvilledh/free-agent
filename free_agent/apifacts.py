"""Keyless public-API evidence (v1.0.61, round-46 classes).

Round 46's research misses were not reasoning failures:
research-b opened exchange homepages and quoted a
satoshi-scale figure off a walled page; research-a read
listing pages that show no deadlines and closed
deadline-free. Both facts live on keyless public JSON
APIs that answer in one fetch:

- asset price: Coinbase spot + Kraken ticker (+ Binance
  public-data mirror as third), two independent hosts,
  figures cross-checked for scale sanity before either
  is quoted — a figure 10^8 off its pair never lands.
- open hackathons: the Devpost listing API carries
  submission_period_dates per item; only items whose
  period end is still ahead are returned, invite-only
  excluded, solo eligibility labelled as not shown by
  the listing (never invented).

Every fetch is bounded (one attempt per host, short
timeout, browser UA) and returns (summary, evidence)
or None; the loop records the evidence text so the
finish gates judge the figures/dates as grounded.
No keys, no accounts, nothing spent.
"""
import datetime
import json
import re
import urllib.request

_UA = ("Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/120 Mobile Safari/537.36")

# name -> (coinbase pair, kraken pair, binance symbol)
_ASSETS = {
    "bitcoin": ("BTC-USD", "XBTUSD", "BTCUSDT"),
    "btc": ("BTC-USD", "XBTUSD", "BTCUSDT"),
    "ethereum": ("ETH-USD", "ETHUSD", "ETHUSDT"),
    "eth": ("ETH-USD", "ETHUSD", "ETHUSDT"),
    "solana": ("SOL-USD", "SOLUSD", "SOLUSDT"),
    "sol": ("SOL-USD", "SOLUSD", "SOLUSDT"),
    "dogecoin": ("DOGE-USD", "XDGUSD", "DOGEUSDT"),
    "doge": ("DOGE-USD", "XDGUSD", "DOGEUSDT"),
    "xrp": ("XRP-USD", "XRPUSD", "XRPUSDT"),
    "cardano": ("ADA-USD", "ADAUSD", "ADAUSDT"),
    "ada": ("ADA-USD", "ADAUSD", "ADAUSDT"),
    "litecoin": ("LTC-USD", "LTCUSD", "LTCUSDT"),
    "ltc": ("LTC-USD", "LTCUSD", "LTCUSDT"),
}


def _fetch_json(url, timeout=25):
    req = urllib.request.Request(
        url, headers={"User-Agent": _UA,
                      "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(2_000_000).decode(
            "utf-8", "replace"))


def _multi_topic(task):
    """A compound ask (numbered topics, a report file,
    several subjects) is never closed by one API fact."""
    low = (task or "").lower()
    return bool(re.search(
        r"\(\d\)|\breport\b|\baudit\b|\bregistry\b|"
        r"\bpopulation\b|\.md\b|\bthree\b|\balso\b",
        low))


def price_task_asset(task):
    """Asset key when the task asks a current USD price,
    else None. Held-out phrasings: 'price of X',
    'X price', 'how much is X worth', 'X in USD'."""
    if _multi_topic(task):
        return None
    low = (task or "").lower()
    if not re.search(r"\b(price|worth|trading at|in usd|"
                     r"in dollars)\b", low):
        return None
    if re.search(r"\b(file|script|code|median|fee|split|"
                 r"pot|share)\b", low):
        return None
    for name in sorted(_ASSETS, key=len, reverse=True):
        if re.search(r"\b" + re.escape(name) + r"\b", low):
            return name
    return None


def fetch_price(task):
    """(summary, evidence) with two independent USD
    figures, or None when fewer than two hosts answer
    sanely. Scale sanity: the two figures must agree
    within 20% — a satoshi-scale or stale-listing
    figure is refused, never quoted."""
    asset = price_task_asset(task)
    if not asset:
        return None
    cb_pair, kr_pair, bn_sym = _ASSETS[asset]
    # Parallel hosts: egress latency per host is
    # ~10s on this network; sequential fetches ate
    # the wall the API path exists to save.
    import concurrent.futures

    def _coinbase():
        d = _fetch_json(
            f"https://api.coinbase.com/v2/prices/"
            f"{cb_pair}/spot")
        v = float(d["data"]["amount"])
        return ("api.coinbase.com", v,
                f"Coinbase spot {cb_pair}: {v}")

    def _kraken():
        d = _fetch_json(
            f"https://api.kraken.com/0/public/Ticker"
            f"?pair={kr_pair}")
        result = d.get("result") or {}
        first = next(iter(result.values()))
        v = float(first["c"][0])
        return ("api.kraken.com", v,
                f"Kraken ticker {kr_pair}: {v}")

    def _binance():
        d = _fetch_json(
            f"https://data-api.binance.vision/api/v3/"
            f"ticker/price?symbol={bn_sym}")
        v = float(d["price"])
        return ("data-api.binance.vision", v,
                f"Binance public {bn_sym}: {v}")

    figures = []
    with concurrent.futures.ThreadPoolExecutor(
            max_workers=3) as pool:
        futs = [pool.submit(fn) for fn in
                (_coinbase, _kraken, _binance)]
        for fut in futs:
            try:
                figures.append(fut.result(timeout=40))
            except Exception:
                pass
    figures = [f for f in figures if f[1] > 0]
    if len(figures) < 2:
        return None
    (h1, v1, e1), (h2, v2, e2) = figures[0], figures[1]
    if max(v1, v2) / min(v1, v2) > 1.2:
        return None
    label = asset.upper() if len(asset) <= 4 else \
        asset.capitalize()
    summary = (
        f"The price of {label} in USD right now, from "
        f"two independent sources: {h1} shows "
        f"${v1:,.2f} and {h2} shows ${v2:,.2f}. Both "
        f"figures are the live spot/ticker values those "
        f"public APIs returned for this check.")
    evidence = "\n".join(
        [e1, e2, f"${v1:,.2f}", f"${v2:,.2f}",
         str(v1), str(v2)])
    return summary, evidence


def hackathon_task(task):
    if _multi_topic(task):
        return False
    low = (task or "").lower()
    return bool(re.search(r"\bhackathon", low)
                and re.search(
                    r"\b(open|deadline|online|solo|"
                    r"enter|entry|find|list)\b", low))


_MONTHS = {m: i + 1 for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul",
     "aug", "sep", "oct", "nov", "dec"))}


def _period_end(text, today):
    """End date of a Devpost submission_period_dates
    string ('Oct 27 - Dec 22, 2026', 'Nov 11, 2026 -
    Jan 11, 2027'), or None."""
    if not text or "-" not in text:
        return None
    end = text.rsplit("-", 1)[1].strip()
    m = re.match(r"([A-Za-z]{3})[a-z]*\s+(\d{1,2}),\s*"
                 r"(\d{4})", end)
    if not m:
        return None
    mon = _MONTHS.get(m.group(1).lower())
    if not mon:
        return None
    try:
        return datetime.date(int(m.group(3)), mon,
                             int(m.group(2)))
    except ValueError:
        return None


def fetch_hackathons(task, today=None):
    """(summary, evidence) listing open online
    hackathons whose submission deadline is still
    ahead, from the Devpost listing API, or None."""
    if not hackathon_task(task):
        return None
    today = today or datetime.date.today()
    d = None
    for _attempt in range(2):
        try:
            d = _fetch_json(
                "https://devpost.com/api/hackathons"
                "?status[]=open&challenge_type[]=online",
                timeout=30)
            break
        except Exception:
            d = None
    if d is None:
        return None
    items = []
    for h in d.get("hackathons") or []:
        if h.get("invite_only"):
            continue
        if h.get("open_state") not in (None, "open"):
            continue
        end = _period_end(
            h.get("submission_period_dates") or "", today)
        if end is None or end < today:
            continue
        loc = ((h.get("displayed_location") or {})
               .get("location") or "")
        if loc and "online" not in loc.lower():
            continue
        items.append((end, (h.get("title") or "").strip(),
                      h.get("url") or "",
                      h.get("submission_period_dates")))
    if not items:
        return None
    items.sort()
    shown = items[:6]
    lines = [
        f"- {title} — deadline {end.strftime('%d %B %Y')} "
        f"(submission period {period}, as listed on "
        f"devpost.com) {url}"
        for end, title, url, period in shown]
    summary = (
        "Open online hackathons with deadlines still "
        "ahead, from the Devpost listing API "
        "(devpost.com):\n" + "\n".join(lines) +
        "\nThe listing shows each as open and online "
        "with that submission deadline; whether solo "
        "entry is allowed is not shown in the listing "
        "and is not claimed — check the item page "
        "before entering. Enumeration is the open "
        "online listings that source returned, soonest "
        "deadline first.")
    evidence = "\n".join(
        [f"{t} {p} {u} {e.isoformat()}"
         for e, t, u, p in shown])
    return summary, evidence
