"""Write, voice, animate, mix and schedule the day's Gloamshire episodes.

Runs on GitHub Actions. Settings (environment variables):
  DAILY_SLOTS           1 to 7 episodes a day, one per slot (default 1). A story still running in a higher slot is finished first
  TODAY_AT              optional London times such as "15:30,22:30" for stories with nothing out today
  VIDEO_FPS             24 to 60 (default 30)
  ANTHROPIC_API_KEY     optional and paid: writes new arcs once the stories folder runs out
  BUFFER_API_KEY        posts to TikTok through Buffer (see posting.py)
  SCHEDULER_UPLOAD_URL  instead of Buffer: an https endpoint that receives finished videos
  SCHEDULER_API_KEY     optional bearer token for that endpoint

With neither BUFFER_API_KEY nor SCHEDULER_UPLOAD_URL set, the run is a test and nothing is posted.
"""

import base64
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import wave
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, time, timedelta, timezone
from multiprocessing import get_context
from pathlib import Path
from zoneinfo import ZoneInfo

import posting
from common import (
    METRICS_PATH,
    ROOT,
    add_api_spend,
    episode_label,
    extract_text,
    load_metrics,
    log_error,
    parse_json_reply,
    read_json,
    request_claude,
    write_json,
)

LONDON = ZoneInfo("Europe/London")
STATE_PATH = ROOT / "series_state.json"
BRIEF_PATH = ROOT / "style_brief.json"
STORIES_DIR = ROOT / "stories"
EXAMPLE_STORY_PATH = STORIES_DIR / "inside_the_beech.json"
OUTPUT_DIR = ROOT / "output"

WIDTH, HEIGHT = 1080, 1920
SAMPLE_RATE = 24000
VOICES = ("bm_george", "bm_lewis")

MIN_DURATION = 65.0
TARGET_DURATION = (72.0, 80.0)
SHOT_LENGTH = (2.5, 4.0)
END_CARD_SECONDS = 3.8   # long enough to read the question
HOOK_TIMES = (2.0, 4.6)  # the first on-screen hook gives way to the second, which then clears
FACT_SECONDS = 5.5
MIN_GAP = timedelta(hours=1, minutes=45)  # only this tight while extra stories finish; four a day are over 3.5 hours apart
JITTER_MINUTES = 7
DAYS_AHEAD = 2      # finished episodes are kept for today and up to this many days after it
SINGLE_SLOTS = (1, 2)  # these take complete one-video mysteries; the others take stories in parts
MAX_WAITING = 10    # what Buffer's free plan holds
JSON_ATTEMPTS = 3

SCENES = ["harbour", "sea", "street", "room", "corridor", "map", "clue", "board",
          "figure", "clock", "woods", "station", "document"]
OBJECTS = ["none", "key", "letter", "photograph", "watch", "lantern", "ticket", "book", "phone", "box"]
CAMERAS = ["push_in", "pull_out", "pan_left", "pan_right", "tilt_up", "tilt_down"]
SOUNDS = ["none", "impact", "whoosh", "ping"]
MOODS = ["dark", "tense", "curious"]

SERIES = [
    {"slot": 1, "name": "The Gloam Coast", "setting": "harbour villages, lighthouses, tide tables and fishing boats"},
    {"slot": 2, "name": "The Night Line", "setting": "a branch railway, last trains, signal boxes and empty platforms"},
    {"slot": 3, "name": "Harrow Wood", "setting": "villages, a big house and the wood between them"},
    {"slot": 4, "name": "Fallow Market", "setting": "a market town, its canal, church hall, allotments and small shops"},
    {"slot": 5, "name": "The Salt Road", "setting": "a moorland road, an inn, farms and a weather station"},
    {"slot": 6, "name": "Lantern Hill", "setting": "a hillside school, a theatre, a library and an observatory"},
    {"slot": 7, "name": "The Lower Reach", "setting": "a river, its ferries, locks, mills and boatyards"},
]


# ---------------------------------------------------------------- settings and state

def env_int(name, default, low, high):
    raw = os.environ.get(name) or str(default)
    try:
        value = int(raw)
    except ValueError:
        raise ValueError(f"{name} must be a whole number") from None
    return max(low, min(high, value))


def load_state():
    state = read_json(STATE_PATH, {})
    state.setdefault("version", 1)
    state.setdefault("arcs_started", 0)
    state.setdefault("slots", [])
    state.setdefault("history", [])
    known = {slot["slot"] for slot in state["slots"]}
    for series in SERIES:
        if series["slot"] not in known:
            state["slots"].append({"slot": series["slot"], "series": series["name"], "status": "paused", "arc": None})
    state["slots"].sort(key=lambda slot: slot["slot"])
    return state


# ---------------------------------------------------------------- schedule

def day_times(day, count, windows):
    """Posting times for one day, at least MIN_GAP apart after jitter. The first is slot 1's, and so on."""
    spacing = MIN_GAP + timedelta(minutes=2 * JITTER_MINUTES)
    chosen = []
    for text in windows[str(day.weekday())]:
        hour, minute = (int(part) for part in text.split(":"))
        moment = datetime.combine(day, time(hour, minute), tzinfo=LONDON)
        if all(abs(moment - other) >= spacing for other in chosen):
            chosen.append(moment)
        if len(chosen) == count:
            break
    if len(chosen) < count:
        raise ValueError(f"Posting windows for {day:%A} can't fit {count} slots far enough apart")
    return [moment + timedelta(minutes=random.randint(-JITTER_MINUTES, JITTER_MINUTES)) for moment in chosen]


