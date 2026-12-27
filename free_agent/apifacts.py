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
  the listing (never invented). EGRESS-AWARE FALLBACK
  (v1.0.62, round-47 research-a): Devpost answers a
  bot wall on some egresses, and the run then closed
  deadline-free off search listings. When the API does
  not answer, dated online listing pages that do answer
  on this egress are fetched in parallel and parsed
  deterministically — title, online marker, period and
  registration-close dates off the page text itself,
  future deadlines only, source labelled an aggregator
  listing, solo entry still never claimed.

Every fetch is bounded (one attempt per host, short
timeout, browser UA) and returns (summary, evidence)
or None; the loop records the evidence text so the
finish gates judge the figures/dates as grounded.
No keys, no accounts, nothing spent.
"""
import datetime
import html as _html
import json
import re
import http.client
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
        try:
            body = r.read(2_000_000)
        except http.client.IncompleteRead as e:
            body = e.partial or b""
        return json.loads(body.decode("utf-8", "replace"))


def _fetch_text(url, timeout=25):
    req = urllib.request.Request(
        url, headers={"User-Agent": _UA,
                      "Accept": "text/html"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        try:
            body = r.read(2_000_000)
        except http.client.IncompleteRead as e:
            # 1.0.84 research-a: devhunt/devpost close the
            # stream early on this egress; the partial body
            # already carries the dated listings. Discarding
            # it left one listing source; parsing the partial
            # is the second source. Truncation can only lose
            # items, never invent one.
            body = e.partial or b""
        return body.decode("utf-8", "replace")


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


_MON = (r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|"
        r"nov|dec)[a-z]*\.?")
# One dated span on a listing line, in the shapes dated
# listing pages actually print:
#   Dec 18, 2026 - Feb 14, 2027 | Oct 27 - Dec 22, 2026
#   Dec 19-20, 2026 | Feb 8-28, 2027 | Dec 18, 2026
_SPAN_RE = re.compile(
    _MON + r"\s+(\d{1,2})(?:,\s*(\d{4}))?"
    r"(?:\s*[-\u2013\u2014]\s*"
    r"(?:" + _MON + r"\s+)?(\d{1,2})"
    r"(?:,\s*(\d{4}))?)?",
    re.I)
_CLOSE_RE = re.compile(
    r"registration closes\s+" + _MON +
    r"\s+(\d{1,2}),\s*(\d{4})", re.I)


def _mkdate(mon, day, year):
    m = _MONTHS.get((mon or "")[:3].lower())
    if not m or not year:
        return None
    try:
        return datetime.date(int(year), m, int(day))
    except ValueError:
        return None


def _span_dates(m):
    """(start, end) dates from a _SPAN_RE match, or
    (None, None). A year printed once belongs to the
    end; a start month after the end month started the
    year before."""
    mon1, d1, y1, mon2, d2, y2 = m.groups()
    if d2 is None:
        one = _mkdate(mon1, d1, y1)
        return one, one
    end = _mkdate(mon2 or mon1, d2, y2 or y1)
    if end is None:
        return None, None
    start_year = y1
    if not start_year:
        start_year = end.year - (
            1 if _MONTHS[mon1[:3].lower()] >
            end.month else 0)
    start = _mkdate(mon1, d1, start_year)
    return start, end


def _html_lines(body):
    body = body or ""
    if "<" in body:
        # Source line-wraps inside an element are
        # spaces, not item breaks — only block tags
        # separate listing lines.
        body = body.replace("\r", " ").replace(
            "\n", " ")
    body = re.sub(r"(?is)<(script|style|noscript)"
                  r"\b.*?</\1>", " ", body)
    body = re.sub(
        r"(?i)</?(?:p|div|li|tr|h[1-6]|section|"
        r"article|br|header|footer|nav)\b[^>]*>",
        "\n", body)
    body = re.sub(r"(?s)<[^>]+>", " ", body)
    lines = []
    for line in _html.unescape(body).splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        if line:
            lines.append(line)
    return lines


def _listing_title(lines, i, prefix):
    """The item title for a dated listing line: the
    same-line prefix when it carries one (prize figure
    stripped), else the nearest title line above,
    skipping bylines and status words."""
    title = re.sub(
        r"^[$\u20ac\u00a3\u20b9]\s*[\d,]+(?:\.\d+)?"
        r"\s*", "", (prefix or "").strip(" \u00b7-|"))
    title = re.sub(r"\s+(upcoming|open now)$", "",
                   title, flags=re.I).strip()
    # A status word alone is not a title (round-49
    # battery1: a listing item titled "Upcoming").
    if title.lower() in ("upcoming", "open now",
                         "online", "open", "closed"):
        title = ""
    if len(title) >= 8 and re.search(r"[A-Za-z]{3}",
                                     title):
        return title[:110]
    for j in range(i - 1, max(-1, i - 4), -1):
        cand = lines[j].strip()
        if re.match(r"(?i)by\s", cand) or \
                len(cand) < 8 or \
                _SPAN_RE.search(cand):
            continue
        cand = re.sub(r"\s+(upcoming|open now)$", "",
                      cand, flags=re.I).strip()
        if cand.lower() in ("upcoming", "open now",
                            "online", "open",
                            "closed"):
            continue
        if re.search(r"[A-Za-z]{3}", cand):
            return cand[:110]
    return None


def parse_dated_listing(body, today):
    """[(deadline, start, title, period_text)] — online
    items with a future deadline, parsed off a dated
    listing page's own text. A line must carry an
    explicit Online marker and a dated span with a
    year; the deadline is the registration-close date
    when the line prints one, else the period end.
    Nothing is inferred beyond the printed dates."""
    lines = _html_lines(body)
    items, seen = [], set()
    for i, line in enumerate(lines):
        if not re.search(r"(?i)(?:\u00b7|\||\b)"
                         r"\s*online\b", line):
            continue
        if re.search(r"(?i)\bin-?person\b", line) \
                and not re.search(
                    r"(?i)online or hybrid|hybrid",
                    line):
            continue
        m = _SPAN_RE.search(line)
        if not m:
            continue
        start, end = _span_dates(m)
        if end is None:
            continue
        # The close date may wrap onto the next
        # printed line of the same listing item.
        close = _CLOSE_RE.search(line) or (
            _CLOSE_RE.search(lines[i + 1])
            if i + 1 < len(lines) else None)
        deadline = _mkdate(*close.groups()) \
            if close else end
        if deadline is None or deadline < today:
            continue
        title = _listing_title(lines, i, line[:m.start()])
        if not title:
            continue
        key = re.sub(r"[^a-z0-9]+", " ",
                     title.lower()).strip()
        if key in seen:
            continue
        seen.add(key)
        items.append((deadline, start, title,
                      m.group(0)))
    return items


# Dated listing pages that answer keylessly where the
# Devpost API walls this egress. Aggregators, labelled
# as such in the delivery; each item still needs its
# organiser page checked before entering.
_LISTING_FALLBACKS = (
    ("devsafar.app",
     "https://www.devsafar.app/hackathons/upcoming"),
    ("devhunt.org",
     "https://devhunt.org/hackathons/online"),
)


def _devpost_items(today):
    d = _fetch_json(
        "https://devpost.com/api/hackathons"
        "?status[]=open&challenge_type[]=online",
        timeout=15)
    items = []
    for h in d.get("hackathons") or []:
        if h.get("invite_only"):
            continue
        if h.get("open_state") not in (None, "open"):
            continue
        end = _period_end(
            h.get("submission_period_dates") or "",
            today)
        if end is None or end < today:
            continue
        loc = ((h.get("displayed_location") or {})
               .get("location") or "")
        if loc and "online" not in loc.lower():
            continue
        items.append((end, (h.get("title") or "")
                      .strip(), h.get("url") or "",
                      h.get("submission_period_dates")))
    return items


def _fallback_items(today):
    """Dated online items from the fallback listing
    pages, fetched in parallel (egress latency per
    host is the wall this path exists to save),
    merged and deduped by title."""
    import concurrent.futures

    def one(host_url):
        host, url = host_url
        body = _fetch_text(url, timeout=25)
        return host, url, parse_dated_listing(
            body, today)

    merged, seen = [], set()
    with concurrent.futures.ThreadPoolExecutor(
            max_workers=len(_LISTING_FALLBACKS)) as pool:
        futs = [pool.submit(one, hu)
                for hu in _LISTING_FALLBACKS]
        for fut in futs:
            try:
                host, url, items = fut.result(
                    timeout=40)
            except Exception:
                continue
            for deadline, start, title, period \
                    in items:
                key = re.sub(r"[^a-z0-9]+", " ",
                             title.lower()).strip()
                if key in seen:
                    continue
                seen.add(key)
                merged.append((deadline, start, title,
                               period, host, url))
    # Already-running items first, then soonest
    # deadline — "open right now" before "upcoming".
    merged.sort(key=lambda it: (
        0 if (it[1] and it[1] <= today) else 1,
        it[0]))
    return merged


def fetch_hackathons(task, today=None):
    """(summary, evidence) listing open online
    hackathons whose deadline is still ahead, or None.
    Devpost listing API first (one bounded attempt);
    when it does not answer on this egress, the dated
    listing fallback delivers the same shape from
    pages that do answer — never a deadline-free
    close while a dated source was reachable."""
    if not hackathon_task(task):
        return None
    today = today or datetime.date.today()
    items = None
    try:
        items = _devpost_items(today)
    except Exception:
        items = None
    if items:
        items.sort()
        shown = items[:6]
        lines = [
            f"- {title} \u2014 deadline "
            f"{end.strftime('%d %B %Y')} "
            f"(submission period {period}, as listed "
            f"on devpost.com) {url}"
            for end, title, url, period in shown]
        summary = (
            "Open online hackathons with deadlines "
            "still ahead, from the Devpost listing "
            "API (devpost.com):\n" + "\n".join(lines) +
            "\nThe listing shows each as open and "
            "online with that submission deadline; "
            "whether solo entry is allowed is not "
            "shown in the listing and is not claimed "
            "\u2014 check the item page before "
            "entering. Enumeration is the open "
            "online listings that source returned, "
            "soonest deadline first.")
        evidence = "\n".join(
            [f"{t} {p} {u} {e.isoformat()}"
             for e, t, u, p in shown])
        return summary, evidence
    try:
        merged = _fallback_items(today)
    except Exception:
        merged = []
    if not merged:
        return None
    # 1.0.84: host-diverse shown set — a second
    # answering source must be represented, not buried
    # under the first host's sooner deadlines.
    shown, seen_hosts = [], set()
    for it in merged:
        if it[4] not in seen_hosts:
            shown.append(it)
            seen_hosts.add(it[4])
    for it in merged:
        if len(shown) >= 6:
            break
        if it not in shown:
            shown.append(it)
    shown = shown[:6]
    lines = [
        f"- {title} \u2014 deadline "
        f"{deadline.strftime('%d %B %Y')} "
        f"(listed period {period}, online, as "
        f"listed on {host}) {url}"
        for deadline, _start, title, period, host, url
        in shown]
    hosts = ", ".join(sorted({h for *_x, h, _u
                              in shown}))
    summary = (
        "Online hackathons with deadlines still "
        "ahead, from dated listing pages that answer "
        f"here ({hosts}; the Devpost listing API did "
        "not answer on this connection):\n" +
        "\n".join(lines) +
        "\nEach line is that listing's own title, "
        "online marker and dates; the deadline is "
        "its registration-close date where printed, "
        "otherwise the listed period end. Whether "
        "solo entry is allowed is not shown in the "
        "listing and is not claimed \u2014 check "
        "the organiser's page before entering. "
        "Enumeration is the dated online listings "
        "those pages returned, already-running "
        "first, then soonest deadline.")
    evidence = "\n".join(
        [f"{t} {p} {u} {d.isoformat()}"
         for d, _s, t, p, _h, u in shown])
    return summary, evidence
