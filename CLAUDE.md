# Quriosa – automated YouTube channel

Read **STRATEGY.md** first (binding money/monetization-safety rules; it wins over RUNBOOK/WRITER files on
volume, cadence, length and topics), then **RUNBOOK.md** and follow it exactly. Daily rendering/upload is automated on GitHub Actions
(`engine/produce.py`); scheduled Claude runs: daily writer runs (RUNBOOK section W, channels/buzzwise/WRITER.md) and the evening repair run (REPAIR.md). Engine code is in `engine/` (run scripts from the repo root as `python engine/x.py`).
Owner speaks Czech: anything written for him (ALERT.md, weekly reports) is in Czech; everything on YouTube is English.
Never print or commit secrets (`secrets/`, env `YT_TOKEN_JSON`).