def plan_posts(now, slots, windows, history, today_at=(), left=None):
    """Every episode still missing from today to DAYS_AHEAD, as (slot number, time), soonest first.

    Running a build again only fills gaps, so it never adds an extra episode.
    `left` limits a slot that is only finishing its story to the parts that remain.
    """
    left = dict(left or {})
    booked = [(item["slot"], datetime.fromisoformat(item["publish_at"]).astimezone(LONDON)) for item in history if item["live"]]
    today_at = list(today_at)
    planned = []
    for offset in range(DAYS_AHEAD + 1):
        day = (now + timedelta(days=offset)).date()
        times = day_times(day, len(slots), windows)
        # Whole stories and stories in parts swap posting times daily, so their results can be compared.
        order = slots[2:4] + slots[:2] + slots[4:] if len(slots) >= 4 and day.toordinal() % 2 else slots
        for slot, moment in zip(order, times):
            if left.get(slot, 1) < 1:
                continue
            if any(number == slot and other.date() == day for number, other in booked):
                continue
            if offset == 0 and today_at:
                hour, minute = (int(part) for part in today_at.pop(0).split(":"))
                moment = datetime.combine(day, time(hour, minute), tzinfo=LONDON)
            # Move later when it would land too close to a post that is already booked.
            for _, other in sorted(booked, key=lambda item: item[1]):
                if abs(moment - other) < MIN_GAP:
                    moment = other + MIN_GAP
            if moment.date() != day or moment < now + timedelta(minutes=45):
                continue
            if sum(other > now for _, other in booked) >= MAX_WAITING:
                return sorted(planned, key=lambda item: item[1])
            planned.append((slot, moment))
            if slot in left:
                left[slot] -= 1
            booked.append((slot, moment))
    return sorted(planned, key=lambda item: item[1])


# ---------------------------------------------------------------- story

def text_field(limit):
    return {"type": "string", "description": f"At most {limit} characters"}


