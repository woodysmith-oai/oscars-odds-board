#!/usr/bin/env python3
import json
import os
import random
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

API_BASE = "https://api.elections.kalshi.com/trade-api/v2"
YEAR_SUFFIX = "-26"
OUT_FILE = Path("data/oscars-2026.json")

HISTORY_DAYS = int(os.environ.get("HISTORY_DAYS", "210"))
HISTORY_INTERVAL = int(os.environ.get("HISTORY_INTERVAL", "1440"))
SERIES_CONCURRENCY = int(os.environ.get("SERIES_CONCURRENCY", "6"))
HISTORY_CONCURRENCY = int(os.environ.get("HISTORY_CONCURRENCY", "10"))
NOMINATIONS_ANNOUNCED_DATE = os.environ.get("NOMINATIONS_ANNOUNCED_DATE", "2026-01-22")

AWARD_SHOWS = {
    "globes": {"id": "globes", "short": "Globes", "name": "Golden Globes", "date": "2026-01-11"},
    "critics": {"id": "critics", "short": "Critics", "name": "Critics Choice Awards", "date": "2026-01-04"},
    "sag": {"id": "sag", "short": "SAG", "name": "SAG Awards", "date": "2026-03-01"},
    "bafta": {"id": "bafta", "short": "BAFTA", "name": "BAFTA Film Awards", "date": "2026-02-22"},
    "pga": {"id": "pga", "short": "PGA", "name": "Producers Guild Awards", "date": "2026-02-28"},
    "dga": {"id": "dga", "short": "DGA", "name": "Directors Guild Awards", "date": "2026-02-07"},
    "wga": {"id": "wga", "short": "WGA", "name": "Writers Guild Awards", "date": "2026-03-08"},
    "asc": {"id": "asc", "short": "ASC", "name": "ASC Awards", "date": "2026-03-08"},
    "ace": {"id": "ace", "short": "ACE", "name": "ACE Eddie Awards", "date": "2026-02-27"},
    "adg": {"id": "adg", "short": "ADG", "name": "Art Directors Guild Awards", "date": "2026-02-28"},
    "cdg": {"id": "cdg", "short": "CDG", "name": "Costume Designers Guild Awards", "date": "2026-02-12"},
    "mhg": {"id": "mhg", "short": "MHG", "name": "Make-Up & Hair Guild Awards", "date": "2026-02-14"},
    "ves": {"id": "ves", "short": "VES", "name": "VES Awards", "date": "2026-02-25"},
    "annie": {"id": "annie", "short": "Annies", "name": "Annie Awards", "date": "2026-02-21"},
    "oscars": {"id": "oscars", "short": "Oscars", "name": "Academy Awards", "date": "2026-03-15"},
}

OFFICIAL_CATEGORY_NAMES = [
    "Best Picture",
    "Best Director",
    "Best Actor",
    "Best Actress",
    "Best Supporting Actor",
    "Best Supporting Actress",
    "Best Casting",
    "Best Original Screenplay",
    "Best Adapted Screenplay",
    "Best International Feature Film",
    "Best Animated Feature Film",
    "Best Documentary Feature Film",
    "Best Original Score",
    "Best Original Song",
    "Best Cinematography",
    "Best Film Editing",
    "Best Production Design",
    "Best Costume Design",
    "Best Makeup and Hairstyling",
    "Best Sound",
    "Best Visual Effects",
    "Best Animated Short Film",
    "Best Live Action Short Film",
    "Best Documentary Short Film",
]


