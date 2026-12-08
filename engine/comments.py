"""Community upkeep: find comments worth answering, post the replies the agent wrote.

python engine/comments.py fetch            -> state/comments_todo.json (candidates, oldest first)
python engine/comments.py post FILE.json   -> posts [{"thread_id": "...", "text": "..."}] and
                                              [{"thread_id": "...", "skip": true}] (never look at it again)

Rules enforced here: only top-level comments by other people, never twice, only comments older than a
per-comment random delay (2-20 h, so replies never look instant), at most MAX_REPLIES per run.
Choosing WHICH comments deserve a reply and writing the text is the agent's job (see RUNBOOK.md).
Needs the youtube.force-ssl scope in the token (python engine/youtube.py auth).
"""
import datetime, hashlib, json, sys

from youtube import CHANNEL_ID, yt
from common import STATE, jload, jsave

MAX_REPLIES = 10
DONE = STATE / "comments_done.json"


def delay_hours(cid):
    return 2 + int(hashlib.md5(cid.encode()).hexdigest(), 16) % 19      # 2..20 h, stable per comment


def fetch():
    y = yt()
    done = set(jload(DONE, []))
    now = datetime.datetime.now(datetime.timezone.utc)
    titles, out, tok = {}, [], None
    for _ in range(5):
        r = y.commentThreads().list(part="snippet,replies", allThreadsRelatedToChannelId=CHANNEL_ID,
                                    maxResults=100, order="time", textFormat="plainText", pageToken=tok).execute()
        for th in r.get("items", []):
            tid = th["id"]
            top = th["snippet"]["topLevelComment"]["snippet"]
            if tid in done or top.get("authorChannelId", {}).get("value") == CHANNEL_ID:
                continue
            replies = th.get("replies", {}).get("comments", [])
            if any(c["snippet"].get("authorChannelId", {}).get("value") == CHANNEL_ID for c in replies):
                continue
            age = (now - datetime.datetime.fromisoformat(top["publishedAt"].replace("Z", "+00:00"))).total_seconds() / 3600
            if age < delay_hours(tid):
                continue
            vid = th["snippet"].get("videoId")
            out.append(dict(thread_id=tid, video_id=vid, author=top.get("authorDisplayName"),
                            text=top.get("textDisplay", "")[:1500], likes=top.get("likeCount", 0),
                            age_h=round(age, 1), other_replies=len(replies)))
        tok = r.get("nextPageToken")
        if not tok:
            break
    ids = list({c["video_id"] for c in out if c["video_id"]})
    for i in range(0, len(ids), 50):
        for v in y.videos().list(part="snippet", id=",".join(ids[i:i + 50])).execute().get("items", []):
            titles[v["id"]] = v["snippet"]["title"]
    for c in out:
        c["video_title"] = titles.get(c["video_id"], "")
    out.sort(key=lambda c: -c["age_h"])
    jsave(STATE / "comments_todo.json", out)
    print(json.dumps(out, ensure_ascii=False, indent=1)[:12000])
    print(f"{len(out)} candidate(s); reply to at most {MAX_REPLIES}")


def post(path):
    y = yt()
    done = jload(DONE, [])
    items = json.load(open(path, encoding="utf-8"))
    n = 0
    for it in items:
        tid = it["thread_id"]
        if tid in done:
            continue
        if not it.get("skip"):
            if n >= MAX_REPLIES:
                continue
            text = it["text"].strip()
            y.comments().insert(part="snippet", body={"snippet": {"parentId": tid, "textOriginal": text}}).execute()
            n += 1
            print("replied", tid)
        done.append(tid)
    jsave(DONE, done[-5000:])
    print(f"{n} repl(ies) posted")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["fetch"]:
        fetch()
    elif a[:1] == ["post"] and len(a) > 1:
        post(a[1])
    else:
        print(__doc__)