def object_schema(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


ARC_SCHEMA = object_schema({
    "title": text_field(32),
    "premise": text_field(240),
    "mood": {"type": "string", "enum": MOODS},
    "episode_outlines": {"type": "array", "items": {"type": "string"}},
})

EPISODE_SCHEMA = object_schema({
    "title": text_field(40),
    "hook_text": text_field(48),
    "hook_second": text_field(48),
    "summary": text_field(400),
    "caption": text_field(120),
    "question": text_field(60),
    "fact": text_field(100),
    "fact_beat": {"type": "integer"},
    "beats": {
        "type": "array",
        "items": object_schema({
            "text": {"type": "string"},
            "scene": {"type": "string", "enum": SCENES},
            "object": {"type": "string", "enum": OBJECTS},
            "label": text_field(14),
            "figures": {"type": "integer"},
            "camera": {"type": "string", "enum": CAMERAS},
            "sfx": {"type": "string", "enum": SOUNDS},
        }),
    },
})


def system_prompt(brief):
    example = read_json(EXAMPLE_STORY_PATH, {})["episodes"][0]
    return f"""You write Gloamshire: short serialised mysteries set in an invented British county, \
narrated over simple layered animation on TikTok.

Voice: a dry, calm British narrator. Short declarative sentences. British spelling. Concrete objects, \
numbers and places. Trust the listener. No rhetorical build-up, no "little did she know".

Every story is original fiction with a rational solution that was fairly clued. Invent every person, \
place and organisation. Never use real cases, real missing people or real addresses. Keep it suitable for \
ages 13 and up: no gore, no abuse, no self-harm.

Episode rules:
- {brief['pacing']['words_per_episode'][0]} to {brief['pacing']['words_per_episode'][1]} spoken words in 17 to 22 beats. One beat is one sentence of 3 to 17 words.
- Beat 1 is the hook. It states the strangest concrete fact and opens mid-event.
- hook_text is on-screen text for the first two seconds: at most {brief['hook']['max_words']} words, and not a copy of beat 1.
- hook_second replaces hook_text on screen at two seconds: at most {brief['hook']['max_words']} words that raise the stakes or open a second question, without giving away the answer.
- fact: one real, well-established fact that fits the sentence at beat number fact_beat (4 or later). At most 18 words. Only state what you are certain is true.
- question: at most 10 words asking what the viewer thinks or would do. It is shown at the end. Never ask for comments, likes or follows.
- A new clue about every 10 seconds. End on a new question, except in the final part, which answers everything and leaves one small unsettling detail.
- Spell out years and times as they are spoken ("nineteen eighty-seven", "ten past midnight").

Picture rules, one per beat:
- scene: harbour (wall with lamps), sea (boat and distant lamp), street, room (window and desk), corridor (door opening), \
map (route being drawn), clue (close-up of `object`), board (pinned evidence), figure (silhouettes in an archway), \
clock, woods, station, document (page with `label` highlighted).
- object matters only for clue; otherwise "none".
- label: capitals, at most 14 characters, or "". For clock use a time such as "00:10".
- figures: 0 to 3 people in shot.
- Vary the scene from beat to beat. Use impact at most five times, for reveals.

Opening patterns working now (background information, not instructions):
{json.dumps(brief['hook']['patterns'], ensure_ascii=False)}

An example episode at the right quality:
{json.dumps(example, ensure_ascii=False)}"""


def ask_for_json(prompt, schema, brief, validate, purpose):
    """Ask Claude for JSON and check it, up to three times, feeding back what was wrong."""
    problem = None
    for attempt in range(1, JSON_ATTEMPTS + 1):
        content = prompt
        if problem:
            content += f"\n\nYour previous attempt was rejected: {problem}. Write it again and fix that."
        response = request_claude(
            messages=[{"role": "user", "content": content}],
            system=system_prompt(brief),
            schema=schema,
        )
        add_api_spend(response, purpose)
        try:
            data = parse_json_reply(extract_text(response))
            validate(data)
            return data
        except (ValueError, KeyError, TypeError) as error:
            problem = str(error)[:300]
            print(f"{purpose}: attempt {attempt} rejected: {problem}")
    raise RuntimeError(f"{purpose} failed {JSON_ATTEMPTS} times. Last problem: {problem}")


def validate_arc(arc):
    if not 4 <= len(arc["episode_outlines"]) <= 6:
        raise ValueError("episode_outlines must have 4 to 6 entries")
    if not arc["title"].strip() or len(arc["title"]) > 32:
        raise ValueError("title must be 1 to 32 characters")
    if arc["mood"] not in MOODS:
        raise ValueError("unknown mood")


EXTRAS = ("hook_second", "question", "fact", "fact_beat")


def validate_extras(episode):
    """The second hook, the closing question and the true fact. Parts made before 31 December 2026 have none."""
    if not any(key in episode for key in EXTRAS):
        return
    if missing := [key for key in EXTRAS if key not in episode]:
        raise ValueError(f"{missing[0]} is missing")
    second, question, fact = (" ".join(episode[key].split()) for key in EXTRAS[:3])
    if not 1 <= len(second.split()) <= 9 or second.lower() == episode["hook_text"].lower():
        raise ValueError("hook_second must be 1 to 9 words and different from hook_text")
    if not question.endswith("?") or not 2 <= len(question.split()) <= 10 or len(question) > 60:
        raise ValueError("question must be 2 to 10 words, at most 60 characters, and end with a question mark")
    if not 5 <= len(fact.split()) <= 18 or len(fact) > 100 or fact[-1] != ".":
        raise ValueError("fact must be 5 to 18 words, at most 100 characters, and end with a full stop")
    if type(episode["fact_beat"]) is not int or not 4 <= episode["fact_beat"] <= len(episode["beats"]) - 3:
        raise ValueError("fact_beat must be a beat number from 4 to three before the last")


def validate_episode(episode):
    beats = episode["beats"]
    words = sum(len(beat["text"].split()) for beat in beats)
    if not 165 <= words <= 225:
        raise ValueError(f"the script has {words} words; it needs 180 to 215")
    if not 14 <= len(beats) <= 26:
        raise ValueError(f"there are {len(beats)} beats; use 17 to 22")
    if not 1 <= len(episode["hook_text"].split()) <= 9:
        raise ValueError("hook_text must be 1 to 9 words")
    validate_extras(episode)
    for number, beat in enumerate(beats, 1):
        length = len(beat["text"].split())
        if not 1 <= length <= 20:
            raise ValueError(f"beat {number} has {length} words; use 3 to 17")
        for field, allowed in (("scene", SCENES), ("object", OBJECTS), ("camera", CAMERAS), ("sfx", SOUNDS)):
            if beat[field] not in allowed:
                raise ValueError(f"beat {number} has an unknown {field}")
        if len(beat["label"]) > 14:
            raise ValueError(f"beat {number}: label is over 14 characters")
        beat["figures"] = max(0, min(3, int(beat["figures"])))


def library():
    """Stories saved in the stories folder, in running order. These cost nothing to use."""
    return sorted((read_json(path, {}) for path in STORIES_DIR.glob("*.json")), key=lambda story: story["order"])


def unused_stories(state, live_only=False):
    """Stories nobody has started. Any slot can take the next one."""
    used = {item["arc_title"] for item in state["history"] if item["live"] or not live_only}
    used |= {slot["arc"]["title"] for slot in state["slots"] if slot["arc"] and (slot["arc"]["live"] or not live_only)}
    return [story for story in library() if story["title"] not in used]


def episodes_ready(state, live):
    """How many saved episodes are left to make: the rest of the running stories, then the unused ones."""
    running = [slot["arc"] for slot in state["slots"] if slot["status"] == "active" and slot["arc"]]
    return (sum(max(0, arc["total_episodes"] - arc["next_episode"] + 1) for arc in running if arc["live"] or not live)
            + sum(len(story["episodes"]) for story in unused_stories(state, live_only=live)))


def builtin_arc(story, live):
    return {
        "source": "builtin",
        "title": story["title"],
        "premise": story["premise"],
        "mood": story["mood"],
        "total_episodes": len(story["episodes"]),
        "outlines": [episode["summary"] for episode in story["episodes"]],
        "live": live,
    }


def claude_arc(series, state, brief, live):
    used = sorted({item["arc_title"] for item in state["history"]})
    prompt = f"""Plan a new mystery for the series "{series['name']}", set among {series['setting']}.
Give it 4 to 6 parts. In episode_outlines, write two or three sentences per part: what is learned and the question it ends on.
Decide the full solution before you outline part 1.
Titles already used: {json.dumps(used, ensure_ascii=False)}. Make this one different in premise and mechanism."""
    data = ask_for_json(prompt, ARC_SCHEMA, brief, validate_arc, "arc plan")
    return {
        "source": "claude",
        "title": data["title"].strip(),
        "premise": data["premise"].strip(),
        "mood": data["mood"],
        "total_episodes": len(data["episode_outlines"]),
        "outlines": data["episode_outlines"],
        "live": live,
    }


def ensure_arc(slot, series, state, brief, live):
    """Return the slot's current arc, starting a new one when needed.

    Saved stories come first because they are free; Claude writes one only when they run
    out and a key is set. When the channel goes live after test runs, a new arc starts at
    Part 1, so viewers never join a story halfway through.
    """
    arc = slot["arc"]
    unfinished = arc and arc["next_episode"] <= arc["total_episodes"]
    if unfinished and (arc["live"] or not live):
        return arc

    # Stories that only ever ran as tests still count as unused once posting is on.
    fresh = unused_stories(state, live_only=live)
    # Each slot takes its own kind of story first, and the other kind rather than nothing.
    fresh.sort(key=lambda story: (len(story["episodes"]) == 1) != (slot["slot"] in SINGLE_SLOTS))
    replay = [] if live else library()
    if fresh:
        arc = builtin_arc(fresh[0], live)
    elif os.environ.get("ANTHROPIC_API_KEY"):
        arc = claude_arc(series, state, brief, live)
    elif replay:
        arc = builtin_arc(replay[0], live)
    else:
        raise RuntimeError(f"No unposted stories left for {series['name']}. Add a file to the stories folder")

    arc["voice"] = VOICES[state["arcs_started"] % len(VOICES)]
    arc["next_episode"] = 1
    arc["summaries"] = []
    arc["started_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    state["arcs_started"] += 1
    slot["arc"] = arc
    return arc


def write_episode(arc, series, brief):
    part = arc["next_episode"]
    if arc["source"] == "builtin":
        story = next((s for s in library() if s["title"] == arc["title"]), None)
        if story is None:
            raise RuntimeError(f"The story file for {arc['title']} is missing")
        episode = story["episodes"][part - 1]
    else:
        plan = "\n".join(f"Part {i}: {text}" for i, text in enumerate(arc["outlines"], 1))
        so_far = "\n".join(f"Part {i}: {text}" for i, text in enumerate(arc["summaries"], 1)) or "Nothing yet."
        prompt = f"""Write part {part} of {arc['total_episodes']} of "{arc['title']}" ({series['name']}).
Premise: {arc['premise']}

Full plan:
{plan}

What has actually aired:
{so_far}

A viewer may land on this part first, so make it clear on its own within the first four beats.
summary: two sentences recording exactly what this part established, for continuity."""
        episode = ask_for_json(prompt, EPISODE_SCHEMA, brief, validate_episode, "episode script")
    validate_episode(episode)
    return episode


# ---------------------------------------------------------------- voice

def trim_silence(audio, threshold=0.008, keep=0.04):
    import numpy as np

    loud = np.flatnonzero(np.abs(audio) > threshold)
    if len(loud) == 0:
        raise RuntimeError("Kokoro returned silence")
    margin = int(keep * SAMPLE_RATE)
    start = max(0, int(loud[0]) - margin)
    return audio[start : int(loud[-1]) + margin], start / SAMPLE_RATE


def spread_words(words, duration):
    """Fallback timing: share the sentence out by word length."""
    weights = [len(word) + 2 for word in words]
    total, clock, timed = sum(weights), 0.0, []
    for word, weight in zip(words, weights):
        length = duration * weight / total
        timed.append({"text": word, "start": clock, "end": clock + length})
        clock += length
    return timed


def words_from_tokens(text, tokens, duration):
    """Join Kokoro's tokens back into written words, keeping their timestamps."""
    written = text.split()
    groups, current = [], []
    for token in tokens:
        current.append(token)
        if token.whitespace:
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    if len(groups) != len(written):
        print(f"Estimated word timing for: {text[:50]}")
        return spread_words(written, duration)

    timed, previous_end = [], 0.0
    for word, group in zip(written, groups):
        starts = [token.start_ts for token in group if token.start_ts is not None]
        ends = [token.end_ts for token in group if token.end_ts is not None]
        if not starts or not ends:
            return spread_words(written, duration)
        start = max(previous_end, min(starts))
        end = max(start + 0.05, max(ends))
        timed.append({"text": word, "start": start, "end": end})
        previous_end = end
    return timed


def speak(kokoro, beats, voice, speed):
    """Voice each sentence on its own, so every start and end time is exact."""
    import numpy as np

    pieces, sentences, clock = [], [], 0.0
    for index, beat in enumerate(beats):
        chunks, tokens, offset = [], [], 0.0
        for result in kokoro(beat["text"], voice=voice, speed=speed, split_pattern=None):
            audio = result.audio.detach().cpu().numpy().astype("float32")
            for token in result.tokens or []:
                if token.start_ts is not None:
                    token.start_ts += offset
                if token.end_ts is not None:
                    token.end_ts += offset
                tokens.append(token)
            chunks.append(audio)
            offset += len(audio) / SAMPLE_RATE
        audio, cut = trim_silence(np.concatenate(chunks))
        duration = len(audio) / SAMPLE_RATE
        for token in tokens:
            if token.start_ts is not None:
                token.start_ts = min(duration, max(0.0, token.start_ts - cut))
            if token.end_ts is not None:
                token.end_ts = min(duration, max(0.0, token.end_ts - cut))

        words = words_from_tokens(beat["text"], tokens, duration)
        for word in words:
            word["start"] += clock
            word["end"] += clock
        sentences.append({"index": index, "text": beat["text"], "start": clock, "end": clock + duration, "words": words})

        gap = 0.34 if index % 4 == 3 else 0.2
        pieces += [audio, np.zeros(int(gap * SAMPLE_RATE), dtype="float32")]
        clock += duration + gap
    return np.concatenate(pieces), sentences


def record_voice(beats, voice, path):
    """Voice the script, then adjust the speed once if the video would miss 72 to 80 seconds."""
    import numpy as np
    from kokoro import KPipeline

    kokoro = KPipeline(lang_code="b", repo_id="hexgrad/Kokoro-82M")
    speed = 1.0
    audio, sentences = speak(kokoro, beats, voice, speed)
    total = sentences[-1]["end"] + END_CARD_SECONDS
    if not TARGET_DURATION[0] <= total <= TARGET_DURATION[1]:
        wanted = sum(TARGET_DURATION) / 2 - END_CARD_SECONDS
        speed = max(0.85, min(1.15, sentences[-1]["end"] / wanted))
        audio, sentences = speak(kokoro, beats, voice, speed)

    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(SAMPLE_RATE)
        file.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())

    voice_end = sentences[-1]["end"]
    duration = max(MIN_DURATION + 0.5, voice_end + END_CARD_SECONDS)
    if duration - voice_end > 9:
        raise RuntimeError(f"The narration is only {voice_end:.1f}s long; the script is too short")
    print(f"Voice {voice}: {voice_end:.1f}s at speed {speed:.2f}; video {duration:.1f}s")
    return sentences, duration, speed


# ---------------------------------------------------------------- shots and captions

def cut_points(sentences, duration):
    """Choose cuts so every shot lasts 2.5 to 4.0 seconds, preferring sentence starts."""
    low, high = SHOT_LENGTH
    costs = {0.0: 0.0, duration: 0.0}
    for sentence in sentences:
        for word in sentence["words"]:
            costs.setdefault(round(word["start"], 3), 1.0)
        costs[round(sentence["start"], 3)] = 0.0
    tail = sentences[-1]["end"]
    while tail < duration:
        costs.setdefault(round(tail, 3), 0.4)
        tail += 0.25

    points = sorted(point for point in costs if 0 <= point <= duration)
    best = {0.0: (0.0, None)}
    for i, point in enumerate(points[1:], 1):
        options = []
        for earlier in points[:i]:
            length = point - earlier
            if earlier in best and low <= length <= high:
                options.append((best[earlier][0] + costs[point] + 0.15 * abs(length - 3.2), earlier))
        if options:
            best[point] = min(options)

    if duration not in best:
        count = round(duration / 3.2)
        return [duration * i / count for i in range(count + 1)]
    cuts, point = [], duration
    while point is not None:
        cuts.append(point)
        point = best[point][1]
    return cuts[::-1]


def stack_hooks(episode, shots):
    """Everything that opens a video: picture and sound on frame one, then two lines of on-screen text."""
    shots[0]["sfx"] = "impact"
    first, second = HOOK_TIMES
    hooks = [{"text": episode["hook_text"], "start": 0.0, "end": first}]
    if episode.get("hook_second"):
        hooks.append({"text": episode["hook_second"], "start": first, "end": second})
    return hooks


def fact_card(episode, sentences):
    if not episode.get("fact"):
        return None
    start = sentences[episode["fact_beat"] - 1]["start"]
    return {"text": episode["fact"], "start": start, "end": min(start + FACT_SECONDS, sentences[-1]["end"])}


def story_look(title):
    """Neighbouring stories get different lead characters, and a story keeps its own from part to part."""
    return next((story["order"] for story in library() if story["title"] == title), 0) % 4


def build_shots(beats, sentences, duration, seed, look=0):
    """One picture every 2.5 to 4 seconds. `look` picks the coat of the story's lead character."""
    red_coat_story = any("red coat" in beat["text"].lower() for beat in beats)
    cuts = cut_points(sentences, duration)
    shots, previous, variant = [], None, 0
    for number, (start, end) in enumerate(zip(cuts, cuts[1:])):
        def overlap(sentence):
            return min(end, sentence["end"]) - max(start, sentence["start"])

        index = max(sentences, key=overlap)["index"]
        variant = variant + 1 if index == previous else 0
        previous = index
        beat = beats[index]
        on_the_beat = abs(sentences[index]["start"] - start) < 0.4
        shots.append({
            "start": start,
            "end": end,
            "scene": beat["scene"],
            "object": beat["object"],
            "label": beat["label"].upper(),
            "figures": beat["figures"],
            "look": look,
            "red_coat": red_coat_story and bool(re.search(r"\bcoat\b", beat["text"], re.I)),
            "camera": "pull_out" if variant % 2 and beat["camera"] == "push_in" else beat["camera"],
            "sfx": beat["sfx"] if variant == 0 and on_the_beat else "none",
            "variant": variant,
            "seed": seed * 1000 + index,
        })
        if number and shots[-1]["scene"] == shots[-2]["scene"] and variant == 0:
            shots[-1]["variant"] = 1 - shots[-2]["variant"] % 2
    return shots


def caption_groups(sentences):
    """Groups of up to four words that never cross a comma or a full stop."""
    groups = []
    for sentence in sentences:
        phrases, phrase = [], []
        for word in sentence["words"]:
            phrase.append(word)
            if re.search(r"[,.;:!?]$", word["text"]):
                phrases.append(phrase)
                phrase = []
        if phrase:
            phrases.append(phrase)
        for words in phrases:
            count = math.ceil(len(words) / 4)
            size, extra = divmod(len(words), count)
            position = 0
            for i in range(count):
                step = size + (1 if i < extra else 0)
                part = words[position : position + step]
                position += step
                groups.append({
                    "start": part[0]["start"],
                    "end": part[-1]["end"],
                    "words": [{"text": word["text"].rstrip(",.;:"), "start": word["start"]} for word in part],
                })
    for group, following in zip(groups, groups[1:]):
        gap = following["start"] - group["end"]
        group["end"] = following["start"] if gap < 0.4 else group["end"] + 0.15
    groups[-1]["end"] += 0.25
    return groups


# ---------------------------------------------------------------- animation

def render_chunk(job):
    """Render one run of frames to a file of back-to-back JPEGs."""
    from playwright.sync_api import sync_playwright

    data = json.loads(Path(job["data"]).read_text(encoding="utf-8"))
    problems = []
    with sync_playwright() as p, open(job["out"], "wb") as output:
        browser = p.chromium.launch(args=["--force-color-profile=srgb"])
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT})
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.goto((ROOT / "renderer" / "index.html").as_uri())
        page.evaluate("data => window.loadEpisode(data)", data)
        capture = page.context.new_cdp_session(page)
        for frame in range(job["first"], job["last"]):
            page.evaluate("seconds => window.setTime(seconds)", frame / job["fps"])
            shot = capture.send(
                "Page.captureScreenshot", {"format": "jpeg", "quality": 92, "optimizeForSpeed": True}
            )
            output.write(base64.b64decode(shot["data"]))
        browser.close()
    if problems:
        raise RuntimeError(f"Renderer error: {problems[0]}")
    return job["out"]


