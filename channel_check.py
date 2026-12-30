"""Checks that the day's episode went out, repairs what it safely can, and sends replies to comments.

  python channel_check.py check status.json                 look for problems and list open comments
  python channel_check.py reply replies.json status.json    check the drafted replies, then send them

`status.json` is kept on the `status` branch, which holds only its latest version.
"""

import json
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import posting
from common import ROOT, read_json, redact, write_json

LONDON = ZoneInfo("Europe/London")
DASHBOARD = "https://gloamshire.github.io/gloamshire/data.js"
WORKFLOWS = {"daily_tiktok.yml": "daily episode", "add_stories.yml": "new stories", "send_replies.yml": "comment replies"}
LATE = timedelta(minutes=20)
MAX_REPLIES = 20
# Links, handles, contact details and money have no place in a reply.
NOT_ALLOWED = re.compile(
    r"https?:|www\.|[@#<>{}\[\]£$€]|\.(com|co|net|org|uk)\b|\d{5,}|\b(dm|whatsapp|telegram|discord|snapchat|instagram|paypal|giveaway)\b", re.I)


def label(item):
    return f"{item['arc_title']}, part {item['part']} of {item['total_parts']}"


# ---------------------------------------------------------------- the check

def assess(now, history, posts, retried, slots):
    """Compare what should have gone out with what Buffer says. Returns (problems, posts to send again, rebuild?)."""
    problems, resend = [], []
    live = [item for item in history if item["live"]]
    booked = {(item["slot"], datetime.fromisoformat(item["publish_at"]).astimezone(LONDON).date()) for item in live}
    today = now.astimezone(LONDON).date()

    for item in live:
        due = datetime.fromisoformat(item["publish_at"])
        if not now - timedelta(hours=26) < due < now - LATE:
            continue
        found = [post for post in posts if label(item) in post["text"]]
        states = {post["status"] for post in found}
        if "sent" in states:
            continue
        failed = next((post for post in found if post["status"] == "error"), None)
        if not found:
            problems.append(f"{label(item)} is not in Buffer, so it was not posted")
        elif failed and failed["id"] not in retried:
            resend.append((failed, label(item)))
        elif failed:
            reason = (failed["error"] or {}).get("message") or "no reason given"
            problems.append(f"TikTok did not publish {label(item)}, even after a second try: {reason}")
        else:
            problems.append(f"{label(item)} is late: Buffer still shows it as {', '.join(sorted(states))}")

    # The morning build has finished long before the afternoon.
    afternoon = now.astimezone(LONDON).hour >= 12
    started = [slot for slot in slots if any(number == slot and day <= today for number, day in booked)]
    made = sum((slot, today) in booked for slot in started)
    if afternoon and (made < len(started) or not started):
        problems.append(f"{made} of today's {len(started) or len(slots)} episodes were made")
    # Four a day fill Buffer's queue, so only tomorrow is certain to be complete before the night build.
    return problems, resend, afternoon and any((slot, today + timedelta(days=1)) not in booked for slot in slots)


def episode_states(now, history, posts):
    """What Buffer says about each episode due around now. Only "sent" means it is on TikTok."""
    states = []
    for item in history:
        due = datetime.fromisoformat(item["publish_at"])
        if item["live"] and now - timedelta(hours=26) < due < now + timedelta(days=3):
            found = {post["status"] for post in posts if label(item) in post["text"]}
            state = "sent" if "sent" in found else ", ".join(sorted(found)) or "not in Buffer"
            states.append({"episode": label(item), "due": due.astimezone(LONDON).isoformat(), "state": state})
    return states


