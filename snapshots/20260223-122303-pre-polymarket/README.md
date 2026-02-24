# Oscar Odds Board (2026)

Kalshi-style odds board for 2026 Oscar category winner markets, including:
- live-ish category market snapshots from Kalshi (`YES`, `NO`, last, volume)
- nominee odds line charts per category
- chart date markers for precursor awards (`BAFTA`, `PGA`, `Annie`, etc.)
- all current Oscar winner categories (including Best Casting), populated from Kalshi when available

## 1. Pull fresh data

```bash
python3 ./scripts/sync-kalshi-oscars.py
```

Optional environment controls:
- `HISTORY_DAYS` (default `210`)
- `HISTORY_INTERVAL` (default `1440`, minutes per candle)
- `SERIES_CONCURRENCY` (default `6`)
- `HISTORY_CONCURRENCY` (default `10`)
- `NOMINATIONS_ANNOUNCED_DATE` (default `2026-01-22`)

## 2. Run locally

```bash
python3 -m http.server 5173
```

Then open `http://localhost:5173`.

## Notes

- The front-end reads from `./data/oscars-2026.json`.
- If awards date markers shift, update `AWARD_SHOWS` in `scripts/sync-kalshi-oscars.py` and run sync again.
- This uses public Kalshi endpoints; no auth keys are required for the data flow in this project.
