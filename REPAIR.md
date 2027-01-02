# Repair run (every evening, after the 20:00 status message) – fix problems so the owner never has to

The owner (Czech) wants zero work with problems: when something breaks, YOU fix it. Run unattended, no questions.
STRATEGY.md is binding: never "fix" a problem by raising volume, weakening the variety/quality gates or anything
else that could put monetization at risk.
A channel with `long_per_day` 0 or a `paused_reason` in its channel.json is paused on purpose – not a bug.
Never unpause it, never report it as a problem.

## 1. Is anything wrong? (cheap check – stop here if not)
```
python engine/daily_status.py --dry
```
and read `state/errors.json`, `channels/buzzwise/state/errors.json`, `channels/gta6/state/errors.json` and
`channels/kids/state/errors.json` (Plot Twist Stories) – entries with `"fixed": false`.
If the status line is "✅ Oba kanály jsou v pořádku a běží." AND there are no unfixed errors → end immediately,
send nothing.

## 2. Fix the cause
For every unfixed error read `step`, `error`, `output_tail`, `traceback`:
- **Code bug / crash in `engine/`** → fix the code. Verify the fix: `python -m py_compile engine/*.py` and, where
  possible, run the failing piece on a small input (`pip install -r requirements.txt` if needed). Never weaken
  safety rules to make it pass (licences, variety gate, content rules, quota limits, time budgets only up to
  what still fits the 355-min job).
- **Hang / timeout** → find the slow call, add a timeout/budget, keep the video complete with fallbacks.
- **External service down / rate limited** (Wikimedia, Pixabay, YouTube 5xx) → make the code tolerate it
  (retry with cap, fallback) if it doesn't already; otherwise nothing to fix – the next run retries.
- **YouTube quota / upload limit** (`state/upload_limit.json` from today, "exceeded the number of videos") → not a
  bug: rendered videos are cached and the next run uploads them. Nothing to fix, no Telegram message. If it happens
  several days in a row, the channel is probably not phone-verified: tell the owner once "⚠️ Tohle musíš udělat ty:
  ověř telefon na youtube.com/verify (kanál <name>) – YouTube pak dovolí nahrávat víc videí."
- **Queue empty / no scripts** (`fronta scénářů`) → write the missing episodes now: Quriosa by RUNBOOK section W,
  Buzzwise by `channels/buzzwise/WRITER.md` (complete script.json, passing `engine/variety.py`).
- **Script problem** (bad JSON, missing field, too short video) → fix that episode's `script.json`.
- **Only the owner can fix it** (YouTube login expired / `invalid_grant`, revoked permission, account issue,
  a secret missing) → do not try to work around it; go to step 4 with an owner message.

Then set `"fixed": true` and add `"fix": "<one line what you changed>"` on the handled entries.
Commit (`git add -A engine state channels/buzzwise episodes`), `git push` (on rejection `git pull --rebase`).
The evening catch-up runs (Buzzwise 20:05 UTC, Quriosa 21:15 UTC) and tomorrow's morning runs use the fix
automatically – you cannot start GitHub Actions yourself.

## 3. Same error again?
If an error with the same step + message was already marked fixed in the last 3 days, your previous fix did not
work: dig deeper (read the whole involved script), choose a more robust fix.

## 4. Telegram – exactly ONE plain Czech sentence, no technical details
- fixed: `python engine/notify.py "✅ Opraveno, videa zase vycházejí normálně."`
- owner needed: `python engine/notify.py "⚠️ Tohle musíš udělat ty: <one simple instruction>"` (e.g. "na počítači
  spusť soubor prihlasit-youtube.bat a přihlas se" – only what really requires the owner).
Never print or commit secrets.

## GTA 6 Moments (clip channel, `channels/gta6`, workflow gta6.yml, code engine/clipper.py)
Errors land in `channels/gta6/state/errors.json` (episode "clipper"). Typical fixes: Kick API/yt-dlp change
(update yt-dlp, adjust the API path), Whisper/ffmpeg failure, no new GTA VODs (nothing to fix – streamers
were offline). Never add a streamer to `sources` yourself – only the owner decides (they need permission).
Never weaken the face check or the banned-topic filter.
