"""Checks channel_check.py with made-up posts and comments. Nothing here contacts Buffer or TikTok."""

import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import channel_check
import posting

NOW = datetime(2027, 1, 5, 19, 40, tzinfo=timezone.utc)
NAME = "Number Nine, part 1 of 4"


def episode(part, due, live=True, slot=1):
    return {"slot": slot, "arc_title": "Number Nine", "part": part, "total_parts": 4, "publish_at": due.isoformat(), "live": live}


def post(status, message=None):
    return {"id": "p1", "text": f"A caption. {NAME}. Original fiction.", "status": status, "error": {"message": message} if message else None}


def main():
    today, tomorrow = episode(1, NOW - timedelta(minutes=40)), episode(2, NOW + timedelta(hours=23))
    both = [today, tomorrow, episode(3, NOW + timedelta(hours=47))]
    check = lambda now, history, posts, retried, slots=(1,): channel_check.assess(now, history, posts, retried, slots)

    assert check(NOW, both, [post("sent")], []) == ([], [], False), "a normal evening"
    assert not check(NOW, both[:1], [post("sent")], [])[2], "tomorrow can wait for the night build"
    assert check(NOW, [episode(1, NOW - timedelta(days=1))], [post("sent")], [])[2], "a missing episode today starts a build"
    assert "not in Buffer" in check(NOW, both, [], [])[0][0]
    assert "is late" in check(NOW, both, [post("scheduled")], [])[0][0]
    problems, resend, _ = check(NOW, both, [post("error", "Rejected")], [])
    assert not problems and resend[0][1] == NAME, "a first failure is sent again"
    problems, resend, _ = check(NOW, both, [post("error", "Rejected")], ["p1"])
    assert not resend and "Rejected" in problems[0], "a second failure is reported"
    assert check(NOW, [episode(1, today_due(), live=False), tomorrow], [], [])[0] == ["0 of today's 1 episodes were made"], "test runs don't count"
    assert check(NOW, both, [post("sent")], [], (1, 2)) == ([], [], False), "a story that hasn't started isn't missed today"
    problems, _, rebuild = check(NOW, [*both, episode(1, NOW - timedelta(days=2), slot=2)], [post("sent")], [], (1, 2))
    assert problems == ["1 of today's 2 episodes were made"] and rebuild, "every running story is checked"
    early = NOW.replace(hour=1)
    assert check(early, [episode(1, NOW)], [post("scheduled")], []) == ([], [], False), "nothing is expected before the morning build"
    assert check(NOW - timedelta(minutes=35), both, [post("sending")], [])[0] == [], "a post gets 20 minutes to go out"

    single = {**episode(1, NOW - timedelta(minutes=40)), "arc_title": "The Test", "total_parts": 1}
    assert channel_check.label(single) == "The Test, the whole story"

    states = channel_check.episode_states(NOW, [*both, episode(3, NOW, live=False)], [post("sent")])
    assert [item["state"] for item in states] == ["sent", "not in Buffer", "not in Buffer"], "only live episodes, with Buffer's own word for each"
    assert channel_check.episode_states(early, [today], [post("scheduled")])[0]["state"] == "scheduled"

    offered = {"c1", "c2"}
    good = [{"id": "c1", "text": "Count the lamps again."}, {"id": "c2", "text": "Part 2 is tomorrow."}]
    assert channel_check.check_replies(good, offered) == []
    for bad in ([], {}, good * 11, [{"id": "c9", "text": "Hello there"}], [{"id": "c1", "text": "x" * 151}], [{"id": "c1", "text": "a\nb"}],
                [{"id": "c1"}], [{"id": "c1", "text": 5}], [good[0], good[0]], [good[0], dict(good[0], id="c2")],
                *([{"id": "c1", "text": text}] for text in ("see www.example.com", "ask @someone", "only £5", "call 07700900123", "DM me", "visit example.co"))):
        assert channel_check.check_replies(bad, offered), f"this should have been refused: {bad}"

    # Sending: skips answered comments, and one bad reply stops them all.
    sent = []
    posting.connect = lambda: {}
    posting.open_comments = lambda channel: [{"id": "c2"}]
    posting.reply = lambda comment, text: sent.append((comment, text))
    with tempfile.TemporaryDirectory() as folder:
        replies, status = Path(folder) / "replies.json", Path(folder) / "status.json"
        status.write_text(json.dumps({"comments": [{"id": "c1"}, {"id": "c2"}]}))
        replies.write_text(json.dumps(good))
        assert channel_check.send_replies(replies, status) == 0 and sent == [("c2", "Part 2 is tomorrow.")]
        replies.write_text(json.dumps([good[1], {"id": "c1", "text": "see www.example.com"}]))
        assert channel_check.send_replies(replies, status) == 1 and len(sent) == 1
    print("channel checks passed")


def today_due():
    return NOW - timedelta(minutes=40)


if __name__ == "__main__":
    main()
