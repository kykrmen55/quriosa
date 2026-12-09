# Buzzwise – daily writer run (news explainer channel)

Buzzwise (YouTube, English, audience USA + UK + worldwide) explains **today's most talked-about story** fast,
clearly and with real facts. The engine is shared with Quriosa: read `RUNBOOK.md` sections 1–2 (script rules,
Shorts rules, translations `loc`, schema) – they all apply – plus the differences below. Everything for the
owner (Telegram) is in Czech. Run all commands with `export CHANNEL=buzzwise` so they use
`channels/buzzwise/episodes` and `channels/buzzwise/state`.

## Every day (05:00 UTC), in order, all in the foreground
1. `pip install -q google-api-python-client google-auth google-auth-oauthlib`; read
   `channels/buzzwise/state/history.json` (never repeat a story) and `stats_latest.json`.
2. `CHANNEL=buzzwise python engine/youtube.py stats 28` (skip if it fails on day one).
3. **Find today's story.** Web search what people are talking about in the last 24–48 h. Allowed fields:
   new technology & AI, scientific discoveries, space missions, viral internet things, weird news, records,
   big natural events (storms, volcanoes, earthquakes – facts, safety, science; never exploit victims),
   what's happening with prices and companies (facts only, no financial advice).
   **Never:** politics, elections, wars, crime/true crime, celebrities' private lives, tragedies for shock,
   medical advice, conspiracy theories, anything unverified. Pick the story with the biggest curiosity gap
   that you can verify with 2 reputable sources (Reuters, AP, BBC, NASA, Nature, The Verge, Ars Technica…).
4. Write TWO episodes (2 different stories of the day; the second may be yesterday's still-trending story), each `channels/buzzwise/episodes/NNN-slug/script.json` (next free numbers), `"status": "ready"`,
   `"news": true`, category = one of: tech, ai, science, space, internet, weird, records, nature-event, business.
   - Long video 1,500–1,800 words (≥ 10:00): what happened → why it's a big deal → the surprising details →
     what happens next. Hook in the first sentence ("Yesterday, …"). State dates explicitly ("on December 9").
   - **3 Shorts** (sh1–sh3) per episode, each one standalone angle of the story, 20–30 s, loop endings (RUNBOOK rules).
   - `publish` block, `loc` translations (20 languages), `sources`, `vqueries` (news footage does not exist
     for free – use concrete b-roll: "server room", "rocket launch", "storm clouds timelapse", "stock market screen").
   - Playlists: tech/ai → "Tech & AI", science/space → "Science & Space", internet/weird/records → "Viral & Weird",
     nature-event → "Planet Earth Events", business → "Money & Companies".
5. Weekly (Mondays) also: comments (RUNBOOK 4b with `CHANNEL=buzzwise`) and a 5-line Czech report to Telegram.
6. Commit `channels/buzzwise/`, `git push` (on rejection `git pull --rebase`).
7. Telegram: `python engine/notify.py "📰 Buzzwise – dnešní témata: <title 1> · <title 2>. Výroba začne v 9:05, videa vyjdou dnes odpoledne a večer, Shorts během dne."`
   Your turn ends only after this message. Never print or commit secrets.
