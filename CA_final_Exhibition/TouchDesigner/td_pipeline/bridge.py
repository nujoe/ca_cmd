"""Small local client for the existing MacTD bridge; no server changes."""

import json
from pathlib import Path
import sys
import time
import urllib.request

URL = "http://127.0.0.1:9980"


def request(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(URL + path, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)


def command(action, **payload):
    result = request("/command", {"action": action, "payload": payload})
    if not result.get("ok"):
        raise RuntimeError(result)
    job_id = result.get("job_id")
    if not job_id:
        return result
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        result = request("/jobs/" + job_id)
        if result.get("state") == "succeeded":
            return result["results"][-1]["result"]
        if result.get("state") in {"failed", "cancelled"}:
            raise RuntimeError(result)
        time.sleep(0.15)
    raise TimeoutError(f"Job {job_id} is still pending. Inspect /jobs/{job_id}; do not resubmit.")


if __name__ == "__main__":
    action, payload = sys.argv[1], json.loads(sys.argv[2])
    run_once = action == "run_dat_file"
    if action in {"set_dat_file", "run_dat_file"}:
        action = "set_dat_text"
        payload["text"] = Path(payload.pop("file")).read_text()
    result = command(action, **payload)
    if run_once:
        command("set_parameter", path=payload["path"], parameter="framestart", value=True)
        result = command("set_parameter", path=payload["path"], parameter="active", value=True)
    print(json.dumps(result,
                     ensure_ascii=False, indent=2))