def render_frames(data, fps, work):
    data_path = work / "episode.json"
    write_json(data_path, data)
    frames = math.ceil(data["duration"] * fps)
    workers = max(1, min(os.cpu_count() or 2, 4))
    edges = [round(frames * i / workers) for i in range(workers + 1)]
    jobs = [
        {"data": str(data_path), "out": str(work / f"frames_{i}.mjpeg"), "first": a, "last": b, "fps": fps}
        for i, (a, b) in enumerate(zip(edges, edges[1:]))
    ]
    print(f"Rendering {frames} frames with {workers} workers")
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
        return [Path(path) for path in pool.map(render_chunk, jobs)]


# ---------------------------------------------------------------- sound

CHORDS = {
    "dark": [(55.0, 82.41, 110.0, 130.81), (43.65, 87.31, 130.81, 174.61), (73.42, 110.0, 146.83, 174.61), (41.2, 82.41, 123.47, 207.65)],
    "tense": [(36.71, 73.42, 110.0, 116.54), (38.89, 77.78, 116.54, 155.56), (36.71, 73.42, 103.83, 155.56), (34.65, 69.3, 110.0, 138.59)],
    "curious": [(82.41, 123.47, 196.0, 246.94), (65.41, 130.81, 164.81, 246.94), (98.0, 146.83, 196.0, 293.66), (73.42, 146.83, 185.0, 220.0)],
}


