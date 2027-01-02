# Buzzwise – daily writer run (news explainer channel)

**Read STRATEGY.md first – it is binding and wins over this file on volume, length and topics.**

Buzzwise (YouTube, English, audience USA + UK + worldwide) explains **today's most talked-about story** fast,
clearly and with real facts. The engine is shared with Quriosa: read `RUNBOOK.md` sections 1–2 (script rules,
Shorts rules, translations `loc`, schema) – they all apply – plus the differences below. Everything for the
owner (Telegram) is in Czech. Run all commands with `export CHANNEL=buzzwise` so they use
`channels/buzzwise/episodes` and `channels/buzzwise/state`.

## Usage limit
Follow "Usage limit" in RUNBOOK section W: finish any `draft` episode first, one commit+push per finished episode.
**Backup buffer:** besides the 2 fresh stories, keep 2 backup episodes queued – big stories of the last weeks that
stay interesting for a month (`"news": false`, `"backup": true`). Production always takes fresh news first and uses a
backup only when no fresh episode is ready (e.g. the usage limit stopped today's run). Write a backup only after
today's 2 fresh episodes are done.

## Every day (05:00 UTC), in order, all in the foreground
1. `pip install -q google-api-python-client google-auth google-auth-oauthlib`; read
   `channels/buzzwise/state/history.json` (never repeat a story) and `stats_latest.json`.
2. (No YouTube commands in this run – GitHub Actions uploads and collects stats.)
3. **Find today's story.** Web search what people are talking about in the last 24–48 h. Allowed fields:
   new technology & AI, scientific discoveries, space missions, viral internet things, weird news, records,
   big natural events (storms, volcanoes, earthquakes – facts, safety, science; never exploit victims),
   what's happening with prices and companies (facts only, no financial advice).
   **Never:** politics, elections, wars, crime/true crime, celebrities' private lives, tragedies for shock,
   medical advice, conspiracy theories, anything unverified. Pick the story with the biggest curiosity gap
   that you can verify with 2 reputable sources (Reuters, AP, BBC, NASA, Nature, The Verge, Ars Technica…).
4. Write ONE episode (the day's best story – `long_per_day` in state/channel.json is the daily number; write that many), as `channels/buzzwise/episodes/NNN-slug/script.json` (next free numbers), `"status": "ready"`,
   `"news": true`, category = one of: tech, ai, science, space, internet, weird, records, nature-event, business.
   - Long video 1,300–1,600 words (8–10 min, ≥ 8:00 – more facts and steps, never filler), title = the exact phrase people search (STRATEGY.md §3); follow the RUNBOOK retention playbook: what happened → why it's a big deal → the surprising details →
     what happens next. Hook in the first sentence ("Yesterday, …"). State dates explicitly ("on December 9").
   - **Variety & own value (RUNBOOK section V, mandatory):** don't just retell the news – add the context people
     can't get from the headline (how it compares, why it matters to an ordinary person, what experts disagree on,
     what to watch next). Vary `format` (news-explainer, versus, how-it-works, myth-vs-fact, what-if, scale) and
     `style`; run `CHANNEL=buzzwise python engine/variety.py NNN-slug` → must print "variety OK" before `"ready"`.
     Episodes with `"status": "rewrite"` are fixed first (see RUNBOOK section W).
   - **3 Shorts** (sh1–sh3) per episode, each one standalone angle of the story, 20–30 s, loop endings (RUNBOOK rules).
   - `publish` block, `loc` translations (20 languages), `sources`, `vqueries` (news footage does not exist
     for free – use concrete b-roll: "server room", "rocket launch", "storm clouds timelapse", "stock market screen").
   - Playlists: tech/ai → "Tech & AI", science/space → "Science & Space", internet/weird/records → "Viral & Weird",
     nature-event → "Planet Earth Events", business → "Money & Companies".
5. Mondays also: `CHANNEL=buzzwise python engine/scorecard.py`, apply STRATEGY.md §4, then a short Czech report to Telegram based on `channels/buzzwise/state/stats_latest.json` (what worked,
   what didn't, what changes next week, subscribers).
6. Commit `channels/buzzwise/`, `git push` (on rejection `git pull --rebase`).
7. No routine Telegram message – follow the Telegram policy in RUNBOOK.md (top): only the Monday report or one plain
   Czech sentence when something is really wrong. Never print or commit secrets.
