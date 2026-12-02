"""HTTP bridge client for the TouchDesigner-side td-mcp Web Server DAT."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


DEFAULT_URL = "http://127.0.0.1:9980/td-mcp"


def _bridge_url() -> str:
    return os.environ.get("TD_MCP_URL", DEFAULT_URL)


def _timeout() -> float:
    raw = os.environ.get("TD_MCP_TIMEOUT", "5")
    try:
        return float(raw)
    except ValueError:
        return 5.0


@dataclass(frozen=True)
class TouchDesignerBridge:
    """Small JSON-over-HTTP client used by MCP tools.

    TouchDesigner's Python API only exists inside TouchDesigner. The external
    MCP process therefore sends tool calls to a Web Server DAT callback running
    inside TouchDesigner.
    """

    url: str = DEFAULT_URL
    timeout: float = 5.0

    @classmethod
    def from_env(cls) -> "TouchDesignerBridge":
        return cls(url=_bridge_url(), timeout=_timeout())

    def call(self, action: str, **args: Any) -> dict[str, Any]:
        started = time.perf_counter()

        def elapsed_ms() -> float:
            return round((time.perf_counter() - started) * 1000.0, 3)

        payload = json.dumps({"action": action, "args": args}).encode("utf-8")
        request = urllib.request.Request(
            self.url,
            data=payload,
            method="POST",
            headers={"Content-Type": "application/json"},
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            return {
                "ok": False,
                "error": "TouchDesigner bridge returned an HTTP error.",
                "status": exc.code,
                "detail": detail,
                "bridge_elapsed_ms": elapsed_ms(),
            }
        except urllib.error.URLError as exc:
            return {
                "ok": False,
                "error": (
                    "TouchDesigner bridge is not reachable. Make sure "
                    "TouchDesigner is running and the td-mcp Web Server DAT is active."
                ),
                "url": self.url,
                "detail": str(exc.reason),
                "bridge_elapsed_ms": elapsed_ms(),
            }
        except TimeoutError:
            return {
                "ok": False,
                "error": "TouchDesigner bridge request timed out.",
                "url": self.url,
                "timeout": self.timeout,
                "bridge_elapsed_ms": elapsed_ms(),
            }
        except Exception as exc:  # noqa: BLE001 - surface clear MCP result
            return {
                "ok": False,
                "error": "Unexpected error while calling TouchDesigner bridge.",
                "detail": f"{type(exc).__name__}: {exc}",
                "bridge_elapsed_ms": elapsed_ms(),
            }

        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            return {
                "ok": False,
                "error": "TouchDesigner bridge returned non-JSON data.",
                "body": body[:2000],
                "bridge_elapsed_ms": elapsed_ms(),
            }

        if not isinstance(parsed, dict):
            return {
                "ok": False,
                "error": "TouchDesigner bridge returned a non-object JSON payload.",
                "body": parsed,
                "bridge_elapsed_ms": elapsed_ms(),
            }
        parsed["bridge_elapsed_ms"] = elapsed_ms()
        if isinstance(parsed.get("elapsed_ms"), (int, float)):
            parsed["transport_overhead_ms"] = round(
                max(0.0, parsed["bridge_elapsed_ms"] - float(parsed["elapsed_ms"])),
                3,
            )
        return parsed
