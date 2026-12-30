"""Checks how episode figures are stored and added up, with made-up numbers. Contacts nobody."""

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import posting
import update_metrics

NOW = datetime(2027, 1, 5, 6, 0, tzinfo=update_metrics.LONDON)


def episode(arc, part, day, live=True):
    return {"arc_title": arc, "part": part, "total_parts": 4, "mood": "dark", "duration": 80.0, "live": live, "publish_at": f"2027-01-{day:02}T17:30:00+00:00"}


def result(arc, part, views, seconds):
    return {"text": f"Caption. {arc}, part {part} of 4. Follow.", "sentAt": f"2027-01-0{part}T17:30:00Z", "metricsUpdatedAt": "2027-01-05T03:00:00Z",
            "metrics": {"views": views, "reactions": 3.0, "averageTimeWatched": seconds}}


def main():
    state = {"history": [episode("A", 1, 1), episode("A", 2, 2), episode("B", 1, 1), episode("B", 1, 1, live=False), episode("A", 3, 6)]}
    metrics = {"snapshots": [], "api_spend": [], "rewards": []}
    update_metrics.record_results(metrics, state, [], NOW)
    empty = update_metrics.summarise(metrics, state, NOW)
    assert metrics["episodes"] == [] and metrics["snapshots"] == [], "no figures means nothing is recorded"
    assert empty["lifetime_views"] is empty["average_watched"] is empty["top_arc"] is None and empty["videos_posted"] == 3, empty

    update_metrics.record_results(metrics, state, [result("A", 1, 100, 40), result("A", 2, 300, 60), result("B", 1, 500, 20)], NOW)
    total = update_metrics.summarise(metrics, state, NOW)
    assert total["lifetime_views"] == total["views_30d"] == 900 and total["average_views"] == 300, total
    assert total["top_arc"] == "B" and total["average_watched"] == round(100 * (100 * .5 + 300 * .75 + 500 * .25) / 900, 1), total
    assert metrics["episodes"][0]["likes"] == 3 and metrics["episodes"][0]["shares"] == 0

    # The next day: newer figures replace old ones, and posts Buffer no longer lists are kept.
    later = NOW.replace(day=6)
    update_metrics.record_results(metrics, state, [result("A", 2, 350, 60)], later)
    total = update_metrics.summarise(metrics, state, later)
    assert len(metrics["episodes"]) == 3 and total["lifetime_views"] == 950 and total["daily_views"][0]["views"] == 50, total

    nodes = [{"id": "1", "text": "x", "sentAt": None, "metricsUpdatedAt": None, "metrics": [{"type": "views", "value": 0.0}]},
             {"id": "2", "text": "y", "sentAt": None, "metricsUpdatedAt": "now", "metrics": [{"type": "views", "value": 7.0}]}]
    posting.ask = lambda query, variables: {"posts": {"edges": [{"node": node} for node in nodes]}}
    found = posting.results({"id": "c", "organizationId": "o"})
    assert [post["metrics"] for post in found] == [{"views": 7.0}], "posts without figures yet are left out"
    print("figures checks passed")


if __name__ == "__main__":
    main()
