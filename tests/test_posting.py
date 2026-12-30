"""Checks posting.py against a stand-in for Buffer. Nothing here contacts Buffer or TikTok."""

import base64
import json
import os
import sys
import tempfile
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import posting

CHANNEL = {
    "id": "ch1", "organizationId": "org1", "name": "gloamshire", "displayName": "Gloamshire", "service": "tiktok",
    "externalLink": "https://www.tiktok.com/@Gloamshire.UK", "isDisconnected": False, "isLocked": False, "isQueuePaused": False,
}
state = {}


def reset(**changes):
    state.clear()
    state.update({"channels": [dict(CHANNEL)], "posts": [], "created": [], "uploads": [], "fail_uploads": 0, "refuse": None, "status": 200}, **changes)


class Buffer(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.headers["Authorization"] != "Bearer test-key":
            return self.reply(401, {})
        if state["status"] != 200:
            return self.reply(state["status"], {})
        if self.path == "/uploads":
            if state["fail_uploads"]:
                state["fail_uploads"] -= 1
                return self.reply(503, {})
            state["uploads"].append((dict(self.headers), body))
            return self.reply(201, {"id": "asset1", "status": "ready"})
        request = json.loads(body)
        values = request["variables"].get("input", {})
        if "account" in request["query"]:
            data = {"account": {"organizations": [{"id": "org1"}]}}
        elif "createPost" in request["query"]:
            if state["refuse"]:
                data = {"createPost": {"__typename": "InvalidInputError", "message": state["refuse"]}}
            else:
                state["created"].append(values)
                state["posts"].append({"id": "p1", "text": values["text"], "status": "scheduled", "dueAt": values["dueAt"], "error": None})
                data = {"createPost": {"__typename": "PostActionSuccess", "post": {"id": "p1", "status": "scheduled", "dueAt": values["dueAt"]}}}
        elif "posts(" in request["query"]:
            data = {"posts": {"edges": [{"node": p} for p in state["posts"] if p["status"] in values["filter"]["status"]]}}
        else:
            data = {"channels": state["channels"]}
        self.reply(200, {"data": data})

    def reply(self, code, data):
        payload = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_):
        pass


def refused(action, words):
    try:
        action()
    except posting.PostingError as error:
        assert words in str(error), f"expected '{words}' in: {error}"
    else:
        raise AssertionError(f"expected an error mentioning '{words}'")


def main():
    server = HTTPServer(("127.0.0.1", 0), Buffer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    posting.API_URL, posting.UPLOAD_URL = base, f"{base}/uploads"
    posting.time.sleep = lambda _: None
    logged = []
    posting.log_error = lambda stage, message: logged.append(str(message))
    os.environ["BUFFER_API_KEY"] = "test-key"
    os.environ.pop("TIKTOK_CHANNEL", None)

    label = "The Eleventh Lamp, part 1 of 4"
    caption = f"Ten lamps. {label}. Original fiction."
    summer = datetime(2027, 7, 1, 19, 4, tzinfo=ZoneInfo("Europe/London"))

    with tempfile.TemporaryDirectory() as folder:
        video = Path(folder) / "part-1.mp4"
        video.write_bytes(os.urandom(300_000))

        # A normal day, with one dropped upload on the way.
        reset(fail_uploads=1)
        channel = posting.connect()
        assert posting.handle(channel) == "gloamshire.uk"
        posting.schedule(channel, video, caption, summer, label)
        headers, sent = state["uploads"][0]
        assert sent == video.read_bytes(), "the whole file must arrive after a retry"
        metadata = dict(pair.split(" ") for pair in headers["Upload-Metadata"].split(","))
        assert base64.b64decode(metadata["filename"]) == b"part-1.mp4"
        assert base64.b64decode(metadata["organizationId"]) == b"org1"
        post = state["created"][0]
        assert post["dueAt"] == "2027-07-01T18:04:00.000Z", "summer time must be converted to UTC"
        assert post["metadata"]["tiktok"]["isAiGenerated"] is False
        assert (post["schedulingType"], post["mode"], post["text"]) == ("automatic", "customScheduled", caption)
        assert post["assets"] == [{"video": {"id": "asset1"}}]

        # The same part again, and a different part.
        posting.schedule(channel, video, caption, summer, label)
        assert len(state["created"]) == 1, "the same part must not be posted twice"
        posting.schedule(channel, video, caption.replace("part 1", "part 2"), summer, label.replace("part 1", "part 2"))
        assert len(state["created"]) == 2

        # Things that must stop the post and say why.
        reset(refuse="Too many posts")
        refused(lambda: posting.schedule(channel, video, caption, summer, label), "Too many posts")
        reset()
        posting.MAX_UPLOAD_BYTES = 1000
        refused(lambda: posting.upload(channel, video), "Buffer takes up to")

    reset(channels=[])
    refused(posting.connect, "No TikTok channel")
    reset(channels=[dict(CHANNEL), dict(CHANNEL, id="ch2", externalLink="https://www.tiktok.com/@other", name="other", displayName="Other")])
    refused(posting.connect, "more than one")
    os.environ["TIKTOK_CHANNEL"] = "@Other"
    assert posting.connect()["id"] == "ch2"
    del os.environ["TIKTOK_CHANNEL"]
    reset(channels=[dict(CHANNEL, isDisconnected=True)])
    refused(posting.connect, "reconnect")
    reset(status=403)
    refused(posting.connect, "permission")
    os.environ["BUFFER_API_KEY"] = "wrong"
    reset()
    refused(posting.connect, "rejected the API key")
    os.environ["BUFFER_API_KEY"] = "test-key"

    # The daily check reports a post TikTok turned down.
    reset(posts=[{"id": "p", "text": "Part 1", "status": "error", "dueAt": None, "error": {"message": "Video rejected"}}])
    assert posting.main() == 1 and "Video rejected" in logged[-1]
    reset()
    assert posting.main() == 0
    server.shutdown()
    print("posting checks passed")


if __name__ == "__main__":
    main()