def fetch_json(endpoint, params=None, retries=5):
    params = params or {}
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None and v != ""})
    url = f"{API_BASE}{endpoint}"
    if query:
        url = f"{url}?{query}"

    req = urllib.request.Request(url, headers={"Accept": "application/json"})

    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=30) as res:
                return json.loads(res.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            if err.code == 429 or err.code >= 500:
                retry_after = err.headers.get("Retry-After")
                retry_after_seconds = 0.0
                if retry_after:
                    try:
                        retry_after_seconds = float(retry_after)
                    except ValueError:
                        retry_after_seconds = 0.0
                base_wait = 0.6 * (attempt + 1)
                jitter = random.uniform(0.05, 0.35)
                time.sleep(max(base_wait + jitter, retry_after_seconds))
                continue
            body = err.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Request failed ({err.code}) for {url}: {body}") from err
        except Exception:
            if attempt == retries - 1:
                raise
            time.sleep(0.5 * (attempt + 1) + random.uniform(0.05, 0.3))

    raise RuntimeError(f"Request failed after retries: {url}")


def slugify(value):
    value = value.lower()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    return value.strip("-")


def to_title_case(value):
    words = []
    for part in value.lower().split(" "):
        if part in {"and", "for", "of", "the"}:
            words.append(part)
        else:
            words.append(part[:1].upper() + part[1:])
    out = " ".join(words)
    out = out.replace("Imax", "IMAX").replace("Tv", "TV").replace("Vfx", "VFX")
    return out


def normalize_category_name(title):
    cleaned = re.sub(r"^\d{4}\s+Oscar\s+for\s+", "", title, flags=re.IGNORECASE)
    cleaned = re.sub(r"^Oscar\s+for\s+", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\?+$", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return to_title_case(cleaned)


def canonical_category_name(name):
    aliases = {
        "animated short film": "Best Animated Short Film",
        "best music (original score)": "Best Original Score",
        "best music (original song)": "Best Original Song",
        "best casting": "Best Casting",
        "best documentary short film": "Best Documentary Short Film",
        "best live action short film": "Best Live Action Short Film",
        "best animated feature": "Best Animated Feature Film",
        "best documentary feature": "Best Documentary Feature Film",
        "best animated short": "Best Animated Short Film",
        "best live action short": "Best Live Action Short Film",
        "best documentary short": "Best Documentary Short Film",
    }
    return aliases.get(name.lower(), name)


def clean_market_name(name):
    text = (name or "Unknown").strip()
    text = re.sub(r"\s*::\s*", " - ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def is_tie_market(market):
    ticker = (market.get("ticker") or "").upper()
    subtitle = (market.get("subtitle") or "").strip().lower()
    title = (market.get("title") or "").strip().lower()
    yes_sub_title = (market.get("yes_sub_title") or "").strip().lower()
    return (
        ticker.endswith("-TIE")
        or subtitle == "tie"
        or title == "tie"
        or yes_sub_title == "tie"
    )


def shows_for_category(category_name):
    name = category_name.lower()

    category_map = {
        "best picture": ["globes", "critics", "sag", "pga", "dga", "bafta", "oscars"],
        "best director": ["globes", "critics", "dga", "bafta", "oscars"],
        "best actor": ["globes", "critics", "sag", "bafta", "oscars"],
        "best actress": ["globes", "critics", "sag", "bafta", "oscars"],
        "best supporting actor": ["globes", "critics", "sag", "bafta", "oscars"],
        "best supporting actress": ["globes", "critics", "sag", "bafta", "oscars"],
        "best casting": ["critics", "sag", "bafta", "oscars"],
        "best original screenplay": ["globes", "critics", "wga", "bafta", "oscars"],
        "best adapted screenplay": ["globes", "critics", "wga", "bafta", "oscars"],
        "best international feature film": ["globes", "critics", "bafta", "oscars"],
        "best animated feature film": ["globes", "critics", "pga", "annie", "bafta", "oscars"],
        "best documentary feature film": ["critics", "pga", "bafta", "oscars"],
        "best original score": ["globes", "critics", "bafta", "oscars"],
        "best original song": ["globes", "critics", "bafta", "oscars"],
        "best cinematography": ["critics", "asc", "bafta", "oscars"],
        "best film editing": ["critics", "ace", "bafta", "oscars"],
        "best production design": ["critics", "adg", "bafta", "oscars"],
        "best costume design": ["critics", "cdg", "bafta", "oscars"],
        "best makeup and hairstyling": ["critics", "mhg", "bafta", "oscars"],
        "best sound": ["critics", "bafta", "oscars"],
        "best visual effects": ["critics", "ves", "bafta", "oscars"],
        "best animated short film": ["annie", "bafta", "oscars"],
        "best live action short film": ["bafta", "oscars"],
        "best documentary short film": ["bafta", "oscars"],
    }

    if name in category_map:
        return category_map[name]
    return ["critics", "bafta", "oscars"]


def list_oscar_series():
    cursor = None
    out = []
    for _ in range(50):
        payload = fetch_json("/series", {"limit": 200, "cursor": cursor})
        page_series = payload.get("series", [])
        out.extend(item for item in page_series if item.get("ticker", "").startswith("KXOSCAR"))
        cursor = payload.get("cursor")
        if not cursor:
            break
    return out


def fetch_oscar_event_for_series(series_ticker):
    payload = fetch_json(
        "/events",
        {
            "series_ticker": series_ticker,
            "with_nested_markets": "true",
            "limit": 200,
        },
    )

    def is_2026_event(item):
        event_ticker = item.get("event_ticker") or ""
        title = item.get("title") or ""
        return bool(re.search(r"-26($|[A-Z])", event_ticker)) or ("2026" in title)

    def is_oscar_winner_event(item):
        title = item.get("title") or ""
        return bool(re.search(r"(?i)\boscar\s+for\b", title))

    candidates = [
        item
        for item in payload.get("events", [])
        if is_2026_event(item) and is_oscar_winner_event(item)
    ]

    if not candidates:
        return None

    candidates.sort(
        key=lambda item: sum(1 for m in item.get("markets", []) if m.get("status") == "active"),
        reverse=True,
    )
    event = candidates[0]

    markets = []
    for market in event.get("markets", []):
        if market.get("status") != "active":
            continue
        if is_tie_market(market):
            continue

        markets.append(
            {
                "ticker": market.get("ticker"),
                "name": clean_market_name(
                    market.get("subtitle")
                    or market.get("title")
                    or market.get("yes_sub_title")
                    or market.get("no_sub_title")
                    or "Unknown"
                ),
                "yesBid": market.get("yes_bid"),
                "yesAsk": market.get("yes_ask"),
                "noBid": market.get("no_bid"),
                "noAsk": market.get("no_ask"),
                "lastPrice": market.get("last_price"),
                "volume": market.get("volume", 0),
                "volume24h": market.get("volume_24h", 0),
                "openInterest": market.get("open_interest", 0),
                "closeTime": market.get("close_time"),
                "history": [],
            }
        )

    markets.sort(key=lambda item: item.get("lastPrice") if item.get("lastPrice") is not None else -1, reverse=True)

    category_name = canonical_category_name(normalize_category_name(event.get("title", "")))
    show_ids = shows_for_category(category_name)

    return {
        "id": slugify(category_name),
        "name": category_name,
        "seriesTicker": series_ticker,
        "eventTicker": event.get("event_ticker"),
        "nominationsAnnounced": NOMINATIONS_ANNOUNCED_DATE,
        "shows": [AWARD_SHOWS[show_id] for show_id in show_ids],
        "markets": markets,
    }


def fetch_history(series_ticker, market_ticker, start_ts, end_ts):
    try:
        payload = fetch_json(
            f"/series/{series_ticker}/markets/{market_ticker}/candlesticks",
            {
                "start_ts": start_ts,
                "end_ts": end_ts,
                "period_interval": HISTORY_INTERVAL,
            },
            retries=8,
        )
    except Exception as err:
        print(f"History unavailable for {market_ticker}: {err}")
        return None

    out = []
    for candle in payload.get("candlesticks", []):
        close = ((candle.get("price") or {}).get("close"))
        end_period_ts = candle.get("end_period_ts")
        if isinstance(close, int) and isinstance(end_period_ts, int):
            out.append({"ts": end_period_ts * 1000, "price": close})

    out.sort(key=lambda item: item["ts"])
    return out


def sort_categories(categories):
    rank = {name: idx for idx, name in enumerate(OFFICIAL_CATEGORY_NAMES)}
    return sorted(categories, key=lambda c: (rank.get(c["name"], 999), c["name"]))


def main():
    print("Fetching Oscar series...")
    oscar_series = list_oscar_series()
    print(f"Found {len(oscar_series)} KXOSCAR series.")

    categories_raw = []
    failed_series = []
    with ThreadPoolExecutor(max_workers=SERIES_CONCURRENCY) as pool:
        futures = {
            pool.submit(fetch_oscar_event_for_series, series["ticker"]): series["ticker"] for series in oscar_series
        }
        for future in as_completed(futures):
            series_ticker = futures[future]
            try:
                result = future.result()
            except Exception as err:
                failed_series.append(series_ticker)
                print(f"Retry queued for {series_ticker}: {err}")
                continue
            if result:
                categories_raw.append(result)

    if failed_series:
        print(f"Retrying {len(failed_series)} failed series sequentially...")
    for series_ticker in failed_series:
        try:
            result = fetch_oscar_event_for_series(series_ticker)
            if result:
                categories_raw.append(result)
        except Exception as err:
            print(f"Skipping {series_ticker}: {err}")

    by_name = {}
    for category in categories_raw:
        name = category["name"]
        existing = by_name.get(name)
        if not existing or len(category["markets"]) > len(existing["markets"]):
            by_name[name] = category

    categories = []
    for category_name in OFFICIAL_CATEGORY_NAMES:
        existing = by_name.get(category_name)
        if existing:
            categories.append(existing)
            continue
        categories.append(
            {
                "id": slugify(category_name),
                "name": category_name,
                "seriesTicker": None,
                "eventTicker": None,
                "nominationsAnnounced": NOMINATIONS_ANNOUNCED_DATE,
                "shows": [AWARD_SHOWS[show_id] for show_id in shows_for_category(category_name)],
                "markets": [],
            }
        )

    extras = [c for c in by_name.values() if c["name"] not in OFFICIAL_CATEGORY_NAMES]
    categories.extend(sort_categories(extras))

    if not categories:
        raise RuntimeError("No 2026 Oscar category data found.")

    end_ts = int(time.time())
    start_ts = end_ts - (HISTORY_DAYS * 24 * 60 * 60)

    targets = []
    for category in categories:
        for market in category["markets"]:
            if category.get("seriesTicker"):
                targets.append((category["id"], category["seriesTicker"], market["ticker"]))

    print(f"Fetching history for {len(targets)} markets...")

    history_map = {}
    failed_history_targets = []
    with ThreadPoolExecutor(max_workers=HISTORY_CONCURRENCY) as pool:
        futures = {
            pool.submit(fetch_history, series_ticker, market_ticker, start_ts, end_ts): (category_id, market_ticker)
            for category_id, series_ticker, market_ticker in targets
        }
        for future in as_completed(futures):
            category_id, market_ticker = futures[future]
            history = future.result()
            if history is None:
                failed_history_targets.append((category_id, market_ticker))
            else:
                history_map[(category_id, market_ticker)] = history

    if failed_history_targets:
        print(f"Retrying {len(failed_history_targets)} failed history calls sequentially...")
        target_lookup = {(category_id, market_ticker): (category_id, series_ticker, market_ticker) for category_id, series_ticker, market_ticker in targets}
        for category_id, market_ticker in failed_history_targets:
            _, series_ticker, market_ticker = target_lookup[(category_id, market_ticker)]
            history = fetch_history(series_ticker, market_ticker, start_ts, end_ts)
            if history is None:
                history_map[(category_id, market_ticker)] = []
            else:
                history_map[(category_id, market_ticker)] = history

    for category in categories:
        for market in category["markets"]:
            market["history"] = history_map.get((category["id"], market["ticker"]), [])

    payload = {
        "season": "2026",
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": API_BASE,
        "categories": categories,
    }

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    market_count = sum(len(category["markets"]) for category in categories)
    print(f"Wrote {len(categories)} categories and {market_count} markets to {OUT_FILE}")


if __name__ == "__main__":
    main()
