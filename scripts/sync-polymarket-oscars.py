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

GAMMA_API_BASE = "https://gamma-api.polymarket.com"
CLOB_API_BASE = "https://clob.polymarket.com"
OUT_FILE = Path("data/oscars-2026-polymarket.json")

HISTORY_DAYS = int(os.environ.get("HISTORY_DAYS", "210"))
EVENT_PAGE_SIZE = int(os.environ.get("POLYMARKET_EVENT_PAGE_SIZE", "200"))
EVENT_PAGE_LIMIT = int(os.environ.get("POLYMARKET_EVENT_PAGE_LIMIT", "40"))
HISTORY_CONCURRENCY = int(os.environ.get("POLYMARKET_HISTORY_CONCURRENCY", "8"))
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


def fetch_json(base_url, endpoint, params=None, retries=6):
    params = params or {}
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None and v != ""})
    url = f"{base_url}{endpoint}"
    if query:
        url = f"{url}?{query}"

    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0",
        },
    )

    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=40) as res:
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
                base_wait = 0.8 * (attempt + 1)
                jitter = random.uniform(0.05, 0.4)
                time.sleep(max(base_wait + jitter, retry_after_seconds))
                continue
            body = err.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Request failed ({err.code}) for {url}: {body}") from err
        except Exception:
            if attempt == retries - 1:
                raise
            time.sleep(0.7 * (attempt + 1) + random.uniform(0.05, 0.35))

    raise RuntimeError(f"Request failed after retries: {url}")


