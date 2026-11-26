#!/usr/bin/env python3
"""Send and retrieve MeoW Agent replies with one HTTPS request per command."""

import argparse
import json
import os
import re
import sys
import uuid
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener


PUSH = "https://api.chuckfang.com"
MANAGE = "https://api.chuckfang.com:12500"
KEY = re.compile(r"mw_[A-Za-z0-9_-]{22}")
TASK = re.compile(r"[A-Za-z0-9_-]{1,128}")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


HTTP = build_opener(NoRedirect())


def post(url, key, body):
    request = Request(
        url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        response = HTTP.open(request, timeout=15)
    except HTTPError as error:
        response = error
    with response:
        raw = response.read(65537)
        data = None
        if len(raw) <= 65536 and raw:
            try:
                data = json.loads(raw)
            except (ValueError, UnicodeError):
                pass
        return response.code, response.headers, data if isinstance(data, dict) else {}


def result_for(action, status, headers, data):
    if status == 401:
        return {"result": "unauthorized", "status": status}, 1
    if status == 403 or (action == "notify" and data.get("status") == 403):
        return {"result": "forbidden", "status": 403}, 1
    if status == 429 or data.get("status") == 429:
        try:
            seconds = max(1, int(headers.get("Retry-After", "60")))
        except ValueError:
            seconds = 60
        return {"result": "rate_limited", "status": 429, "retryAfter": seconds}, 0

    if action == "notify" and status == 200 and data.get("data") is True:
        enabled = headers.get("X-MeoW-Reply-Enabled", "").lower() == "true"
        return {"result": "reply_enabled" if enabled else "ordinary", "status": status}, 0

    if action in ("pull", "close") and status == 410:
        return {"result": "closed", "status": status}, 0
    if status == 204 and action in ("pull", "close"):
        return {"result": "empty" if action == "pull" else "closed", "status": status}, 0
    if action == "pull" and status == 200:
        message_id, text, expires = data.get("messageId"), data.get("text"), data.get("expiresAt")
        if isinstance(message_id, str) and message_id and isinstance(text, str) and text and type(expires) is int:
            return {"result": "message", "messageId": message_id, "text": text, "expiresAt": expires}, 0
        return {"result": "unconfirmed", "status": status}, 1

    result = {"result": "error", "status": status}
    if type(data.get("status")) is int:
        result["businessStatus"] = data["status"]
    return result, 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action")
    commands.add_parser("new-task", help="generate a task ID without contacting MeoW")
    for action in ("notify", "pull", "close"):
        command = commands.add_parser(action)
        command.add_argument("--task-id", required=True)
        if action == "notify":
            command.add_argument("--title", required=True)
            command.add_argument("--message", required=True)
            command.add_argument("--category", default="Agent通知", help="MeoW category (default: %(default)s)")
    options = parser.parse_args()
    if not options.action:
        parser.error("select new-task, notify, pull, or close")
    if options.action == "new-task":
        print(str(uuid.uuid4()))
        return 0

    key = os.environ.get("MEOW_AGENT_API_KEY", "")
    nickname = os.environ.get("MEOW_AGENT_NICKNAME", "")
    if not KEY.fullmatch(key):
        parser.error("set MEOW_AGENT_API_KEY to the API key from MeoW")
    if not nickname.strip() or len(nickname) > 128 or any(ord(c) < 32 or 127 <= ord(c) < 160 for c in nickname):
        parser.error("set MEOW_AGENT_NICKNAME to the exact MeoW nickname")
    if not TASK.fullmatch(options.task_id):
        parser.error("task ID must be 1–128 ASCII letters, digits, underscores or hyphens")

    body = {"taskId": options.task_id}
    if options.action == "notify":
        if not options.title.strip() or not options.message.strip():
            parser.error("notification title and message must have content")
        url = PUSH + "/" + quote(nickname, safe="")
        body.update(title=options.title, msg=options.message, category=options.category)
    else:
        path = "/agent/replies/pull" if options.action == "pull" else "/agent/tasks/close"
        url = MANAGE + path
        body["nickname"] = nickname
    try:
        result, exit_code = result_for(options.action, *post(url, key, body))
    except (OSError, HTTPException):
        result, exit_code = {"result": "unconfirmed"}, 1
    print(json.dumps(result, ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
