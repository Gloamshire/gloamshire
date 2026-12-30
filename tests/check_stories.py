"""Checks every saved story and counts what is left to post.

  python tests/check_stories.py                 check the stories
  python tests/check_stories.py --at-least 4    also fail when fewer episodes than this are left
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pipeline
from common import read_json

STORY_FIELDS = {"slot", "order", "title", "premise", "mood", "episodes"}
EPISODE_FIELDS = {"title", "hook_text", "summary", "caption", "beats"}
BEAT_FIELDS = {"text", "scene", "object", "label", "figures", "camera", "sfx"}
NOT_ALLOWED = re.compile(r"https?:|www\.|[@#<>{}\[\]]|\.(com|co\.uk|net|org)\b", re.I)
COPIED_WORDS = 10  # this many words in a row must not appear in two stories


def check_story(story, made=frozenset()):
    """Yield everything wrong with one story. `made` holds the parts already turned into videos."""
    if set(story) != STORY_FIELDS:
        yield f"the fields must be exactly {sorted(STORY_FIELDS)}"
        return
    if story["slot"] not in (1, 2, 3) or not isinstance(story["order"], int):
        yield "slot or order is not allowed"
    if story["mood"] not in pipeline.MOODS or not 1 <= len(story["title"]) <= 32 or len(story["episodes"]) not in (1, 4, 5, 6):
        yield "the mood, title or number of parts is not allowed"
    if not 40 <= len(story["premise"]) <= 260:
        yield "the premise must be 40 to 260 characters"
    if NOT_ALLOWED.search(story["title"] + " " + story["premise"]):
        yield "the title or premise has a link, @name, hashtag or code in it"
    for part, episode in enumerate(story["episodes"], 1):
        # Only parts that were made before these fields existed may leave them out.
        fields = set(episode) | (set(pipeline.EXTRAS) if (story["title"], part) in made else set())
        if fields != EPISODE_FIELDS | set(pipeline.EXTRAS) or any(set(beat) != BEAT_FIELDS for beat in episode["beats"]):
            yield f"part {part}: a field is missing or unknown"
            continue
        try:
            pipeline.validate_episode(episode)
        except (ValueError, KeyError, TypeError) as error:
            yield f"part {part}: {error}"
        words = [episode[key] for key in ("title", "hook_text", "summary", "caption")]
        words += [str(episode.get(key, "")) for key in pipeline.EXTRAS]
        if NOT_ALLOWED.search(" ".join(words + [f"{beat['text']} {beat['label']}" for beat in episode["beats"]])):
            yield f"part {part}: there is a link, @name, hashtag or code in it"
        if not 20 <= len(episode["caption"]) <= 160:
            yield f"part {part}: the caption must be 20 to 160 characters"
        if sum(beat["sfx"] == "impact" for beat in episode["beats"]) > 5:
            yield f"part {part}: impact is used more than five times"
        for number, beat in enumerate(episode["beats"], 1):
            if (beat["scene"] == "clue") == (beat["object"] == "none"):
                yield f"part {part} beat {number}: a clue needs an object, and other scenes use none"
            if beat["scene"] == "clock" and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", beat["label"]):
                yield f"part {part} beat {number}: a clock needs a time such as 00:10"
            if beat["label"] != beat["label"].upper():
                yield f"part {part} beat {number}: the label must be in capitals"


def phrases(story):
    words = re.findall(r"[a-z']+", " ".join(b["text"] for e in story["episodes"] for b in e["beats"]).lower())
    return {" ".join(words[i:i + COPIED_WORDS]) for i in range(len(words) - COPIED_WORDS + 1)}


def main():
    problems, seen, facts = [], [], {}
    state = pipeline.load_state()
    made = {(item["arc_title"], item["part"]) for item in state["history"] if item["live"]}
    for path in sorted(pipeline.STORIES_DIR.glob("*.json")):
        try:
            story = read_json(path, {})
            found = list(check_story(story, made))
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            problems.append(f"{path.name}: could not be read ({type(error).__name__}: {error})")
            continue
        problems += [f"{path.name}: {problem}" for problem in found]
        if found:
            continue
        for name, other in seen:
            if story["title"].lower() == other["title"].lower() or (story["slot"], story["order"]) == (other["slot"], other["order"]):
                problems.append(f"{path.name}: the title or running order is already used by {name}")
            if copied := phrases(story) & phrases(other):
                problems.append(f"{path.name}: repeats a passage from {name}: '{min(copied)}'")
        for part, fact in enumerate((episode.get("fact", "").lower() for episode in story["episodes"]), 1):
            if fact and fact in facts:
                problems.append(f"{path.name} part {part}: the fact is already used by {facts[fact]}")
            facts[fact] = path.name
        seen.append((path.name, story))
    if problems:
        sys.exit("\n".join(problems))

    left = pipeline.episodes_ready(state, live=True)
    whole = sum(len(story["episodes"]) == 1 for story in pipeline.unused_stories(state, live_only=True))
    print(f"Stories checked: {len(seen)}. Next running order: {max(s['order'] for _, s in seen) + 1}. Episodes left to post: {left}. "
          f"Whole stories left: {whole}. Parts left: {left - whole}")
    if "--at-least" in sys.argv and left < int(sys.argv[sys.argv.index("--at-least") + 1]):
        sys.exit(f"Only {left} new episodes are left. Add more stories before they run out")


if __name__ == "__main__":
    main()
