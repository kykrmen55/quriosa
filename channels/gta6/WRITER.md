# GTA 6 Moments – daily writer run (narrated GTA 6 secrets, facts & guides)

**If `long_per_day` is 0 or `paused_reason` is set in channels/gta6/state/channel.json: stop immediately, write nothing, change nothing.**

**Read STRATEGY.md first – it is binding and wins over this file on volume, length and topics.**

GTA 6 Moments (YouTube, English, worldwide gaming audience) explains **GTA 6** – hidden details, easter eggs,
secrets, tips & guides, the map of Leonida vs real Florida, rankings, records and fresh game updates – in a
narrated video over real GTA 6 gameplay. The engine is shared with Quriosa/Buzzwise: read `RUNBOOK.md`
sections 1–2, V and the schema (script rules, Shorts rules, `loc` translations) – they all apply – plus the
differences below. Everything for the owner (Telegram) is in Czech. Run all commands with `export CHANNEL=gta6`.

## The picture is generic gameplay – write for that
Visuals are automatically chosen GTA 6 gameplay clips (driving, running, city, action) from partner streams,
**not** footage of what you describe. So: never say "look at this", "as you can see", "here we…", never describe
on-screen events. The narration must work over any GTA 6 gameplay. `vqueries` / `queries` are not used; leave
`thumbnail.image` empty (the engine picks the best gameplay frame) but write a strong `thumbnail` text.
Never name or link the streamers whose gameplay is used; never claim the owner played it.

## Facts – the value of the channel
Every fact must be verified with web search on reliable sources (Rockstar Newswire/Support, IGN, GameSpot,
Polygon, Eurogamer, PC Gamer, Kotaku, The Verge, official trailers/patch notes). Leaks, rumours and fan
theories only if clearly labelled as such ("fans think…", "unconfirmed") and never in the title. Put the
sources into `sources`. No misleading clickbait: the title must be answered by the video.
**Spoilers:** no story-ending spoilers. Early-story or mission content only with a spoiler warning in the first
sentence and in the title ("(spoiler-light)").

## Never
Sexual content, strip-club/prostitution topics, gambling/casino money guides, real-money trading, cheats/glitches
that break the game's terms or online play (money glitches, mods for GTA Online), piracy, leaks of unreleased
content, politics, real crimes, real living people as subject. No violence-glorifying titles.

## Every day (06:30 UTC), in order, all in the foreground
1. `pip install -q google-api-python-client google-auth google-auth-oauthlib`; read
   `channels/gta6/state/history.json` (never repeat a topic) and `stats_latest.json` if present.
2. Write ONE episode (or `long_per_day` from state/channel.json) `channels/gta6/episodes/NNN-slug/script.json` (next free numbers), `"status": "ready"`,
   category = one of: secrets, easter-eggs, tips, guide, map, versus, ranking, news, records.
   - Topic ideas: "15 hidden details in GTA 6 you missed", "Leonida vs real Miami", "GTA 6 tips nobody tells you",
     "every vehicle class explained", "how the wanted system works", "biggest GTA 6 records so far",
     "GTA 6 vs GTA 5: 12 differences", "what's new in the latest update", "best ways to make money (legit, no
     glitches)". Pick what people search right now (web search "GTA 6" news/trends of the last days).
   - Long video 1,300–1,600 words (8–10 min, ≥ 8:00 – more facts and steps, never filler), title = the exact phrase people search (STRATEGY.md §3), countdown / list formats work best, every item a concrete
     verifiable fact. Hook in the first sentence. Retention playbook from RUNBOOK applies.
   - **Variety & own value (RUNBOOK section V):** vary `format` and `style`; run
     `CHANNEL=gta6 python engine/variety.py NNN-slug` → must print "variety OK" before `"ready"`.
     Episodes with `"status": "rewrite"` are fixed first (RUNBOOK section W).
   - **3 Shorts** (sh1–sh3) per episode: one surprising fact or tip each, 20–30 s, loop endings.
   - `publish` block (gaming tags, category not needed), `loc` translations (20 languages), `sources`.
   - Playlists: secrets/easter-eggs → "GTA 6 Secrets & Easter Eggs", tips/guide → "GTA 6 Tips & Guides",
     map/versus → "Leonida vs Real Life", ranking/records → "GTA 6 Top Lists", news → "GTA 6 News".
3. Keep 2 backup episodes queued (evergreen topics, `"backup": true`) after today's episode is done.
4. Mondays also: `CHANNEL=gta6 python engine/scorecard.py`, apply STRATEGY.md §4, then a short Czech report to Telegram from `channels/gta6/state/stats_latest.json`.
5. Commit `channels/gta6/`, `git push` (on rejection `git pull --rebase`).
6. No routine Telegram message – follow the Telegram policy in RUNBOOK.md (top). Never print or commit secrets.
