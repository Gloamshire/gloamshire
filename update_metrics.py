"""Record channel readings, work out the dashboard numbers and write dashboard/data.js.

Each episode's views, likes, comments, shares and watch time come from Buffer once a day.
Buffer doesn't report followers or qualified views, so those come from the "Run workflow"
form on GitHub (copy them from TikTok Studio). Every field is optional:
  STAT_FOLLOWERS, STAT_LIFETIME_VIEWS, STAT_VIEWS_30D, STAT_COMPLETION_RATE,
  STAT_QUALIFIED_VIEWS_30D, STAT_VIDEOS_POSTED, STAT_TOP_ARC, STAT_REWARDS_GBP
Numbers that have never been entered stay empty. Nothing is invented.
"""

import json
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import posting
from common import episode_label, METRICS_PATH, ROOT, load_metrics, log_error, read_json, write_json

LONDON = ZoneInfo("Europe/London")
DATA_JS_PATH = ROOT / "dashboard" / "data.js"
FOLLOWER_GOAL = 10_000
VIEW_GOAL = 100_000

READINGS = {
    "STAT_FOLLOWERS": ("followers", int),
    "STAT_LIFETIME_VIEWS": ("lifetime_views", int),
    "STAT_VIEWS_30D": ("views_30d", int),
    "STAT_COMPLETION_RATE": ("completion_rate", float),
    "STAT_QUALIFIED_VIEWS_30D": ("qualified_views_30d", int),
    "STAT_VIDEOS_POSTED": ("videos_posted", int),
}


def read_number(name, kind):
    raw = (os.environ.get(name) or "").strip().replace(",", "").rstrip("%")
    if not raw:
        return None
    try:
        value = kind(float(raw))
    except ValueError:
        raise SystemExit(f"{name} must be a number")
    if value < 0 or (name == "STAT_COMPLETION_RATE" and value > 100):
        raise SystemExit(f"{name} is out of range")
    return value


def record_readings(metrics, now):
    today = now.date().isoformat()
    entered = {}
    for name, (field, kind) in READINGS.items():
        value = read_number(name, kind)
        if value is not None:
            entered[field] = value
    top_arc = (os.environ.get("STAT_TOP_ARC") or "").strip()[:60]
    if top_arc:
        entered["top_arc"] = top_arc

    if entered:
        snapshots = metrics["snapshots"]
        if snapshots and snapshots[-1]["date"] == today:
            snapshots[-1].update(entered)
        else:
            snapshots.append({"date": today, **entered})
        metrics["snapshots"] = snapshots[-800:]

    rewards = read_number("STAT_REWARDS_GBP", float)
    if rewards is not None:
        month = today[:7]
        metrics["rewards"] = [r for r in metrics["rewards"] if r["month"] != month]
        metrics["rewards"].append({"month": month, "gbp": round(rewards, 2)})
        metrics["rewards"].sort(key=lambda r: r["month"])


def read_results():
    """Figures for each sent post, or nothing when Buffer can't be asked."""
    if not posting.enabled():
        return []
    try:
        return posting.results(posting.connect())
    except posting.PostingError as error:
        log_error("figures", error)
        return []


def record_results(metrics, state, results, now):
    """Keep one row per episode, replaced by newer figures. Older rows stay when Buffer stops listing them."""
    rows = {row["episode"]: row for row in metrics.get("episodes", [])}
    for item in state["history"]:
        name = episode_label(item["arc_title"], item["part"], item["total_parts"])
        found = next((post for post in results if name in post["text"]), None) if item["live"] else None
        if not found:
            continue
        figure = lambda key: found["metrics"].get(key) or 0
        rows[name] = {
            "episode": name,
            "arc": item["arc_title"],
            "part": item["part"],
            "total_parts": item["total_parts"],
            "mood": item["mood"],
            "posted_at": found["sentAt"],
            "views": round(figure("views")),
            "likes": round(figure("reactions")),
            "comments": round(figure("comments")),
            "shares": round(figure("shares")),
            "average_seconds": round(figure("averageTimeWatched"), 1),
            "duration": item["duration"],
            "updated_at": found["metricsUpdatedAt"],
        }
    metrics["episodes"] = sorted(rows.values(), key=lambda row: row["posted_at"])
    if results and rows:
        today = now.date().isoformat()
        if not metrics["snapshots"] or metrics["snapshots"][-1]["date"] != today:
            metrics["snapshots"].append({"date": today})
        # A figure typed in from TikTok Studio today wins.
        metrics["snapshots"][-1].setdefault("lifetime_views", sum(row["views"] for row in rows.values()))


def best_arc(rows):
    """The story with the most views per part."""
    arcs = {}
    for row in rows:
        arcs.setdefault(row["arc"], []).append(row["views"])
    return max(arcs, key=lambda arc: sum(arcs[arc]) / len(arcs[arc])) if any(row["views"] for row in rows) else None


def average_watched(rows):
    """Average share of an episode that a viewer watched, in percent, weighted by views."""
    timed = [row for row in rows if row["views"] and row["average_seconds"]]
    views = sum(row["views"] for row in timed)
    return round(100 * sum(row["views"] * row["average_seconds"] / row["duration"] for row in timed) / views, 1) if views else None


def latest(snapshots, field):
    return next((s[field] for s in reversed(snapshots) if field in s), None)