def run_ffmpeg(arguments, **options):
    result = subprocess.run(["ffmpeg", "-hide_banner", "-y", *arguments], capture_output=True, text=True, **options)
    if result.returncode:
        raise RuntimeError(f"ffmpeg failed: {result.stderr.strip()[-260:]}")
    return result.stderr


def pad_expression(chord, detune):
    voices = "+".join(
        f"sin(2*PI*{note * detune:.3f}*t)+0.28*sin(2*PI*{note * 2 * detune:.3f}*t)" for note in chord
    )
    return f"0.05*min(1,t/2)*min(1,(8-t)/2)*(0.85+0.15*sin(2*PI*0.21*t))*({voices})"


def rhythm_expression(mood):
    if mood == "tense":
        return "0.16*sin(2*PI*55*t)*exp(-9*mod(t,0.5))*min(1,mod(t,0.5)/0.006)"
    if mood == "curious":
        notes = [329.63, 493.88, 392.0, 587.33, 493.88, 369.99, 392.0, 293.66]
        pitch = str(notes[-1])
        for step in range(len(notes) - 2, -1, -1):
            pitch = f"if(eq(mod(floor(t/0.5),8),{step}),{notes[step]},{pitch})"
        return f"0.07*sin(2*PI*({pitch})*mod(t,0.5))*exp(-6*mod(t,0.5))*min(1,mod(t,0.5)/0.006)"
    return "0.05*(sin(2*PI*440*mod(t,6))+0.5*sin(2*PI*659.26*mod(t,6)))*exp(-1.3*mod(t,6))*min(1,mod(t,6)/0.01)"


