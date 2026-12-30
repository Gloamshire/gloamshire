"""Checks that the requests in posting.py still match Buffer's published schema. Needs graphql-core, not a key."""

import json
import sys
import urllib.request
from pathlib import Path

from graphql import build_client_schema, get_introspection_query, parse, validate
from graphql.utilities import coerce_input_value

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import posting

payload = json.dumps({"query": get_introspection_query()}).encode()
request = urllib.request.Request(posting.API_URL, data=payload, headers={"Content-Type": "application/json", "User-Agent": "episode-scheduler/1.0"})
with urllib.request.urlopen(request, timeout=60) as reply:
    schema = build_client_schema(json.load(reply)["data"])

REQUESTS = ("ORGANIZATIONS", "CHANNELS", "POSTS", "RESULTS", "CREATE_POST", "PUBLISH_NOW", "COMMENTS", "REPLY")
problems = []
for name in REQUESTS:
    problems += [f"{name}: {error.message}" for error in validate(schema, parse(getattr(posting, name)))]

# Catch the values posting.py sends, then check them against the input types too.
sent = []
answers = {
    posting.POSTS: {"posts": {"edges": []}},
    posting.RESULTS: {"posts": {"edges": []}},
    posting.CREATE_POST: {"createPost": {"__typename": "PostActionSuccess", "post": {"status": "scheduled"}}},
    posting.PUBLISH_NOW: {"publishPostNow": {"__typename": "PostActionSuccess"}},
    posting.COMMENTS: {"engagementInboxByChannelIds": {"edges": []}},
    posting.REPLY: {"replyToEngagement": {"__typename": "ReplyToEngagementSuccess"}},
}
posting.ask = lambda query, variables=None, attempts=3: sent.append((query, variables)) or answers[query]
posting.upload = lambda channel, video: "asset1"
channel = {"id": "ch1", "organizationId": "org1"}
posting.schedule(channel, None, "caption", posting.datetime.now(posting.timezone.utc), "label")
posting.failed_posts(channel)
posting.results(channel)
posting.publish_now("post1")
posting.open_comments(channel)
posting.reply("comment1", "Thank you.")
sent.append((posting.CHANNELS, {"input": {"organizationId": "org1"}}))
types = {posting.POSTS: "PostsInput", posting.RESULTS: "PostsInput", posting.CREATE_POST: "CreatePostInput", posting.CHANNELS: "ChannelsInput",
         posting.PUBLISH_NOW: "PublishPostNowInput", posting.COMMENTS: "EngagementInboxByChannelIdsInput",
         posting.REPLY: "ReplyToEngagementInput"}
for query, variables in sent:
    kind = types[query]
    coerce_input_value(variables["input"], schema.type_map[kind],
                       lambda path, value, error, kind=kind: problems.append(f"{kind} {path}: {error.message}"))

if problems:
    sys.exit("Buffer's schema no longer matches posting.py:\n" + "\n".join(problems))
print(f"Buffer schema matches: {len(REQUESTS)} requests and {len(sent)} sets of values checked")