def change_since(snapshots, field, days, today):
    """Change from the newest reading that is at least `days` old, or None without one."""
    readings = [s for s in snapshots if field in s]
    cutoff = (today - timedelta(days=days)).isoformat()
    older = [s for s in readings if s["date"] <= cutoff]
    if not older:
        return None
    return readings[-1][field] - older[-1][field]


def daily_views(snapshots, today):
    """Views gained at each reading in the last 30 days, compared with the reading before."""
    readings = [s for s in snapshots if "lifetime_views" in s]
    start = (today - timedelta(days=29)).isoformat()
    bars = []
    for before, after in zip(readings, readings[1:]):
        if after["date"] >= start:
            bars.append({
                "date": after["date"],
                "views": max(0, after["lifetime_views"] - before["lifetime_views"]),
                "since": before["date"],
            })
    return bars


def summarise(metrics, state, now):
    today = now.date()
    snapshots = metrics["snapshots"]
    live = [item for item in state["history"] if item["live"] and datetime.fromisoformat(item["publish_at"]) < now]
    rows = metrics.get("episodes", [])
    posted = latest(snapshots, "videos_posted")
    if posted is None and live:
        posted = len(live)

    lifetime = latest(snapshots, "lifetime_views")
    views_30d = latest(snapshots, "views_30d")
    if views_30d is None:
        views_30d = change_since(snapshots, "lifetime_views", 30, today)
    if views_30d is None and live and datetime.fromisoformat(live[0]["publish_at"]) > now - timedelta(days=30):
        views_30d = lifetime  # the channel is younger than 30 days
    followers = latest(snapshots, "followers")

    month = today.isoformat()[:7]
    spend = metrics["api_spend"]
    spend_by_month = {}
    for item in spend:
        spend_by_month[item["at"][:7]] = spend_by_month.get(item["at"][:7], 0) + item["gbp"]
    rewards = {item["month"]: item["gbp"] for item in metrics["rewards"]}
    months = sorted(set(spend_by_month) | set(rewards))[-12:]

    return {
        "followers": followers,
        "followers_gain_7d": change_since(snapshots, "followers", 7, today),
        "lifetime_views": lifetime,
        "views_30d": views_30d,
        "qualified_views_30d": latest(snapshots, "qualified_views_30d"),
        "completion_rate": latest(snapshots, "completion_rate"),
        "average_watched": average_watched(rows),
        "top_arc": best_arc(rows) or latest(snapshots, "top_arc"),
        "videos_posted": posted,
        "average_views": round(lifetime / posted) if lifetime is not None and posted else None,
        "daily_views": daily_views(snapshots, today),
        "last_reading": snapshots[-1]["date"] if snapshots else None,
        "episodes_made": len(state["history"]),
        "spend_month_gbp": round(spend_by_month.get(month, 0), 4),
        "spend_total_gbp": round(sum(item["gbp"] for item in spend), 4),
        "follower_goal": FOLLOWER_GOAL,
        "view_goal": VIEW_GOAL,
        "eligible": (followers or 0) >= FOLLOWER_GOAL and (views_30d or 0) >= VIEW_GOAL,
        "net_by_month": [
            {
                "month": m,
                "rewards": round(rewards.get(m, 0), 2),
                "spend": round(spend_by_month.get(m, 0), 2),
                "net": round(rewards.get(m, 0) - spend_by_month.get(m, 0), 2),
            }
            for m in months
        ],
    }


def write_dashboard_data(metrics, state, brief):
    slots = [
        {
            "slot": slot["slot"],
            "series": slot["series"],
            "status": slot["status"],
            "arc": {
                key: slot["arc"][key]
                for key in ("title", "premise", "mood", "voice", "next_episode", "total_episodes")
            } if slot["arc"] else None,
        }
        for slot in state["slots"]
    ]
    payload = {
        "generated_at": metrics["updated_at"],
        "pipeline": metrics["pipeline"],
        "summary": metrics["summary"],
        "errors": metrics["errors"][-8:][::-1],
        "slots": slots,
        "episodes": metrics.get("episodes", [])[-30:][::-1],
        "recent": state["history"][-6:][::-1],
        "brief": {
            "source": brief.get("source"),
            "generated_at": brief.get("generated_at"),
            "trend_notes": brief.get("trend_notes", []),
            "hook_patterns": brief.get("hook", {}).get("patterns", []),
        },
    }
    # "<" is escaped so no text in the data can close the script tag.
    text = json.dumps(payload, ensure_ascii=False, indent=1).replace("<", "\\u003c")
    DATA_JS_PATH.write_text(f"window.DASHBOARD_DATA = {text};\n", encoding="utf-8")


def main():
    now = datetime.now(LONDON)
    results = read_results()
    metrics = load_metrics()
    state = read_json(ROOT / "series_state.json", {"slots": [], "history": []})
    brief = read_json(ROOT / "style_brief.json", {})
    record_readings(metrics, now)
    record_results(metrics, state, results, now)
    metrics["summary"] = summarise(metrics, state, now)
    metrics["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    write_json(METRICS_PATH, metrics)
    write_dashboard_data(metrics, state, brief)
    print("metrics.json and dashboard/data.js written")


if __name__ == "__main__":
    main()
