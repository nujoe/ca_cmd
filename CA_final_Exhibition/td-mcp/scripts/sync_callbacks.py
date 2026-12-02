#!/usr/bin/env python3
"""Push the local TouchDesigner callback file into the active Text DAT."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from td_bridge import TouchDesignerBridge  # noqa: E402


def main() -> int:
    callbacks_path = os.environ.get("TD_MCP_CALLBACKS_PATH", "/project1/td_mcp_callbacks")
    source_path = ROOT / "touchdesigner" / "td_mcp_callbacks.py"
    bridge = TouchDesignerBridge.from_env()
    result = bridge.call(
        "set_glsl_code",
        path=callbacks_path,
        fragment_shader=source_path.read_text(),
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
