"""Checks which episodes a build decides to make, and when. Makes no videos."""

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pipeline

WINDOWS = json.loads((pipeline.ROOT / "style_brief.json").read_text(encoding="utf-8"))["posting_windows"]
GAP = pipeline.MIN_GAP


def at(text):
    return datetime.fromisoformat(text).replace(tzinfo=pipeline.LONDON)


def booked(slot, when, live=True):
    return {"slot": slot, "publish_at": at(when).isoformat(), "live": live}


def spaced(moments):
    moments = sorted(moments)
    return all(b - a >= GAP for a, b in zip(moments, moments[1:]))


def main():
    slots = [1, 2, 3]
    # Launch day: story 1 is booked, and the other two start today.
    history = [booked(1, "2026-12-30T19:02"), booked(1, "2026-12-31T18:54"), booked(2, "2026-12-30T12:00", live=False)]
    for _ in range(50):
        jobs = pipeline.plan_posts(at("2026-12-30T14:10"), slots, WINDOWS, history, ["15:30", "22:30"])
        assert [slot for slot, _ in jobs][:2] == [2, 3] and len(jobs) == 7, jobs
        assert jobs[0][1] == at("2026-12-30T15:30") and jobs[1][1] == at("2026-12-30T22:30"), jobs
        everything = [moment for _, moment in jobs] + [at("2026-12-30T19:02"), at("2026-12-31T18:54")]
        assert spaced(everything), everything
        # The same build again has nothing to do.
        done = history + [{"slot": slot, "publish_at": moment.isoformat(), "live": True} for slot, moment in jobs]
        assert pipeline.plan_posts(at("2026-12-30T15:00"), slots, WINDOWS, done) == []

    # A normal morning fills the next two days, and a missed episode is caught up.
    today = [booked(1, "2027-07-05T17:30"), booked(2, "2027-07-05T13:45"), booked(3, "2027-07-05T21:15")]
    morning = at("2027-07-05T07:00")
    jobs = pipeline.plan_posts(morning, slots, WINDOWS, today)
    assert sorted(slot for slot, _ in jobs) == [1, 1, 2, 2, 3, 3], jobs
    assert {m.date() for _, m in jobs} == {morning.date() + timedelta(days=ahead) for ahead in (1, 2)}
    usual = today + [booked(slot, f"2027-07-06T{time}") for slot, time in ((1, "17:30"), (2, "13:45"), (3, "21:15"))]
    jobs = pipeline.plan_posts(morning, slots, WINDOWS, usual)
    assert sorted(slot for slot, _ in jobs) == slots and len(usual) + len(jobs) <= pipeline.MAX_WAITING, "Buffer's queue never overflows"
    extra = usual + [booked(1, f"2027-07-0{day}T10:00") for day in (8, 9)]
    assert len(pipeline.plan_posts(morning, slots, WINDOWS, extra)) == 2, "stops when the queue is full"
    jobs = pipeline.plan_posts(morning, slots, WINDOWS, today[:2])
    assert len(jobs) == 7 and jobs[0][0] == 3 and jobs[0][1].date() == morning.date()
    assert len(pipeline.plan_posts(at("2027-07-05T21:00"), slots, WINDOWS, today[:2])) == 6, "too late for today"

    # Seven a day, every weekday, with the three daily builds: each day is complete before it starts and the queue never overflows.
    seven = list(range(1, 8))
    for first in range(7):
        history, start = [], at("2027-07-05T00:10") + timedelta(days=first)
        for step in range(12):  # builds at about 00:10, 07:10 and 16:10
            now = start + timedelta(days=step // 3, hours=(0, 7, 16)[step % 3])
            history += [{"slot": slot, "publish_at": moment.isoformat(), "live": True}
                        for slot, moment in pipeline.plan_posts(now, seven, WINDOWS, history)]
            times = [datetime.fromisoformat(item["publish_at"]) for item in history]
            assert spaced(times), times
            assert sum(moment > now for moment in times) <= pipeline.MAX_WAITING
            assert sum(moment.date() == now.date() for moment in times) == 7, (now, times)
    # Four a day: two days ahead, over 3.5 hours apart, and both kinds of story get every posting time.
    four, history, start = [1, 2, 3, 4], [], at("2027-07-05T00:10")
    for step in range(42):
        now = start + timedelta(days=step // 3, hours=(0, 8, 15)[step % 3])
        history += [{"slot": slot, "publish_at": moment.isoformat(), "live": True} for slot, moment in pipeline.plan_posts(now, four, WINDOWS, history)]
    times = sorted(datetime.fromisoformat(item["publish_at"]) for item in history)
    assert min(b - a for a, b in zip(times, times[1:])) >= timedelta(hours=3, minutes=30), times
    evenings = {item["slot"] for item in history if 16 <= datetime.fromisoformat(item["publish_at"]).hour < 19}
    assert evenings == {1, 3}, evenings

    # Coming down from seven to four: the fifth story still gets its last parts, one a day, and nothing already queued moves.
    queue = [booked(slot, when) for slot, when in ((5, "2026-12-30T20:47"), (2, "2026-12-30T22:32"), (4, "2026-12-31T06:38"), (2, "2026-12-31T13:51"),
                                                   (1, "2026-12-31T18:54"), (3, "2026-12-31T22:24"), (4, "2027-01-01T07:33"), (2, "2027-01-01T13:50"),
                                                   (1, "2027-01-01T17:30"), (3, "2027-01-01T21:19"))]
    fifth = []
    for now in ("2026-12-30T20:55", "2026-12-30T22:55", "2026-12-31T08:00", "2026-12-31T15:00", "2026-12-31T23:00", "2027-01-01T08:00", "2027-01-01T15:00", "2027-01-01T23:00", "2027-01-02T08:00"):
        jobs = pipeline.plan_posts(at(now), four + ([5] if len(fifth) < 3 else []), WINDOWS, queue, left={5: 3 - len(fifth)})
        fifth += [moment.day for slot, moment in jobs if slot == 5]
        queue += [{"slot": slot, "publish_at": moment.isoformat(), "live": True} for slot, moment in jobs]
        assert spaced([datetime.fromisoformat(item["publish_at"]) for item in queue]), queue
    assert fifth == [31, 1, 2], fifth
    arc = lambda part: {"arc": {"live": True, "total_episodes": 4, "next_episode": part}}
    state = {"slots": [{"slot": 4, **arc(2)}, {"slot": 5, **arc(2)}, {"slot": 6, **arc(5)}, {"slot": 7, "arc": None}]}
    assert pipeline.finishing(state, 4, True) == {5: 3}

    # Going up to seven a day adds to the queue and moves nothing in it.
    queue = [booked(slot, when) for slot, when in ((4, "2026-12-31T06:45"), (2, "2026-12-31T13:51"), (1, "2026-12-31T18:54"), (3, "2026-12-31T22:24"),
                                                   (4, "2027-01-01T07:30"), (2, "2027-01-01T13:50"), (1, "2027-01-01T17:30"), (3, "2027-01-01T21:19"))]
    jobs = pipeline.plan_posts(at("2026-12-30T22:45"), seven, WINDOWS, queue)
    assert {(slot, moment.day) for slot, moment in jobs} == {(5, 31), (6, 31)}, jobs
    assert spaced([moment for _, moment in jobs] + [datetime.fromisoformat(item["publish_at"]) for item in queue])

    # The narrator's red coat is red, everybody else's isn't, and the lead looks the same in every part.
    for title, red in (("The Red Coat", 1), ("The Eleventh Lamp", 0)):
        story = next(item for item in pipeline.library() if item["title"] == title)
        beats = story["episodes"][2]["beats"]
        sentences = [{"index": i, "start": i * 3.5, "end": i * 3.5 + 3.2, "words": [{"start": i * 3.5}]} for i in range(len(beats))]
        shots = pipeline.build_shots(beats, sentences, len(beats) * 3.5 + 3, 1, pipeline.story_look(title))
        assert any(shot["red_coat"] for shot in shots) == bool(red) and len({shot["look"] for shot in shots}) == 1, title
    assert pipeline.story_look("The Red Coat") == 0, "parts 1 and 2 were made with a yellow lead"

    caption = pipeline.post_caption({"title": "The Test", "total_episodes": 4}, 1, {"caption": "A caption."})
    assert "The Test, part 1 of 4." in caption and " AI" not in caption and "Original fiction.\n" in caption, caption

    # Every part still to be made opens on stacked hooks, teaches one fact and ends on a question.
    made = {(item["arc_title"], item["part"]) for item in pipeline.load_state()["history"] if item["live"]}
    waiting = [(story, part, episode) for story in pipeline.library() for part, episode in enumerate(story["episodes"], 1)
               if (story["title"], part) not in made]
    assert waiting, "nothing left to check"
    for story, part, episode in waiting:
        name = f"{story['title']} part {part}"
        beats = episode["beats"]
        sentences = [{"index": i, "start": i * 3.5, "end": i * 3.5 + 3.2, "words": [{"start": i * 3.5}]} for i in range(len(beats))]
        shots = pipeline.build_shots(beats, sentences, len(beats) * 3.5 + 3, 1)
        first, second = pipeline.stack_hooks(episode, shots)
        assert shots[0]["sfx"] == "impact" and first["start"] == 0 and first["end"] == second["start"] < second["end"] < 5, name
        fact = pipeline.fact_card(episode, sentences)
        assert second["end"] < fact["start"] < fact["end"] <= sentences[-1]["end"], f"{name}: the fact overlaps the hooks or end card"
        caption = pipeline.post_caption({"title": story["title"], "total_episodes": len(story["episodes"])}, part, episode)
        assert episode["question"] in caption and f"one true fact: {episode['fact']}" in caption and len(caption) < 600, caption
    for change in ({"question": "Tell me."}, {"fact_beat": 2}, {"hook_second": episode["hook_text"]}, {"fact": "Short."}):
        try:
            pipeline.validate_episode({**episode, **change})
        except ValueError:
            continue
        raise AssertionError(f"accepted {change}")

    whole = pipeline.post_caption({"title": "The Test", "total_episodes": 1}, 1, {"caption": "A caption."})
    assert "The Test, the whole story. Follow for a new mystery every day." in whole, whole

    # Whole stories go to the slots kept for them, and any slot takes the other kind rather than nothing.
    saved = pipeline.library
    stock = [{"title": f"S{n}", "premise": "", "mood": "dark", "order": n, "episodes": [{"summary": ""}] * parts} for n, parts in enumerate((4, 1, 4, 1), 1)]
    pipeline.library = lambda: stock
    state = {"arcs_started": 0, "history": [], "slots": [{"slot": n, "status": "active", "arc": None} for n in (1, 3, 2, 4)]}
    parts = {slot["slot"]: pipeline.ensure_arc(slot, {"name": ""}, state, {}, live=True)["total_episodes"] for slot in state["slots"]}
    assert parts == {1: 1, 2: 1, 3: 4, 4: 4}, parts
    stock.append({**stock[0], "title": "S5", "order": 5})
    state["slots"].append({"slot": 1, "status": "active", "arc": None})
    assert pipeline.ensure_arc(state["slots"][-1], {"name": ""}, state, {}, live=True)["title"] == "S5"
    pipeline.library = saved

    # Stories starting together must be different ones.
    slots = seven
    state = {"arcs_started": 0, "history": [], "slots": [{"slot": n, "status": "active", "arc": None} for n in slots]}
    ready = pipeline.episodes_ready(state, live=True)
    for slot, series in zip(state["slots"], pipeline.SERIES):
        pipeline.ensure_arc(slot, series, state, {}, live=True)
    titles = [slot["arc"]["title"] for slot in state["slots"]]
    assert len(set(titles)) == 7, titles
    assert pipeline.episodes_ready(state, live=True) == ready, "starting a story doesn't change how many parts are left"
    brief = json.loads((pipeline.ROOT / "style_brief.json").read_text(encoding="utf-8"))
    for slot, series in zip(state["slots"], pipeline.SERIES):
        for part in range(1, slot["arc"]["total_episodes"] + 1):
            slot["arc"]["next_episode"] = part
            assert pipeline.write_episode(slot["arc"], series, brief)["beats"], f"{slot['arc']['title']} part {part}"
    print("schedule checks passed: " + ", ".join(titles))


if __name__ == "__main__":
    main()