def slugify(value):
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def clean_market_name(name):
    text = (name or "Unknown").strip()
    text = re.sub(r"\s*::\s*", " - ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def parse_float(value):
    try:
        if value is None or value == "":
            return None
        return float(value)
    except Exception:
        return None


def to_cents(value):
    number = parse_float(value)
    if number is None:
        return None
    return int(round(max(0.0, min(1.0, number)) * 100))


def parse_json_array(value):
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return parsed
        except Exception:
            return []
    return []


def canonical_category_name(name):
    aliases = {
        "best music (original score)": "Best Original Score",
        "best music (original song)": "Best Original Song",
        "best animated feature": "Best Animated Feature Film",
        "best documentary feature": "Best Documentary Feature Film",
        "best animated short": "Best Animated Short Film",
        "best live action short": "Best Live Action Short Film",
        "best documentary short": "Best Documentary Short Film",
    }
    return aliases.get(name.strip().lower(), name.strip())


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

    return category_map.get(name, ["critics", "bafta", "oscars"])


def extract_nominee_name(question):
    match = re.match(r"(?i)^Will\s+(.+?)\s+win\b", (question or "").strip())
    if match:
        return clean_market_name(match.group(1))
    return clean_market_name(question)


def is_tie_name(name):
    return name.strip().lower() == "tie"


def list_oscar_winner_events():
    events = []
    offset = 0

    for _ in range(EVENT_PAGE_LIMIT):
        page = fetch_json(
            GAMMA_API_BASE,
            "/events",
            {
                "closed": "false",
                "active": "true",
                "limit": EVENT_PAGE_SIZE,
                "offset": offset,
            },
        )

        if not page:
            break

        for event in page:
            title = (event.get("title") or "").strip()
            match = re.match(r"(?i)^Oscars\s+2026:\s*(.+?)\s+Winner\s*$", title)
            if not match:
                continue

            category_name = canonical_category_name(match.group(1).strip())
            if category_name not in OFFICIAL_CATEGORY_NAMES:
                continue

            events.append(
                {
                    "id": str(event.get("id")),
                    "title": title,
                    "category_name": category_name,
                    "slug": event.get("slug"),
                    "volume": parse_float(event.get("volume")) or 0,
                }
            )

        offset += len(page)
        if len(page) < EVENT_PAGE_SIZE:
            break

    by_category = {}
    for event in events:
        existing = by_category.get(event["category_name"])
        if not existing or event["volume"] > existing["volume"]:
            by_category[event["category_name"]] = event

    return by_category


def build_category_from_event(event_info):
    payload = fetch_json(GAMMA_API_BASE, f"/events/{event_info['id']}")
    markets = []

    for market in payload.get("markets", []):
        if not market.get("active") or market.get("closed"):
            continue

        market_name = extract_nominee_name(market.get("question"))
        if is_tie_name(market_name):
            continue

        outcomes = parse_json_array(market.get("outcomes"))
        outcome_prices = parse_json_array(market.get("outcomePrices"))
        clob_token_ids = parse_json_array(market.get("clobTokenIds"))

        yes_index = None
        no_index = None
        for idx, outcome in enumerate(outcomes):
            label = str(outcome).strip().lower()
            if label == "yes":
                yes_index = idx
            elif label == "no":
                no_index = idx

        yes_price = None
        no_price = None
        yes_token = None

        if yes_index is not None and yes_index < len(outcome_prices):
            yes_price = to_cents(outcome_prices[yes_index])
        if no_index is not None and no_index < len(outcome_prices):
            no_price = to_cents(outcome_prices[no_index])
        if yes_index is not None and yes_index < len(clob_token_ids):
            yes_token = str(clob_token_ids[yes_index])

        yes_bid = to_cents(market.get("bestBid"))
        yes_ask = to_cents(market.get("bestAsk"))

        if yes_bid is None:
            yes_bid = yes_price
        if yes_ask is None:
            yes_ask = yes_price

        last_price = to_cents(market.get("lastTradePrice"))
        if last_price is None:
            last_price = yes_price

        markets.append(
            {
                "ticker": str(market.get("id")),
                "name": market_name,
                "yesBid": yes_bid,
                "yesAsk": yes_ask,
                "noBid": no_price,
                "noAsk": no_price,
                "lastPrice": last_price,
                "volume": int(round(parse_float(market.get("volume")) or 0)),
                "volume24h": int(round(parse_float(market.get("volume24hr")) or 0)),
                "openInterest": 0,
                "closeTime": market.get("endDate") or market.get("endDateIso"),
                "history": [],
                "yesTokenId": yes_token,
            }
        )

    markets.sort(key=lambda item: item.get("lastPrice") if item.get("lastPrice") is not None else -1, reverse=True)

    category_name = event_info["category_name"]
    show_ids = shows_for_category(category_name)

    return {
        "id": slugify(category_name),
        "name": category_name,
        "seriesTicker": None,
        "eventTicker": event_info["id"],
        "nominationsAnnounced": NOMINATIONS_ANNOUNCED_DATE,
        "shows": [AWARD_SHOWS[show_id] for show_id in show_ids],
        "markets": markets,
    }


def fetch_history_for_token(token_id, cutoff_ts):
    if not token_id:
        return []

    payload = fetch_json(
        CLOB_API_BASE,
        "/prices-history",
        {
            "market": token_id,
            "interval": "max",
        },
    )

    raw = payload.get("history", [])
    if not isinstance(raw, list):
        return []

    filtered = []
    for point in raw:
        ts = point.get("t")
        price = parse_float(point.get("p"))
        if not isinstance(ts, int) or price is None:
            continue
        if ts < cutoff_ts:
            continue
        filtered.append((ts, price))

    if not filtered and raw:
        for point in reversed(raw):
            ts = point.get("t")
            price = parse_float(point.get("p"))
            if isinstance(ts, int) and price is not None:
                filtered = [(ts, price)]
                break

    day_last = {}
    for ts, price in filtered:
        day_last[ts // 86400] = (ts, price)

    out = []
    for _, (ts, price) in sorted(day_last.items()):
        out.append(
            {
                "ts": ts * 1000,
                "price": int(round(max(0.0, min(1.0, price)) * 100)),
            }
        )

    return out


def main():
    print("Fetching active Oscars 2026 winner events from Polymarket...")
    events_by_category = list_oscar_winner_events()
    print(f"Found {len(events_by_category)} category events.")

    categories_map = {}
    for category_name, event_info in events_by_category.items():
        try:
            category = build_category_from_event(event_info)
            categories_map[category_name] = category
        except Exception as err:
            print(f"Skipping {category_name}: {err}")

    categories = []
    for category_name in OFFICIAL_CATEGORY_NAMES:
        existing = categories_map.get(category_name)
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

    history_targets = []
    cutoff_ts = int(time.time()) - HISTORY_DAYS * 24 * 60 * 60
    for category in categories:
        for market in category["markets"]:
            history_targets.append((category["id"], market["ticker"], market.get("yesTokenId")))

    print(f"Fetching Polymarket history for {len(history_targets)} markets...")
    history_map = {}
    with ThreadPoolExecutor(max_workers=HISTORY_CONCURRENCY) as pool:
        futures = {
            pool.submit(fetch_history_for_token, token_id, cutoff_ts): (category_id, market_id)
            for category_id, market_id, token_id in history_targets
        }
        for future in as_completed(futures):
            category_id, market_id = futures[future]
            try:
                history_map[(category_id, market_id)] = future.result()
            except Exception as err:
                print(f"History unavailable for market {market_id}: {err}")
                history_map[(category_id, market_id)] = []

    for category in categories:
        for market in category["markets"]:
            market["history"] = history_map.get((category["id"], market["ticker"]), [])
            market.pop("yesTokenId", None)

    payload = {
        "season": "2026",
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": "Polymarket",
        "sourceApi": GAMMA_API_BASE,
        "categories": categories,
    }

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    market_count = sum(len(category["markets"]) for category in categories)
    print(f"Wrote {len(categories)} categories and {market_count} markets to {OUT_FILE}")


if __name__ == "__main__":
    main()
