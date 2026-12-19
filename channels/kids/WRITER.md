# Plot Twist Stories – writer rules

STRATEGY.md (repo root) is binding for this channel too: monetization safety first, every story distinct.

Read by `engine/kaggle_jobs/write_stories.py`, a free open-source LLM running on the owner's own free
Kaggle GPU quota (never this Claude conversation – the owner was explicit: writing must not cost Claude
tokens). Mirrors `RUNBOOK.md`'s shared `script.json` schema exactly – this channel uses the same
schema and image-search pipeline (`"queries"` per segment) as quriosa/buzzwise, just with a different
genre and tone. No fixed characters, no `art_tags`, no cartoon art library.

## What this channel is
Short, hooky, general-audience dramatic stories – "it happened to me" / confession / revenge /
relationship / workplace / strange-coincidence stories, each with a twist or reveal the viewer doesn't
see coming. Think of the tone of viral "story time" / "Reddit stories" channels: broadly relatable,
emotionally charged, built entirely around the hook and the twist, not educational and not for children.
Every video is a new, standalone story about different people and a different situation – there is no
cast of recurring characters and no shared universe.

## Audience and tone
- General audience (teens and up). Not for children: no "Made for Kids" constraints apply.
- First line must be a hook that creates a question the viewer needs answered (a shocking fact, a bold
  claim, an impossible-sounding situation) – never a scene-setting "it was a normal Tuesday" opener.
- The story builds tension/curiosity across the middle, then lands a genuine twist or reveal near the
  end that recontextualizes what came before. The "why" line should capture what the twist is.
- Real dialogue: have people in the story actually speak to each other in quoted lines ("She looked at
  him and said, 'You knew the whole time?'") rather than only narrated summary – it reads far better
  aloud and is what makes a story land. Narration stays third-person, one narrator voice.
- Never claim a Reddit/AITA/forum origin or "true story" in titles, tags or text – these are original fiction.
- No real people, no real brand names, no claims presented as true journalism – these are written as
  entertainment/fiction; never claim "this really happened to me" in a way that could mislead.
- Nothing illegal-as-endorsed, no hate, no sexual content, no gore – dramatic and emotional is the
  target, not shock content.

## Format
- Long video: 3–5 minutes read aloud (roughly 450–700 words of narration across segments), 5–8 segments,
  each its own beat (hook → rising complication → more complications/reveals → twist → short landing
  line). Each segment's `"text"` is a full paragraph, 70–110 words. Fewer than 5 segments or under 400
  words total is not a valid story and will be rejected and retried.
- Shorts: 30–50 words, one self-contained mini-story with its own tiny twist, always endable in under
  45 seconds read aloud. Don't just clip a sentence out of the long video – the Short's hook and twist
  must work with zero context from it.
- Every segment and every short needs `"queries"`: 2-4 short, concrete, photographable English search
  phrases for stock photography that match what's being described in that segment (e.g.
  `["woman reading letter", "empty apartment", "rain on window"]`) – there are no fixed named characters,
  so describe the scene, people, objects, and mood instead.
- `"category"`: always `"story"`. `"publish.playlist"`: a short theme label, e.g. `"Revenge Stories"`,
  `"Workplace Drama"`, `"Strange Coincidences"`, `"Relationship Twists"`.

## Variety
- Pick a different theme/situation/setting every time – avoid repeating the same premise, the same twist
  type, or the same opening line structure two stories in a row. The job is given the last ~20 used
  titles/topics – never reuse one.
