"""Schedule finished episodes on TikTok through Buffer's free plan.

Settings (environment variables):
  BUFFER_API_KEY   key from Buffer's Settings > API page; unset = nothing is posted
  TIKTOK_CHANNEL   only needed when the Buffer account has more than one TikTok channel

Run on its own it checks the connection and yesterday's post:
  python posting.py
"""

import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from common import log_error

API_URL = "https://api.buffer.com"
UPLOAD_URL = "https://uploads.buffer.com/uploads"
MAX_UPLOAD_BYTES = 100_000_000  # Buffer's limit for a file sent in one request
DEFAULT_HANDLE = "gloamshire"

ORGANIZATIONS = "query Organizations { account { organizations { id } } }"

CHANNELS = """query Channels($input: ChannelsInput!) {
  channels(input: $input) {
    id organizationId name displayName service externalLink isDisconnected isLocked isQueuePaused
  }
}"""

POSTS = """query Posts($input: PostsInput!) {
  posts(first: 50, input: $input) {
    edges { node { id text status dueAt error { message } } }
  }
}"""

RESULTS = """query Results($input: PostsInput!) {
  posts(first: 50, input: $input) {
    edges { node { id text sentAt metricsUpdatedAt metrics { type value } } }
  }
}"""

CREATE_POST = """mutation CreatePost($input: CreatePostInput!) {
  createPost(input: $input) {
    __typename
    ... on PostActionSuccess { post { id status dueAt } }
    ... on MutationError { message }
  }
}"""


PUBLISH_NOW = """mutation PublishNow($input: PublishPostNowInput!) {
  publishPostNow(input: $input) {
    __typename
    ... on PostActionSuccess { post { id status } }
    ... on MutationError { message }
  }
}"""

COMMENTS = """query Comments($input: EngagementInboxByChannelIdsInput!) {
  engagementInboxByChannelIds(first: 50, input: $input) {
    edges { node { id text status isOwnEngagement publishedAt ... on Comment { postId isHidden isDeleted } } }
  }
}"""

REPLY = """mutation Reply($input: ReplyToEngagementInput!) {
  replyToEngagement(input: $input) {
    __typename
    ... on MutationError { message }
  }
}"""


class PostingError(RuntimeError):
    pass


def enabled():
    return bool(os.environ.get("BUFFER_API_KEY"))


def send(url, body, headers, attempts=3):
    """POST and return parsed JSON. `body` is called for each try, so a file is read from the start again."""
    for attempt in range(1, attempts + 1):
        try:
            request = urllib.request.Request(url, data=body(), method="POST", headers={
                "Authorization": f"Bearer {os.environ['BUFFER_API_KEY']}",
                "User-Agent": "episode-scheduler/1.0",
                **headers,
            })
            with urllib.request.urlopen(request, timeout=300) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as error:
            if error.code == 401:
                raise PostingError("Buffer rejected the API key. Make a new one and save it as BUFFER_API_KEY") from None
            if error.code == 403:
                raise PostingError("The Buffer key is missing a permission. Make a new key with every permission ticked") from None
            problem = f"Buffer replied with HTTP {error.code}"
            if error.code != 429 and error.code < 500:
                raise PostingError(f"{problem}: {error.read(300).decode('utf-8', 'replace')}") from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            problem = f"Buffer could not be reached: {error}"
        if attempt == attempts:
            raise PostingError(problem)
        time.sleep(5 * attempt)


def ask(query, variables=None, attempts=3):
    payload = json.dumps({"query": query, "variables": variables or {}}).encode()
    reply = send(API_URL, lambda: payload, {"Content-Type": "application/json"}, attempts)
    if reply.get("errors"):
        raise PostingError("Buffer said: " + "; ".join(error["message"] for error in reply["errors"]))
    return reply["data"]


def connect():
    """Return the TikTok channel to post to, or explain what is stopping it."""
    channels = [
        channel
        for organization in ask(ORGANIZATIONS)["account"]["organizations"]
        for channel in ask(CHANNELS, {"input": {"organizationId": organization["id"]}})["channels"]
        if channel["service"] == "tiktok"
    ]
    wanted = os.environ.get("TIKTOK_CHANNEL", "").strip().lstrip("@").lower()
    if wanted:
        channels = [c for c in channels if wanted in (handle(c), c["name"].lower(), (c["displayName"] or "").lower())]
    if not channels:
        raise PostingError("No TikTok channel is connected in Buffer")
    if len(channels) > 1:
        raise PostingError("Buffer has more than one TikTok channel. Set the TIKTOK_CHANNEL variable to the username to use")
    channel = channels[0]
    if channel["isDisconnected"]:
        raise PostingError("TikTok is disconnected in Buffer. Open Buffer and reconnect it")
    if channel["isLocked"]:
        raise PostingError("The TikTok channel is locked in Buffer")
    if channel["isQueuePaused"]:
        raise PostingError("The TikTok queue is paused in Buffer. Resume it to post")
    return channel


def handle(channel):
    """The TikTok username, for the end card."""
    match = re.search(r"tiktok\.com/@([\w.]+)", channel.get("externalLink") or "")
    return match.group(1).lower() if match else DEFAULT_HANDLE


def posts(channel, statuses, **filters):
    found = ask(POSTS, {"input": {
        "organizationId": channel["organizationId"],
        "filter": {"channelIds": [channel["id"]], "status": statuses, **filters},
    }})["posts"]["edges"]
    return [edge["node"] for edge in found or []]


