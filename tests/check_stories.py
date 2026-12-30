"""Checks every saved story against the pipeline's own rules and counts what is left to post."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pipeline
from common import read_json

problems, titles, orders = [], set(), set()
for path in sorted(pipeline.STORIES_DIR.glob("*.json")):
    story = read_json(path, {})
    place = (story["slot"], story["order"])
    if story["title"] in titles or place in orders:
        problems.append(f"{path.name}: the title or running order is already used")
    titles.add(story["title"])
    orders.add(place)
    if story["mood"] not in pipeline.MOODS or not 4 <= len(story["episodes"]) <= 6 or len(story["title"]) > 32:
        problems.append(f"{path.name}: the mood, title or number of parts is not allowed")
    for part, episode in enumerate(story["episodes"], 1):
        try:
            pipeline.validate_episode(episode)
        except (ValueError, KeyError, TypeError) as error:
            problems.append(f"{path.name} part {part}: {error}")

if problems:
    sys.exit("\n".join(problems))
state = pipeline.load_state()
print(f"Stories checked: {len(titles)}. Episodes left to post: {pipeline.episodes_ready(state['slots'][0], state, live=True)}")