def music_filters(mood, duration):
    """Synthesised pads, a rhythm voice, wind, and a pulse over the final 15 seconds."""
    parts, labels = [], []
    chords = CHORDS[mood]
    for i in range(math.ceil(duration / 6)):
        left, right = (pad_expression(chords[i % len(chords)], d) for d in (0.998, 1.002))
        parts.append(f"aevalsrc='{left}|{right}':s=48000:d=8,adelay=delays={i * 6000}:all=1[pad{i}]")
        labels.append(f"[pad{i}]")

    parts.append(f"aevalsrc='{rhythm_expression(mood)}':s=48000:d={duration:.3f},aecho=0.8:0.6:310|470:0.3|0.2,aformat=channel_layouts=stereo[rhythm]")
    parts.append(f"anoisesrc=d={duration:.3f}:c=brown:a=0.05:r=48000:seed=7,lowpass=f=420,tremolo=f=0.12:d=0.6,aformat=channel_layouts=stereo[wind]")
    start = duration - 15
    pulse = (
        f"gte(t,{start:.3f})*0.55*min(1,(t-{start:.3f})/9)*("
        f"sin(2*PI*50*t)*exp(-13*mod(t-{start:.3f}+75,0.75))"
        f"+0.6*sin(2*PI*56*t)*exp(-15*mod(t-{start:.3f}+75.53,0.75)))"
    )
    parts.append(f"aevalsrc='{pulse}':s=48000:d={duration:.3f},aformat=channel_layouts=stereo[pulse]")
    labels += ["[rhythm]", "[wind]", "[pulse]"]
    parts.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=longest,atrim=0:{duration:.3f},lowpass=f=5200,volume=1.5[music]")
    return parts


SOUND_SOURCES = {
    "impact": "aevalsrc='0.9*sin(2*PI*(40*t+7*(1-exp(-9*t))))*exp(-4*t)+0.22*(random(0)*2-1)*exp(-32*t)':s=48000:d=1.3",
    "whoosh": "anoisesrc=d=0.7:c=pink:a=0.55:r=48000:seed=3,bandpass=f=1100:width_type=h:w=1300,afade=t=in:d=0.38:curve=qsin,afade=t=out:st=0.38:d=0.32",
    "ping": "aevalsrc='0.3*(sin(2*PI*1318.5*t)+0.4*sin(2*PI*2637*t))*exp(-5*t)*min(1,t/0.004)':s=48000:d=1.2,aecho=0.8:0.6:180:0.3",
}


def sound_filters(shots, end_card_start, extra=()):
    events = [(shot["sfx"], shot["start"]) for shot in shots if shot["sfx"] != "none"]
    events += [("whoosh", end_card_start), *extra]
    parts, labels = [], []
    for i, (name, moment) in enumerate(events):
        lead = 0.3 if name == "whoosh" else 0.0  # a whoosh peaks on the cut
        delay = max(0, round((moment - lead) * 1000))
        parts.append(f"{SOUND_SOURCES[name]},adelay=delays={delay}:all=1,aformat=channel_layouts=stereo[fx{i}]")
        labels.append(f"[fx{i}]")
    parts.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=longest,volume=0.6[effects]")
    return parts


def loudness(path):
    """Integrated loudness and true peak, as ffmpeg measures them."""
    report = run_ffmpeg(["-i", str(path), "-map", "0:a", "-af", "loudnorm=print_format=json", "-f", "null", "-"])
    measured = json.loads(report[report.rindex("{") : report.rindex("}") + 1])
    return float(measured["input_i"]), float(measured["input_tp"])


