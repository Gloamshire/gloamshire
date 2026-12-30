"""Shared helpers: JSON files, Claude calls, spend tracking and the error log."""

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
METRICS_PATH = ROOT / "metrics.json"

MODEL = os.environ.get("CLAUDE_MODEL") or "claude-opus-5-6"
# US dollars per million tokens (input, output). Used for the dashboard estimate only.
PRICES = {
    "claude-opus-5-6": (4.00, 20.00),
    "claude-sonnet-5-6": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}
WEB_SEARCH_USD = 0.01
USD_TO_GBP = float(os.environ.get("USD_TO_GBP") or 0.76)

# Accepts ```json fences with or without a language tag.
FENCE_PATTERN = re.compile(r"^\s*```[a-zA-Z0-9_-]*\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL)


def episode_label(title, part, total):
    """How a caption, the dashboard and the checks name one video."""
    return f"{title}, the whole story" if total == 1 else f"{title}, part {part} of {total}"


def read_json(path, default):
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data):
    """Write through a temporary file, so a crash can't leave half a file."""
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def load_metrics():
    metrics = read_json(METRICS_PATH, {})
    metrics.setdefault("version", 1)
    metrics.setdefault("snapshots", [])
    metrics.setdefault("api_spend", [])
    metrics.setdefault("errors", [])
    metrics.setdefault("rewards", [])
    metrics.setdefault("pipeline", {"status": "never_run", "last_run": None})
    return metrics


def redact(message):
    """Remove anything that looks like a credential before it is stored or printed."""
    text = str(message)
    for name in ("ANTHROPIC_API_KEY", "BUFFER_API_KEY", "SCHEDULER_API_KEY", "SCHEDULER_UPLOAD_URL", "TIKTOK_ACCESS_TOKEN"):
        secret = os.environ.get(name)
        if secret:
            text = text.replace(secret, f"[{name}]")
    text = re.sub(r"sk-ant-[A-Za-z0-9_-]+", "[redacted key]", text)
    text = re.sub(r"https?://\S+", "[url]", text)
    return re.sub(r"\s+", " ", text)[:300]


def log_error(stage, message):
    metrics = load_metrics()
    entry = {
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "stage": stage,
        "message": redact(message),
    }
    metrics["errors"] = (metrics["errors"] + [entry])[-20:]
    write_json(METRICS_PATH, metrics)
    print(f"[{stage}] {entry['message']}")


def strip_fences(text):
    match = FENCE_PATTERN.match(text)
    return (match.group(1) if match else text).strip()


def parse_json_reply(text):
    """Strip markdown fences, then parse. Tolerates a sentence before or after the object."""
    cleaned = strip_fences(text)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        fenced = re.search(r"```[a-zA-Z0-9_-]*\s*\n(.*?)```", text, re.DOTALL)
        candidate = fenced.group(1) if fenced else cleaned
        start, end = candidate.find("{"), candidate.rfind("}")
        if start < 0 or end <= start:
            raise
        return json.loads(candidate[start : end + 1])


def extract_text(response):
    if response.stop_reason != "end_turn":
        raise ValueError(f"Claude stopped early: {response.stop_reason}")
    return "".join(block.text for block in response.content if block.type == "text")


def request_claude(messages, system=None, schema=None, effort="medium", tools=None):
    """One Messages API call. The SDK retries network faults and rate limits itself.

    If the main model's safety filter declines, `fallbacks` lets the API retry on
    another Claude model inside the same request.
    """
    import anthropic

    output_config = {"effort": effort}
    if schema:
        output_config["format"] = {"type": "json_schema", "schema": schema}
    options = {
        "model": MODEL,
        "max_tokens": 16000,
        "messages": messages,
        "output_config": output_config,
        "betas": ["server-side-fallback-2026-07-01"],
        "fallbacks": "default",
    }
    if system:
        options["system"] = system
    if tools:
        options["tools"] = tools
    return anthropic.Anthropic().beta.messages.create(**options)


def add_api_spend(response, purpose):
    usage = response.usage
    input_price, output_price = PRICES.get(MODEL, PRICES["claude-opus-5-6"])
    input_tokens = (
        usage.input_tokens
        + (usage.cache_creation_input_tokens or 0)
        + (usage.cache_read_input_tokens or 0)
    )
    usd = (input_tokens * input_price + usage.output_tokens * output_price) / 1_000_000
    server_tools = getattr(usage, "server_tool_use", None)
    if server_tools:
        usd += (getattr(server_tools, "web_search_requests", 0) or 0) * WEB_SEARCH_USD

    metrics = load_metrics()
    metrics["api_spend"].append(
        {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "purpose": purpose,
            "input_tokens": input_tokens,
            "output_tokens": usage.output_tokens,
            "usd": round(usd, 5),
            "gbp": round(usd * USD_TO_GBP, 5),
        }
    )
    metrics["api_spend"] = metrics["api_spend"][-1000:]
    write_json(METRICS_PATH, metrics)


if __name__ == "__main__":
    # Small self-check, run by the workflow before anything expensive.
    samples = ['{"a": 1}', '```json\n{"a": 1}\n```', '```\n{"a": 1}\n```', 'Here:\n```json\n{"a": 1}\n```\nDone']
    for sample in samples:
        assert parse_json_reply(sample) == {"a": 1}, sample
    print("common.py self-check passed")
