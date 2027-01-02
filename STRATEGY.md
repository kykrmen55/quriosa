# STRATEGY – how this operation makes money (binding for every automated run)

Written 2026-12-19 from the channels' real numbers. **Read this before RUNBOOK.md / any WRITER.md.** Where they
disagree on volume, cadence, video length or what to write, this file wins. The Telegram policy (RUNBOOK top)
is unchanged: this strategy adds no messages. The owner's personal channel **Kýkrmen is never touched**.

## 0. Goal and the one hard constraint (priority order)
1. **Never get a channel refused or removed from monetization, demonetized or terminated.** The owner said it
   must not happen at any cost. When speed and safety conflict, safety wins – always.
2. Then: as much money as early as possible.

Everything below follows from these two, in this order.

## 1. The facts this plan is built on (as of 2026-12-19)
- **YPP entry:** 1,000 subscribers + either 4,000 public long-form watch hours (12 months) or 10 M public Shorts
  views (90 days). **From 2027-02-01 the bar doubles for new applicants: 8,000 hours or 20 M Shorts views**
  (subscriber minimum stays 1,000). No channel here can qualify before that date → plan for the 2027 bar; never
  "race the deadline" with volume. (Secondary sources; re-check YouTube's help page "YouTube Partner Program
  overview & eligibility" on the first Monday of each month and update this section if it changed.)
- **Inauthentic content policy** (renamed from "repetitious" 2025-07-15): mass-produced, templated, repetitive or
  generic content is refused/demonetized however it was made; AI use itself is allowed. Waves of AI/faceless
  channel demonetizations were reported in 2026. Our format (AI voice + stock/gameplay visuals, automated) is
  exactly what reviewers look hardest at → section 2 is not optional.
- **Money per 1,000 views:** long-form ≈ $2–5 (US, gaming/science), Shorts ≈ $0.05–0.20. Real money = long-form
  views from the US. Shorts are the subscriber engine, not the income.
- **Our numbers** (60 days, all channels started 2026-12-08…13):
  | channel | subs | Shorts median (3–10 d old) | duds <50 views | long-form views total | long avg view % |
  |---|---|---|---|---|---|
  | GTA 6 Moments (gta6) | 7 | **446** | 14 % | 73 / 11 videos | 16 % |
  | Buzzwise (buzzwise) | 21 | 202 | 30 % | 145 / 17 | 27 % |
  | Quriosa (quriosa) | 14 | 74 | 42 % | 44 / 20 | 10 % |
  | Plot Twist Stories (kids) | 0 | – (relaunched 12-19) | – | – | – |
  - ~97 % of all views come from the Shorts feed; YouTube search brings 100–300 views/month per channel.
  - Long-form is effectively dead: ~260 views across 48 long videos. Subscriber conversion ≈ 1 per 1,000 Shorts
    views → 1,000 subs needs ~1 M Shorts views per channel.
  - The Dec 15–17 dips were topic-driven, not suppression (uploads continued; Buzzwise rebounded to ~800/Short
    on Dec 18; GTA 6 stayed stable).
  - Audience US share: GTA 6 73 %, Quriosa 53 %, Buzzwise 40 % → GTA 6 has the best future RPM.
  - GTA 6 launched 2026-11-19 (biggest entertainment launch ever) → the strongest tailwind we have, and it fades
    over months, so GTA 6 gets priority now.

## 2. Monetization-safety rules (every writer, production and repair run)
1. **Volume caps:** per channel at most `long_per_day` long videos (channel.json, starts at 1) and 3 Shorts per
   long video. Hard ceiling for any channel: 2 long + 6 Shorts a day, and only via the scorecard (section 4).
   Never raise volume to "catch up" or to hit a number.
2. **Every video must be worth watching on its own:** a specific question answered with concrete, verified
   facts (or, for stories, a complete story with a real twist). No filler segments, no padding to reach a length,
   no "in this video we will…" intros, no generic listicles assembled from the same template every day.
3. **No near-duplicates:** never two videos on the same subject within 30 days on one channel, never the same
   title pattern three times in a row, never a Short that just repeats the long video's title. The 3 Shorts of an
   episode are 3 *different* standalone facts/angles. `variety.py` must pass; if in doubt, pick another topic.
4. **Honest packaging:** the title/thumbnail promise is answered in the video; no fake urgency, no shock
   thumbnails, no "you won't believe" without a payoff. Misleading metadata is its own policy strike.
5. **Advertiser-friendly only:** the existing "Never" lists in each WRITER.md stay in force.
6. **Third-party footage:** GTA 6 gameplay is used with the owner's friend's permission – narration must add real
   value (facts/guides), never raw clips. Stock footage only from licensed free sources already in the engine.
7. **Synthetic content disclosure:** fiction (Plot Twist) is labelled as fiction in the description; never present
   AI narration as a real person's testimony.
8. **Never apply to YPP early** – section 6.
9. Made for Kids stays off on all channels (none of them is child-directed any more).

## 3. What wins – production playbook (from our own top performers)
**Shorts (the growth engine):**
- 20–35 s. One concrete, surprising, checkable claim in the first 1–2 seconds, stated as the title
  ("NASA Fixed Voyager 1 From 15 Billion Miles Away", "A 72 MB Game That Was 796 KB",
  "GTA 6 Earned $43,000+ Every Second"). Numbers, extremes, "impossible but true".
- End so the first line makes sense again (loop) – our best Short has 102 % average view percentage.
- No intro, no "did you know", no channel name, no call to subscribe in the first 20 s.
- Subjects: double down on what the scorecard's `top_shorts` shows (Quriosa: space probes, ancient tech, ocean
  mysteries; Buzzwise: space/astronomy news; GTA 6: money/records/size/patch facts). Each Monday, at least half
  of next week's Shorts follow the top-5 subjects; the rest test new ones.

