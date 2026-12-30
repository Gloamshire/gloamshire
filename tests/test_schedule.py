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
        assert jobs[0][1] == at("2026-12-30T15:30") and jobs[1][1] == at("2026-12-30T22:32"), jobs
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
    assert sorted(slot for slot, _ in jobs) == slots and len(usual) + len(jobs) == pipeline.MAX_WAITING, "Buffer's queue never overflows"
    extra = usual + [booked(1, f"2027-07-0{day}T10:00") for day in (8, 9)]
    assert len(pipeline.plan_posts(morning, slots, WINDOWS, extra)) == 1, "stops when the queue is full"
    jobs = pipeline.plan_posts(morning, slots, WINDOWS, today[:2])
    assert len(jobs) == 7 and jobs[0][0] == 3 and jobs[0][1].date() == morning.date()
    assert len(pipeline.plan_posts(at("2027-07-05T21:00"), slots, WINDOWS, today[:2])) == 6, "too late for today"

    # Stories starting together must be different ones.
    state = {"arcs_started": 0, "history": [], "slots": [{"slot": n, "status": "active", "arc": None} for n in slots]}
    ready = pipeline.episodes_ready(state, live=True)
    for slot, series in zip(state["slots"], pipeline.SERIES):
        pipeline.ensure_arc(slot, series, state, {}, live=True)
    titles = [slot["arc"]["title"] for slot in state["slots"]]
    assert len(set(titles)) == 3, titles
    assert pipeline.episodes_ready(state, live=True) == ready, "starting a story doesn't change how many parts are left"
    brief = json.loads((pipeline.ROOT / "style_brief.json").read_text(encoding="utf-8"))
    for slot, series in zip(state["slots"], pipeline.SERIES):
        for part in range(1, slot["arc"]["total_episodes"] + 1):
            slot["arc"]["next_episode"] = part
            assert pipeline.write_episode(slot["arc"], series, brief)["beats"], f"{slot['arc']['title']} part {part}"
    print("schedule checks passed: " + ", ".join(titles))


if __name__ == "__main__":
    main()
