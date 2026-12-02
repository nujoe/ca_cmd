#!/usr/bin/env python3
"""Check that the TouchDesigner td-mcp bridge is reachable."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from td_bridge import TouchDesignerBridge  # noqa: E402


def main() -> int:
    bridge = TouchDesignerBridge.from_env()
    print(f"Bridge URL: {bridge.url}")
    status = bridge.call("healthcheck", parent="/project1")
    print(json.dumps(status, indent=2, ensure_ascii=False))
    if not status.get("ok"):
        return 1

    snapshot = bridge.call(
        "get_network_snapshot",
        parent="/project1",
        depth=1,
        mode="compact",
        include_parameters=False,
        limit=80,
    )
    print(json.dumps(snapshot, indent=2, ensure_ascii=False))
    return 0 if snapshot.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