**Long-form (the money engine – currently not working, so it changes):**
- Long videos only get traffic from **search** until a channel has subscribers. So every long title is the exact
  phrase people type (check YouTube autocomplete / Google suggestions via web search before choosing):
  "GTA 6 best ways to make money", "how far is Voyager 1 right now", "what happened to …". No clever titles.
- **Long videos are 8–10 minutes (≈1,300–1,600 words)** – owner's decision 2027-01-02, so every video is
  mid-roll-ready the day a channel is monetized. The length must come from MORE substance, never padding: more
  concrete facts, steps, numbers, examples and a deeper "why" – no recaps, no repeated points, no slow intros
  (filler = low retention and counts as low-value content). `check.py` enforces ≥ 8:00 / ≥ 1,300 words
  (channel.json `min_main_sec` / `min_words` can override; Plot Twist keeps its own shorter minimum because
  the free 7B writer cannot sustain 8-minute stories).
- Answer the title's question in the first 30 s, then go deeper (people who stay are the ones who searched).
  Chapters, 6–9 segments, every segment one concrete fact or step.
- Long-form with avg view % < 25 % (scorecard `long_form_fix`) → the next 7 long videos must be shorter, more
  direct and search-titled before anything else changes.

## 4. Monday scorecard → volume decisions (writer run of every channel, Mondays)
Run `CHANNEL=<ch> python engine/scorecard.py` (offline, from stats_latest.json) and apply, without asking:
| verdict | condition | action |
|---|---|---|
| TOO_EARLY | < 5 Shorts aged 3–10 days | change nothing |
| SCALE | Shorts median ≥ 600 and ≤ 25 % duds | if `long_form_ok` (median ≥ 50 views, avg ≥ 30 %) set `long_per_day` 2, else keep 1 |
| HOLD | Shorts median 150–599 | keep volume; apply section 3 |
| FIX | Shorts median < 150 | keep volume, change the topic mix hard: next week ≥ 70 % of topics from the top-5 Shorts' subjects, new title style |
| PAUSE | FIX three Mondays in a row | set `long_per_day` 0 (production stops; nothing is deleted); the writer stops writing for that channel |
A paused channel is reconsidered after 4 weeks: one test week at `long_per_day` 1 with entirely new topics.
Changing `long_per_day` = edit that channel's `state/channel.json`, commit + push. Mention verdicts in the Monday
Czech report in plain words ("GTA 6 roste, Quriosa mění témata"), no tables.

## 5. Channel roles (current)
1. **GTA 6 Moments – main bet.** Best Shorts, best audience (US), strongest trend, searchable topics. Long videos:
   search-titled guides/explainers ("GTA 6 …" + what people search this week: money, best cars, map size,
   hidden locations, update/patch changes, secrets). Shorts: records, numbers, hidden details, patch facts.
2. **Buzzwise – second.** Space/science/tech news Shorts work; long-form only for stories that people actually
   search ("… explained"), otherwise keep the long video short and factual.
3. **Quriosa – FIX mode.** Shorts quality dropped (median 74). Back to its proven subjects (space probes, ancient
   technology, ocean/earth mysteries) with sharper first lines; long-form search-titled and short.
4. **Plot Twist Stories (CHANNEL=kids) – 3-week test** (written by a free model on Kaggle, 1 story = 1 long + 3
   Shorts a day, queue capped at 3). Judged by the scorecard from 2027-01-05. Fiction, labelled as such.
   The highest inauthentic-content risk of all four: if its Shorts sound repetitive or generic, PAUSE it early –
   it must never drag the account's reputation down.

## 6. YPP application protocol (the only time the owner is asked to act for monetization)
A channel is ready when **all** hold: ≥ 1,000 subs; ≥ 8,000 long-form hours (365 d) or ≥ 20 M Shorts views (90 d)
– or the old 4,000 h / 10 M if applying before 2027-02-01; and this audit passes:
- the 10 most-viewed and 10 newest videos are each clearly distinct, on-theme, with honest titles;
- no two public videos on the same subject/near-identical title (unlist the weaker one);
- no public long video under 15 % average view percentage among the newest 20 (unlist them – they look "low
  effort" to a reviewer);
- About/description states what the channel offers and that narration is AI-generated;
- no reused footage without narration/value, no copyright claims open.
Then send ONE Czech Telegram message: "🎉 <kanál> splnil podmínky monetizace – v YouTube Studiu klikni na
Výdělek → Požádat (a propoj AdSense)." Never send it twice. If refused: read the reason, fix exactly that for
30 days, then the same message again.

## 7. Owner actions that unlock money (ask only these, only once, only when relevant)
- Phone verification of the Plot Twist Stories channel (custom thumbnails fail with 403 without it) – mention once
  in the next Monday report if `thumbs` still fails.
- The YPP application + AdSense link (section 6). Nothing else.

## 8. Review
Every Monday: section 1 numbers refreshed in the report (not in this file). Rewrite this file only when a rule
proves wrong with data (a month of numbers), and note the change and the date at the bottom.
