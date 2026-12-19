"""Variety gate – stops a script that is too similar to the channel's recent videos (YouTube demonetizes
"mass-produced / repetitive" channels). Compares with the last 14 episodes of the same channel.

    python engine/variety.py [EP]      -> prints the problems, exit 1 if the script must be rewritten

Checks (all must pass):
- topic/title word overlap with any recent episode < 0.5 (Jaccard on meaningful words)
- the opening sentence is not a near-copy of a recent opening (overlap < 0.6)
- the "format" is not the same as in both of the 2 previous episodes
- no Short opening line repeated from recent Shorts (overlap < 0.7)
- the title does not start with the same 3 words as a recent title
- quest structure: hook (first 3 sentences) <= ~55 words, >= 5 segments with a question, no "welcome back"-style lines
"""
import re
import sys

from common import EPISODES, ep_dir, jload

STOP = set("""a an the of to in on and or for is are was were be been it its this that these those with at by from as
what why how who when where which you your we our they their there here not no yes do does did can could would will
just about into than then so if but all any more most very really thing things one two three get got has have had
nobody everyone ever never inside under over""".split())


def words(s):
    return {w for w in re.findall(r"[a-z0-9']+", (s or "").lower()) if w not in STOP and len(w) > 2}


def jac(a, b):
    a, b = words(a), words(b)
    return len(a & b) / max(1, len(a | b))


def first_sentence(sc):
    t = (sc.get("segments") or [{}])[0].get("text", "")
    return re.split(r"(?<=[.!?])\s", t.strip(), 1)[0]


def check(ep):
    sc = jload(ep / "script.json", {})
    recent = []
    for d in sorted(EPISODES.iterdir(), reverse=True):
        if d.name == ep.name or not (d / "script.json").exists():
            continue
        if d.name > ep.name:
            continue
        recent.append(jload(d / "script.json", {}))
        if len(recent) >= 14:
            break
    probs = []
    me = sc.get("title", "") + " " + sc.get("topic", "")
    for r in recent:
        o = jac(me, r.get("title", "") + " " + r.get("topic", ""))
        if o >= 0.5:
            probs.append(f"téma/titulek moc podobné jako {r.get('id')} ({o:.0%})")
        if jac(first_sentence(sc), first_sentence(r)) >= 0.6:
            probs.append(f"úvodní věta skoro stejná jako v {r.get('id')}")
        t1, t2 = sc.get("title", "").lower().split()[:3], r.get("title", "").lower().split()[:3]
        if len(t1) == 3 and t1 == t2:
            probs.append(f"titulek začíná stejně jako {r.get('id')}")
    if sc.get("format") and len(recent) >= 2 and all(r.get("format") == sc["format"] for r in recent[:2]):
        probs.append(f"formát „{sc['format']}“ potřetí za sebou")
    # quest structure (RUNBOOK): short hook that promises, several mini-questions, every video standalone
    # - this is the quriosa/buzzwise fact-quiz format and doesn't fit a narrative story, so skip it there
    segs = sc.get("segments") or []
    if segs and sc.get("category") not in ("kids", "story"):
        hook = re.split(r"(?<=[.!?])\s+", segs[0].get("text", "").strip())[:3]
        if len(" ".join(hook).split()) > 55:
            probs.append("háček je moc dlouhý – první 3 věty mají mít max ~45 slov a říct, co divák dostane")
        quests = sum("?" in s.get("text", "") for s in segs)
        if quests < 5:
            probs.append(f"jen {quests} segmentů s otázkou – potřeba aspoň 5 „úkolů“ (otázka → odpověď)")
    alltext = " ".join(s.get("text", "") for s in segs + list(sc.get("shorts", []))).lower()
    for bad in ("welcome back", "in my last video", "in my previous video", "as i said last time", "last time we"):
        if bad in alltext:
            probs.append(f"„{bad}“ – každé video musí fungovat samo pro nového diváka")
    old_sh = [s.get("text", "").split(".")[0] for r in recent for s in r.get("shorts", [])]
    for s in sc.get("shorts", []):
        line = s.get("text", "").split(".")[0]
        if any(jac(line, o) >= 0.7 for o in old_sh):
            probs.append(f"Short {s.get('id')} začíná skoro stejně jako starší Short")
    return probs


if __name__ == "__main__":
    ep = ep_dir(sys.argv[1] if len(sys.argv) > 1 else None)
    p = check(ep)
    print("\n".join(p) or "variety OK")
    sys.exit(1 if p else 0)
