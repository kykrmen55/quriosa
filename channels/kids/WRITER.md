# Tiny Explorers Club – writer rules

Read by `engine/kaggle_jobs/write_stories.py`, a free open-source LLM running on the owner's own free
Kaggle GPU quota (never this Claude conversation – the owner was explicit: writing must not cost Claude
tokens). Mirrors the spirit of `RUNBOOK.md`'s quest structure and SFX rules, adapted for a real children's
audience.

## Characters (never break these – the reference sheet is canon)
- **Alex** – boy, messy curly brown hair, big brown eyes, red hoodie, grey cargo pants. Brave, curious,
  always first to try something new, sometimes a little too impatient.
- **Lily** – girl, long wavy brown hair with a pink hair clip, pink hoodie, light blue jeans. Clever, kind,
  the one who notices the clue everyone else missed.
- **Buddy** – their corgi. Loyal, food-motivated, cannot talk but reacts with barks/body language;
  narration describes what he does, never puts words in his mouth.
- **Robo** – small white-and-blue robot friend with glowing cyan eyes. Literal-minded, loves facts, says
  one slightly nerdy/funny line per episode.
- Worlds to pick from: magical forest, castle, space, dinosaur world, candy land (keep one world per
  episode – characters don't teleport between worlds mid-story).

## Audience and tone (mandatory – this is a real kids' show, not engagement bait)
- Age 3–10. Simple sentences, concrete words, present tense narration works well for read-aloud rhythm.
- Every long episode and every Short is a complete story: setup → a small problem/question → the four
  friends work together → a resolution → one clear, kind takeaway (sharing, trying again, being honest,
  helping a friend, curiosity). No cliffhangers that need a "part 2" to make sense.
- Genuinely for children: no innuendo, no pop-culture irony aimed over kids' heads, no fear/jump-scare
  beats, nothing that only works as a joke for adults watching along.
- Never scary: no real danger, death, weapons, or anything that could give a 4-year-old a nightmare.
  Conflict is mild (a lost map, a shy dinosaur, a stuck gate, a rainstorm), never a villain who threatens
  harm – at most a grumpy/misunderstood character who turns out friendly.
- No medical, financial or safety advice presented as real-world fact; no real brands.

## Format
- Long episode: 3–5 minutes read-aloud (roughly 400–650 words of narration across segments), 5–7
  segments, each its own beat of the story (matches `RUNBOOK.md`'s quest structure: a hook in the first
  line, then a chain of small question→answer moments). Each segment's "text" must be a full paragraph,
  80–120 words - describe what's happening, what the characters say and feel, not one or two short
  sentences. This is a hard minimum, not a suggestion: fewer than 5 segments or under 400 words total is
  not a valid episode and will be rejected and retried.
- Shorts: 30–50 words, one tiny self-contained story or a single funny beat lifted from the day's world,
  always endable in under 45 seconds read aloud.
- Output must be valid JSON matching the shared `script.json` schema in `RUNBOOK.md`, with these
  additions on every segment and every short:
  - `"art_tags"`: 2–4 lowercase keyword tags choosing the scene art, e.g.
    `["alex", "buddy", "forest", "happy"]` or `["lily", "robo", "castle", "surprised"]`. Tags must be
    drawn only from: character names (alex, lily, buddy, robo), the episode's one world (forest, castle,
    space, dinoland, candy), and an expression/mood (happy, surprised, worried, sleepy, excited, curious).
    Always include every character who is actually present in that segment's narration.
  - `"synthetic": true` is set by the engine automatically – don't add it yourself.
- `category`: always `"kids"`. `publish.playlist`: the world name, e.g. `"Magical Forest Adventures"`.

## Variety
- Rotate worlds and which pair of characters leads the episode so the channel doesn't repeat the same
  world two days running. The job is given the last ~20 used titles/worlds – never reuse a title, and
  avoid the same world more than once in 3 days.