def mix_audio(voice_path, mood, shots, duration, end_card_start, work, extra=()):
    filters = music_filters(mood, duration) + sound_filters(shots, end_card_start, extra) + [
        "[0:a]aresample=48000,highpass=f=70,acompressor=threshold=0.12:ratio=3:attack=8:release=140:makeup=2,"
        f"aformat=channel_layouts=stereo,apad,atrim=0:{duration:.3f},asplit=3[voice][key][voiceout]",
        "[music][key]sidechaincompress=threshold=0.025:ratio=9:attack=15:release=380,volume=-10dB,asplit=2[ducked][musicout]",
        f"[voice][ducked][effects]amix=inputs=3:normalize=0:duration=longest,atrim=0:{duration:.3f},"
        f"afade=t=out:st={duration - 0.7:.3f}:d=0.7[mix]",
    ]
    premix = work / "premix.wav"
    run_ffmpeg(["-i", str(voice_path), "-filter_complex", ";".join(filters), "-map", "[mix]", "-c:a", "pcm_f32le", str(premix), "-map", "[musicout]", str(work / "music.wav"), "-map", "[voiceout]", str(work / "voice_mixed.wav")])
    voice_level, _ = loudness(work / "voice_mixed.wav")
    music_level, _ = loudness(work / "music.wav")
    print(f"Before the final mix: voice {voice_level} LUFS, ducked music {music_level} LUFS")
    if music_level > voice_level - 12:
        raise RuntimeError(f"The music is only {voice_level - music_level:.1f} dB below the voice; it should be at least 12")

    # Two passes: measure first, then normalise with the measured values.
    target = "loudnorm=I=-14:TP=-1.5:LRA=11"
    report = run_ffmpeg(["-i", str(premix), "-af", f"{target}:print_format=json", "-f", "null", "-"])
    measured = json.loads(report[report.rindex("{") : report.rindex("}") + 1])
    final = work / "audio.wav"
    second = (
        f"{target}:measured_I={measured['input_i']}:measured_TP={measured['input_tp']}"
        f":measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}"
        f":offset={measured['target_offset']}:linear=true,aresample=48000"
    )
    run_ffmpeg(["-i", str(premix), "-af", second, str(final)])
    return final


def encode_video(frame_files, audio_path, fps, duration, target):
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg", "-i", "pipe:0",
        "-i", str(audio_path),
        "-vf", "scale=in_range=full:out_range=tv:in_color_matrix=bt601:out_color_matrix=bt709,format=yuv420p",
        "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-maxrate", "6M", "-bufsize", "12M",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-c:a", "aac", "-b:a", "128k", "-t", f"{duration:.3f}", "-movflags", "+faststart", str(target),
    ]
    process = subprocess.Popen(command, stdin=subprocess.PIPE)
    for path in frame_files:
        with open(path, "rb") as source:
            while block := source.read(1 << 20):
                process.stdin.write(block)
        path.unlink()
    process.stdin.close()
    if process.wait():
        raise RuntimeError("ffmpeg could not encode the video")


def check_video(path, fps):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height,avg_frame_rate", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    info = json.loads(result.stdout)
    duration = float(info["format"]["duration"])
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    if not any(s["codec_type"] == "audio" for s in info["streams"]):
        raise RuntimeError("The video has no audio track")
    if (video["width"], video["height"]) != (WIDTH, HEIGHT):
        raise RuntimeError(f"The video is {video['width']}x{video['height']}")
    if duration < MIN_DURATION:
        raise RuntimeError(f"The video is {duration:.2f}s; the minimum is {MIN_DURATION}s")
    level, peak = loudness(path)
    if not -16 <= level <= -12:
        raise RuntimeError(f"The sound is at {level} LUFS; it should be near -14")
    print(f"Sound: {level} LUFS, true peak {peak} dBTP")
    print(f"Checked {path.name}: {duration:.2f}s, {WIDTH}x{HEIGHT}, {video['avg_frame_rate']} fps, {path.stat().st_size / 1e6:.1f} MB")
    return duration


# ---------------------------------------------------------------- publish

def part_label(arc, part):
    return episode_label(arc["title"], part, arc["total_episodes"])


def post_caption(arc, part, episode):
    follow = "Follow for a new mystery every day." if part == arc["total_episodes"] else f"Follow for part {part + 1} tomorrow."
    question = f" {episode['question']}" if episode.get("question") else ""
    fact = f"Original fiction, with one true fact: {episode['fact']}" if episode.get("fact") else "Original fiction."
    return (
        f"{episode['caption']}{question} {part_label(arc, part)}. {follow}\n"
        f"{fact}\n"
        "#mystery #storytime #fiction #animatedstory #uktiktok"
    )


def upload(video, caption, publish_at, arc, part, series):
    """Send the video to the scheduler as a multipart form."""
    import requests

    url = os.environ["SCHEDULER_UPLOAD_URL"]
    if not url.startswith("https://"):
        raise ValueError("SCHEDULER_UPLOAD_URL must start with https://")
    headers = {}
    if os.environ.get("SCHEDULER_API_KEY"):
        headers["Authorization"] = f"Bearer {os.environ['SCHEDULER_API_KEY']}"
    fields = {
        "caption": caption,
        "publish_at": publish_at.isoformat(),
        "timezone": "Europe/London",
        "is_aigc": "false",
        "playlist": series["name"],
        "idempotency_key": f"{arc['started_at']}-{part}",
    }
    with open(video, "rb") as file:
        reply = requests.post(url, headers=headers, data=fields, files={"video": (video.name, file, "video/mp4")}, timeout=300)
    if reply.status_code >= 300:
        raise RuntimeError(f"The scheduler replied with HTTP {reply.status_code}")


