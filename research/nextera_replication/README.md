# NextEra ST1 replication study (research only, paper only)

Can written rules, fed only market data, predict the vendor's trades? Result on 29 Dec 2026: **no** (0 of 9 sealed entries, 1 of 21 exact on all later days), and the closest rule loses money on real option prices. No vendor code was recovered. Nothing here is wired into the live or paper runner.

```
pip install -r requirements.txt            # Python 3.13
cp paths.example.json paths.json           # point at the private data and an output folder
python run.py paths.json                   # reproduces everything, about 1-2 minutes
python -m pytest tests -q
```

- `config.json` protocol: session split, matching windows, budgets, baselines, B changes (committed before scoring). `frozen.json` rules fixed before the sealed sessions were opened.
- `nxr/market, signals, features, engine, replay` blind side: market data only. `nxr/score, evidence, controls` read the observed events.
- Observed events, predictions, trial log, ledger and report are kept in the **private** journals repo (`research/nextera/`), because this repo is public.
- `templates/` CSV headers for real broker exports, `nxr/ingest.py` parser. `fixtures/SYNTHETIC_*` are test data only.
- `nxr/forward.py` paper-only forward logger. Hash-chained, refuses late predictions, has no order code. Tested on synthetic data, not yet run in a live market.

Limits: all sessions had been looked at in earlier work, so this is exploratory; tree-derived rules used the discovery events; option prices exist from 26 Sep 2024 only; fees and spreads are estimates.
