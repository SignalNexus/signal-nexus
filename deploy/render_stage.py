"""Deploy or roll back the Render sender. Does not apply trading configuration."""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

hook = os.environ["RENDER_DEPLOY_HOOK"]
token = os.environ["RENDER_API_KEY"]
health_url = os.environ["RENDER_HEALTH_URL"]
state = Path(os.environ["RUNNER_TEMP"]) / "render-previous-deploy-id"
def identity_markers():
    config_sha_file = os.environ.get("CONFIG_SHA_FILE", "").strip()
    if config_sha_file:
        return [
            line.strip()
            for line in Path(config_sha_file).read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    core_sha = os.environ.get("CORE_SHA", "").strip()
    if core_sha:
        return [core_sha]
    raise SystemExit("render identity markers are missing")


markers = identity_markers()

def request(method, url, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode()
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            payload = {"message": "unreadable response"}
        return exc.code, payload

def service_id():
    path = urllib.parse.urlparse(hook).path
    name = path.rstrip("/").split("/")[-1]
    if not name.startswith("srv-"):
        raise SystemExit("deploy hook does not name a service")
    return name

def rows(payload):
    if isinstance(payload, dict):
        payload = payload.get("deploys", [payload])
    found = []
    for item in payload:
        if isinstance(item, dict):
            found.append(item.get("deploy", item))
    return found

def live_deploy(sid):
    status, payload = request("GET", f"https://api.render.com/v1/services/{sid}/deploys?limit=20")
    if status != 200:
        raise SystemExit(f"list deploys returned HTTP {status}")
    for deploy in rows(payload):
        if deploy.get("status") == "live":
            return deploy
    raise SystemExit("no live deploy")

def health():
    for _ in range(36):
        try:
            with urllib.request.urlopen(health_url, timeout=30) as resp:
                body = resp.read().decode()
        except Exception:
            body = ""
        if '"status":"ok"' in body.replace(" ", ""):
            print('render health {"status":"ok"}')
            return True
        time.sleep(10)
    print("render health failed")
    return False

def wait_deploy(sid, deploy_id, limit):
    deadline = time.time() + limit
    pending = {"created", "queued", "build_in_progress", "update_in_progress", "pre_deploy_in_progress"}
    while time.time() < deadline:
        status, payload = request("GET", f"https://api.render.com/v1/services/{sid}/deploys/{deploy_id}")
        deploy = payload.get("deploy", payload) if isinstance(payload, dict) else {}
        current = deploy.get("status", "")
        if status == 200 and current == "live":
            return deploy
        if status == 200 and current not in pending:
            print(f"render deploy {deploy_id} {current}")
            return None
        time.sleep(15)
    print(f"render deploy {deploy_id} timed out")
    return None

def build_has_sha(sid, owner, started):
    for direction in ("forward", "backward"):
        params = [
            ("ownerId", owner),
            ("resource", sid),
            ("type", "build"),
            ("limit", "100"),
            ("direction", direction),
        ]
        if started:
            params.append(("startTime", started))
        collected = ""
        for _ in range(10):
            status, payload = request("GET", "https://api.render.com/v1/logs?" + urllib.parse.urlencode(params))
            if status != 200 or not isinstance(payload, dict):
                break
            collected += json.dumps(payload)
            if all(line in collected for line in markers):
                for line in markers:
                    print(line)
                return True
            if not payload.get("hasMore"):
                break
            start = payload.get("nextStartTime")
            end = payload.get("nextEndTime")
            if not start or not end:
                break
            params = [item for item in params if item[0] not in {"startTime", "endTime"}]
            params.append(("startTime", start))
            params.append(("endTime", end))
    print("render build log returned no matching sha256")
    return False

def rollback():
    previous = state.read_text(encoding="utf-8").strip()
    sid = service_id()
    print(f"render rollback target {previous}")
    status, payload = request(
        "POST",
        f"https://api.render.com/v1/services/{sid}/rollback",
        {"deployId": previous},
    )
    if status not in {200, 201, 202}:
        print(f"render rollback returned HTTP {status}")
        return False
    deploy = payload.get("deploy", payload) if isinstance(payload, dict) else {}
    deploy_id = deploy.get("id") or previous
    finished = wait_deploy(sid, deploy_id, 900)
    if finished is None:
        return False
    print(f"render rollback {deploy_id} live")
    return health()

def deploy():
    sid = service_id()
    status, service = request("GET", f"https://api.render.com/v1/services/{sid}")
    if status != 200:
        raise SystemExit(f"read service returned HTTP {status}")
    previous = live_deploy(sid)
    state.write_text(previous["id"] + "\n", encoding="utf-8")
    print(f"render rollback target {previous['id']}")
    try:
        hook_req = urllib.request.Request(hook, data=b"", method="POST")
        with urllib.request.urlopen(hook_req, timeout=60) as resp:
            code = resp.status
            raw = resp.read().decode()
    except urllib.error.HTTPError as exc:
        code = exc.code
        raw = exc.read().decode()
    if code not in {200, 202}:
        print(f"deploy hook returned HTTP {code}")
        return False
    deploy_id = ""
    try:
        body = json.loads(raw) if raw else {}
        nested = body.get("deploy", body) if isinstance(body, dict) else {}
        deploy_id = nested.get("id", "") if isinstance(nested, dict) else ""
    except json.JSONDecodeError:
        deploy_id = ""
    deadline = time.time() + 90
    while not deploy_id and time.time() < deadline:
        status, payload = request("GET", f"https://api.render.com/v1/services/{sid}/deploys?limit=5")
        if status == 200:
            for item in rows(payload):
                if item.get("id") != previous["id"] and item.get("trigger") == "deploy_hook":
                    deploy_id = item["id"]
                    break
        if not deploy_id:
            time.sleep(5)
    if not deploy_id:
        print("deploy hook did not start a deploy")
        return False
    finished = wait_deploy(sid, deploy_id, 1080)
    if finished is None:
        return False
    started = finished.get("createdAt") or previous.get("createdAt")
    if not build_has_sha(sid, service.get("ownerId", ""), started):
        print("render build log sha256 mismatch")
        rollback()
        return False
    if not health():
        rollback()
        return False
    print(f"render deploy {deploy_id} live")
    return True

mode = os.environ.get("RENDER_STAGE_MODE", "deploy")
if mode == "rollback":
    raise SystemExit(0 if rollback() else 1)
raise SystemExit(0 if deploy() else 1)
