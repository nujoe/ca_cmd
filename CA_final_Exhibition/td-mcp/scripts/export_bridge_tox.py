#!/usr/bin/env python3
"""Create/export a reusable td-mcp TouchDesigner bridge component."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from td_bridge import TouchDesignerBridge  # noqa: E402


def main() -> int:
    tox_path = ROOT / "touchdesigner" / "td_mcp_bridge.tox"
    bridge = TouchDesignerBridge.from_env()
    result = bridge.call(
        "create_bridge_component",
        parent="/project1",
        name="td_mcp_bridge",
        port=9980,
        tox_path=str(tox_path),
        start_active=False,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