def gh(*arguments):
    result = subprocess.run(["gh", *arguments], capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise RuntimeError(f"gh {arguments[0]} {arguments[1]} failed: {result.stderr.strip()[:200]}")
    return result.stdout


def last_runs(workflow):
    return json.loads(gh("run", "list", "--workflow", workflow, "--limit", "5", "--json", "databaseId,status,conclusion"))


def failure_log(run_id):
    lines = gh("run", "view", str(run_id), "--log-failed").splitlines()
    return [redact(line.split("\t")[-1])[:240] for line in lines[-60:]]


def check(path):
    now = datetime.now(timezone.utc)
    before = read_json(path, {})
    today = now.astimezone(LONDON).date().isoformat()
    problems, repaired, comments, episodes, logs = [], [], [], [], {}
    retried = before.get("retried", [])[-20:]
    rebuilt = before.get("rebuilt")

    for workflow, name in WORKFLOWS.items():
        finished = [run for run in last_runs(workflow) if run["status"] == "completed"]
        if finished and finished[0]["conclusion"] not in ("success", "cancelled", "skipped"):
            problems.append(f"The last '{name}' run on GitHub failed")
            logs[name] = failure_log(finished[0]["databaseId"])

    try:
        with urllib.request.urlopen(DASHBOARD, timeout=30) as reply:
            reply.read(100)
    except OSError as error:
        problems.append(f"The dashboard did not load: {error}")

    try:
        channel = posting.connect()
        window = {"start": posting.utc(now - timedelta(hours=30)), "end": posting.utc(now + timedelta(days=3))}
        posts = posting.posts(channel, ["scheduled", "sending", "sent", "error"], dueAt=window)
        state = read_json(ROOT / "series_state.json", {})
        history = state.get("history", [])
        running = [slot["slot"] for slot in state.get("slots", []) if slot["status"] == "active"]
        found, resend, rebuild = assess(now, history, posts, retried, running)
        problems += found
        episodes = episode_states(now, history, posts)
        for post, name in resend:
            retried.append(post["id"])
            posting.publish_now(post["id"])
            repaired.append(f"TikTok did not publish {name} the first time, so it was sent again")
        if rebuild:
            busy = any(run["status"] != "completed" for run in last_runs("daily_tiktok.yml"))
            if busy:
                repaired.append("The next episodes are being made now")
            elif rebuilt != today:
                gh("workflow", "run", "daily_tiktok.yml", "--ref", "main")
                rebuilt = today
                repaired.append("One of tomorrow's episodes was missing, so a new build was started")
            else:
                problems.append("One of tomorrow's episodes is missing, even after a second build")
    except posting.PostingError as error:
        problems.append(str(error))
        channel, posts = None, []

    if channel:
        try:
            videos = {post["id"]: post["text"] for post in posting.posts(channel, ["sent"])}
            for comment in posting.open_comments(channel)[:MAX_REPLIES]:
                part = re.search(r"([^.!?]+, part \d+ of \d+)\.", videos.get(comment.get("postId"), ""))
                comments.append({"id": comment["id"], "video": part.group(1).strip() if part else "unknown", "text": comment["text"][:300]})
        except posting.PostingError as error:
            problems.append(f"Comments could not be read: {error}")

    problems = [redact(problem) for problem in problems]
    write_json(path, {
        "checked_at": now.isoformat(timespec="seconds"),
        "ok": not problems,
        "problems": problems,
        "episodes": episodes,
        "repaired": [redact(item) for item in repaired],
        "logs": logs,
        "comments": comments,
        "retried": retried,
        "rebuilt": rebuilt,
    })
    for line in problems or ["No problems found"]:
        print(line)
    for item in episodes:
        print(f"{item['episode']}: {item['state']}, due {item['due']}")
    for line in repaired:
        print(f"Repaired: {line}")
    print(f"Comments waiting for a reply: {len(comments)}")
    # Fail only for something new, so one problem doesn't send three emails a night.
    return 1 if set(problems) - set(before.get("problems", [])) else 0


# ---------------------------------------------------------------- replies

def check_replies(replies, offered):
    """Return the problems with a set of drafted replies."""
    if not isinstance(replies, list) or not 1 <= len(replies) <= MAX_REPLIES:
        return [f"there must be 1 to {MAX_REPLIES} replies"]
    problems, seen = [], set()
    for number, item in enumerate(replies, 1):
        if not isinstance(item, dict) or set(item) != {"id", "text"} or not all(isinstance(v, str) for v in item.values()):
            problems.append(f"reply {number}: it must have exactly an id and a text")
            continue
        text = item["text"].strip()
        if item["id"] not in offered:
            problems.append(f"reply {number}: that comment was not in the list")
        if not 2 <= len(text) <= 150 or "\n" in text:
            problems.append(f"reply {number}: it must be one line of 2 to 150 characters")
        if NOT_ALLOWED.search(text):
            problems.append(f"reply {number}: it has a link, handle, contact detail or price in it")
        if item["id"] in seen or text.lower() in seen:
            problems.append(f"reply {number}: it repeats another one")
        seen |= {item["id"], text.lower()}
    return problems


def send_replies(replies_path, status_path):
    replies = read_json(replies_path, None)
    problems = check_replies(replies, {comment["id"] for comment in read_json(status_path, {}).get("comments", [])})
    if problems:
        print("Nothing was sent:\n" + "\n".join(problems))
        return 1
    waiting = {comment["id"] for comment in posting.open_comments(posting.connect())}
    sent = 0
    for item in replies:
        if item["id"] not in waiting:
            print("Skipped a comment that is already answered or gone")
            continue
        try:
            posting.reply(item["id"], item["text"].strip())
        except posting.PostingError as error:
            print(f"Stopped after {sent} replies. {redact(error)}")
            return 1
        sent += 1
    print(f"Replies sent: {sent}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "check":
        sys.exit(check(sys.argv[2]))
    if len(sys.argv) == 4 and sys.argv[1] == "reply":
        sys.exit(send_replies(sys.argv[2], sys.argv[3]))
    sys.exit(__doc__)
