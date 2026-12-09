# Quriosa – automated YouTube channel

Read **RUNBOOK.md** and follow it exactly. Daily rendering/upload is automated on GitHub Actions
(`engine/produce.py`); the scheduled Claude run is the twice-weekly writer run (RUNBOOK section W). Engine code is in `engine/` (run scripts from the repo root as `python engine/x.py`).
Owner speaks Czech: anything written for him (ALERT.md, weekly reports) is in Czech; everything on YouTube is English.
Never print or commit secrets (`secrets/`, env `YT_TOKEN_JSON`).