def utc(moment):
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def already_posted(channel, label):
    """True when this part is scheduled or sent, so running a build again never posts it twice."""
    since = utc(datetime.now(timezone.utc) - timedelta(days=4))  # Buffer lists 50 posts at a time
    return any(label in post["text"] for post in posts(channel, ["scheduled", "sending", "sent"], createdAt={"start": since}))


def upload(channel, video):
    size = video.stat().st_size
    if size > MAX_UPLOAD_BYTES:
        raise PostingError(f"The video is {size / 1e6:.0f} MB; Buffer takes up to {MAX_UPLOAD_BYTES / 1e6:.0f} MB")
    encoded = lambda text: base64.b64encode(text.encode()).decode()
    asset = send(UPLOAD_URL, lambda: open(video, "rb"), {
        "Tus-Resumable": "1.0.0",
        "Content-Type": "application/offset+octet-stream",
        "Content-Length": str(size),
        "Upload-Length": str(size),
        "Upload-Metadata": f"filename {encoded(video.name)},organizationId {encoded(channel['organizationId'])}",
    })
    if asset.get("status") != "ready":
        raise PostingError(f"Buffer could not read the video (status: {asset.get('status')})")
    return asset["id"]


def schedule(channel, video, caption, publish_at, label):
    """Upload the video and schedule it. TikTok's AI-generated setting is optional for cartoon pictures with a generic computer voice, and the owner wants it off. Realistic pictures or a real person's voice would need it on. `label` is the caption text that names this part."""
    if already_posted(channel, label):
        print(f"{label} is already in Buffer, so it was not added again")
        return
    asset_id = upload(channel, video)
    # One attempt only: repeating this after a lost reply could post the episode twice.
    result = ask(CREATE_POST, {"input": {
        "channelId": channel["id"],
        "text": caption,
        "schedulingType": "automatic",
        "mode": "customScheduled",
        "dueAt": utc(publish_at),
        "needsApproval": False,
        "aiAssisted": True,
        "assets": [{"video": {"id": asset_id}}],
        "metadata": {"tiktok": {"isAiGenerated": False}},
    }}, attempts=1)["createPost"]
    if result["__typename"] != "PostActionSuccess":
        raise PostingError(f"Buffer did not accept the post: {result.get('message', result['__typename'])}")
    if result["post"]["status"] != "scheduled":
        raise PostingError(f"Buffer saved the post as {result['post']['status']}, not scheduled")


def failed_posts(channel):
    """Posts that should have gone out in the last day and didn't."""
    now = datetime.now(timezone.utc)
    return posts(channel, ["error"], dueAt={"start": utc(now - timedelta(hours=26)), "end": utc(now)})


def results(channel, days=6):
    """Sent posts of the last days that TikTok has figures for. Buffer updates the figures once a day."""
    since = utc(datetime.now(timezone.utc) - timedelta(days=days))
    edges = ask(RESULTS, {"input": {
        "organizationId": channel["organizationId"],
        "filter": {"channelIds": [channel["id"]], "status": ["sent"], "dueAt": {"start": since}},
    }})["posts"]["edges"]
    return [
        {**edge["node"], "metrics": {metric["type"]: metric["value"] for metric in edge["node"]["metrics"]}}
        for edge in edges or [] if edge["node"]["metrics"] and edge["node"]["metricsUpdatedAt"]
    ]


def publish_now(post_id):
    """Send a post again after TikTok turned it down."""
    # One attempt only, for the same reason as in schedule().
    result = ask(PUBLISH_NOW, {"input": {"id": post_id}}, attempts=1)["publishPostNow"]
    if result["__typename"] != "PostActionSuccess":
        raise PostingError(f"Buffer did not resend the post: {result.get('message', result['__typename'])}")


def open_comments(channel):
    """Viewers' comments that nobody has answered, newest first."""
    edges = ask(COMMENTS, {"input": {
        "organizationId": channel["organizationId"],
        "channelIds": [channel["id"]],
        "engagementType": "comment",
    }})["engagementInboxByChannelIds"]["edges"]
    return [
        edge["node"] for edge in edges or []
        if edge["node"]["status"] == "unreplied" and (edge["node"]["text"] or "").strip()
        and not any(edge["node"].get(key) for key in ("isOwnEngagement", "isHidden", "isDeleted"))
    ]


def reply(comment_id, text):
    # One attempt only: repeating this after a lost answer could post the reply twice.
    result = ask(REPLY, {"input": {"engagementId": comment_id, "engagementType": "comment", "text": text}}, attempts=1)["replyToEngagement"]
    if result["__typename"] != "ReplyToEngagementSuccess":
        raise PostingError(f"Buffer did not send the reply: {result.get('message', result['__typename'])}")


def main():
    if not enabled():
        print("Posting is off: BUFFER_API_KEY isn't set")
        return 0
    try:
        channel = connect()
        failures = failed_posts(channel)
        waiting = posts(channel, ["scheduled"])
    except PostingError as error:
        log_error("posting", error)
        return 1
    print(f"Connected to TikTok @{handle(channel)} through Buffer. Scheduled posts: {len(waiting)}")
    for post in failures:
        reason = (post["error"] or {}).get("message") or "no reason given"
        log_error("posting", f"TikTok did not publish '{post['text'][:60]}': {reason}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