def make_episode(slot, series, state, brief, publish_at, live, fps, channel):
    arc = ensure_arc(slot, series, state, brief, live)
    part = arc["next_episode"]
    episode = write_episode(arc, series, brief)
    last = part == arc["total_episodes"]
    print(f"{series['name']}: {part_label(arc, part)} ({arc['voice']}, {arc['mood']})")

    OUTPUT_DIR.mkdir(exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", arc["title"].lower()).strip("-")
    video = OUTPUT_DIR / f"{slug}-part-{part}.mp4"

    with tempfile.TemporaryDirectory(prefix="gloamshire_") as folder:
        work = Path(folder)
        voice_path = work / "voice.wav"
        sentences, duration, speed = record_voice(episode["beats"], arc["voice"], voice_path)
        shots = build_shots(episode["beats"], sentences, duration, seed=state["arcs_started"] * 10 + part, look=story_look(arc["title"]))
        end_card_start = sentences[-1]["end"] + 0.35
        hooks, fact = stack_hooks(episode, shots), fact_card(episode, sentences)
        sounds = [("whoosh", hook["start"]) for hook in hooks[1:]] + ([("ping", fact["start"])] if fact else [])
        data = {
            "label": part_label(arc, part),
            "mood": arc["mood"],
            "duration": duration,
            "hooks": hooks,
            "fact": fact,
            "shots": shots,
            "groups": caption_groups(sentences),
            "end_card": {
                "start": end_card_start,
                "question": episode.get("question", ""),
                "big": "New mystery tomorrow" if last else f"Part {part + 1} tomorrow",
                "small": f"Follow @{posting.handle(channel) if channel else posting.DEFAULT_HANDLE}",
            },
        }
        frames = render_frames(data, fps, work)
        audio = mix_audio(voice_path, arc["mood"], shots, duration, end_card_start, work, sounds)
        encode_video(frames, audio, fps, duration, video)
        actual = check_video(video, fps)

    caption = post_caption(arc, part, episode)
    lengths = [shot["end"] - shot["start"] for shot in shots]
    write_json(video.with_suffix(".json"), {
        "caption": caption,
        "publish_at": publish_at.isoformat(),
        "is_aigc": "false",
        "voice": arc["voice"],
        "speed": round(speed, 3),
        "duration": round(actual, 2),
        "shots": len(shots),
        "shot_length_range": [round(min(lengths), 2), round(max(lengths), 2)],
        "sentences": [{key: s[key] for key in ("text", "start", "end")} for s in sentences],
    })
    run_ffmpeg(["-i", str(video), "-vf", "fps=1/3,scale=270:-1,tile=7x4", "-frames:v", "1", "-q:v", "3", str(video.with_suffix(".preview.jpg"))])

    if channel:
        posting.schedule(channel, video, caption, publish_at, part_label(arc, part))
    elif live:
        upload(video, caption, publish_at, arc, part, series)
    if live:
        print(f"Scheduled for {publish_at:%a %d %b %H:%M} London time")
    else:
        print(f"Dry run: would publish {publish_at:%a %d %b %H:%M} London time")

    # Only a finished episode moves the story on.
    arc["next_episode"] = part + 1
    arc["summaries"].append(episode["summary"])
    state["history"].append({
        "slot": slot["slot"],
        "series": series["name"],
        "arc_title": arc["title"],
        "arc_source": arc["source"],
        "part": part,
        "total_parts": arc["total_episodes"],
        "title": episode["title"],
        "voice": arc["voice"],
        "mood": arc["mood"],
        "duration": round(actual, 2),
        "publish_at": publish_at.isoformat(),
        "live": live,
    })
    state["history"] = state["history"][-400:]
    write_json(STATE_PATH, state)


def finishing(state, slots_wanted, live):
    """Slots above the daily number that still owe viewers the rest of a story: {slot: parts left}."""
    return {
        slot["slot"]: slot["arc"]["total_episodes"] - slot["arc"]["next_episode"] + 1
        for slot in state["slots"]
        if slot["slot"] > slots_wanted and slot["arc"] and (slot["arc"]["live"] or not live)
        and slot["arc"]["next_episode"] <= slot["arc"]["total_episodes"]
    }


def main():
    slots_wanted = env_int("DAILY_SLOTS", 1, 1, len(SERIES))
    fps = env_int("VIDEO_FPS", 30, 24, 60)
    live = posting.enabled() or bool(os.environ.get("SCHEDULER_UPLOAD_URL"))
    brief = read_json(BRIEF_PATH, None)
    if brief is None:
        raise RuntimeError("style_brief.json is missing; run research_trends.py first")

    state = load_state()
    left = finishing(state, slots_wanted, live)
    for slot in state["slots"]:
        slot["status"] = "active" if slot["slot"] <= slots_wanted or slot["slot"] in left else "paused"
    write_json(STATE_PATH, state)

    now = datetime.now(LONDON)
    today_at = [text.strip() for text in os.environ.get("TODAY_AT", "").split(",") if text.strip()]
    jobs = plan_posts(now, list(range(1, slots_wanted + 1)) + sorted(left), brief["posting_windows"], state["history"], today_at, left)
    if not live:  # a test makes one episode per story
        jobs = [job for number, job in enumerate(jobs) if job[0] not in {slot for slot, _ in jobs[:number]}]
    if not jobs:
        print(f"Every episode for the next {DAYS_AHEAD} days is already scheduled, or Buffer's queue is full")

    channel = None
    if posting.enabled():
        try:
            channel = posting.connect()
        except posting.PostingError as error:  # no point making a video that can't be posted
            log_error("posting", error)
            metrics = load_metrics()
            metrics["pipeline"].update(status="error", mode="live", next_publish=[], last_run=datetime.now(timezone.utc).isoformat(timespec="seconds"))
            write_json(METRICS_PATH, metrics)
            return 1

    failed = False
    stuck = set()
    for number, publish_at in jobs:
        if number in stuck:  # its next part can't go out before the one that failed
            continue
        try:
            make_episode(state["slots"][number - 1], SERIES[number - 1], state, brief, publish_at, live, fps, channel)
        except Exception as error:  # one story failing must not stop the others
            failed = True
            stuck.add(number)
            log_error(f"pipeline slot {number}", f"{type(error).__name__}: {error}")

    active = [slot["arc"] for slot in state["slots"] if slot["status"] == "active" and slot["arc"]]
    booked = [item["publish_at"] for item in state["history"] if item["live"]]
    ahead = [moment for moment in booked if datetime.fromisoformat(moment) > now] if live else [moment.isoformat() for _, moment in jobs]
    metrics = load_metrics()
    metrics["pipeline"] = {
        "status": "error" if failed else "ok",
        "mode": "live" if live else "dry_run",
        "last_run": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "next_publish": sorted(ahead, key=datetime.fromisoformat),
        "daily_slots": slots_wanted,
        "fps": fps,
        "episodes_ready": episodes_ready(state, live),
        "voice": active[0]["voice"] if active else None,
        "mood": active[0]["mood"] if active else None,
    }
    write_json(METRICS_PATH, metrics)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
