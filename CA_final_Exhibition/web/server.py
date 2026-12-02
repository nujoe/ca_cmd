import asyncio
import json
import os
from pathlib import Path
from typing import List, Union, Dict, Any
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
JSONL_PATH = DATA_DIR / "receipt_rows.jsonl"
EXPORTS_DIR = BASE_DIR / "exports"

DATA_DIR.mkdir(parents=True, exist_ok=True)
EXPORTS_DIR.mkdir(parents=True, exist_ok=True)

if not JSONL_PATH.exists():
    JSONL_PATH.touch()

app = FastAPI(title="TD Glyph Receipt Simulator")

# File & Broadcast Locks / State
file_lock = asyncio.Lock()
subscribers: List[asyncio.Queue] = []

# Allowed Element Types
ALLOWED_ELEMENT_TYPES = {"glyph", "text", "bar", "marker", "separator"}

class Element(BaseModel):
    type: str
    value: Union[str, float, int, None] = None
    model_config = ConfigDict(extra="allow")

    @field_validator("type")
    @classmethod
    def validate_type(cls, v: str) -> str:
        if v not in ALLOWED_ELEMENT_TYPES:
            raise ValueError(f"Unknown element type '{v}'. Allowed: {ALLOWED_ELEMENT_TYPES}")
        return v

class SourceInfo(BaseModel):
    glyph_count: int = 3
    rule_profile: str = "birth3_survival23"
    model_config = ConfigDict(extra="allow")

class ReceiptRowPayload(BaseModel):
    event_id: str
    event: str = "receipt_row"
    receipt_id: str
    web_row_index: int
    td_cycle: int
    slot_range: List[int] = Field(..., min_length=3, max_length=3)
    created_at: Union[str, float]
    elements: List[Element]
    source: SourceInfo
    model_config = ConfigDict(extra="allow")

    @model_validator(mode="before")
    @classmethod
    def normalize_td_payload(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        normalized = dict(value)
        normalized["event_id"] = str(normalized.get("event_id", ""))
        normalized["created_at"] = str(normalized.get("created_at", ""))

        slots = normalized.get("slot_range")
        if isinstance(slots, list) and len(slots) == 2:
            start = int(slots[0])
            normalized["slot_range"] = [start, (start + 1) % 45, (start + 2) % 45]

        elements = []
        for element in normalized.get("elements", []) or []:
            item = dict(element)
            if "type" not in item and "slot" in item:
                item["type"] = "glyph"
            if "value" not in item and "slot" in item:
                item["value"] = item["slot"]
            elements.append(item)
        normalized["elements"] = elements

        source = dict(normalized.get("source") or {})
        source.setdefault("glyph_count", 3)
        source.setdefault("rule_profile", "birth3_survival23")
        normalized["source"] = source
        return normalized

    @field_validator("slot_range")
    @classmethod
    def validate_slot_range(cls, v: List[int]) -> List[int]:
        if len(v) != 3:
            raise ValueError("slot_range must contain exactly 3 slots")
        return v

def read_all_rows() -> List[Dict[str, Any]]:
    rows = []
    if not JSONL_PATH.exists():
        return rows
    with open(JSONL_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return rows

@app.get("/health")
def health_check():
    rows = read_all_rows()
    return {
        "status": "ok",
        "total_rows": len(rows),
        "timestamp": datetime.now().isoformat()
    }

@app.get("/api/receipt-rows")
def get_receipt_rows():
    return read_all_rows()

@app.post("/api/receipt-rows", status_code=status.HTTP_201_CREATED)
async def post_receipt_row(payload: ReceiptRowPayload):
    row_data = payload.model_dump()
    async with file_lock:
        existing_rows = read_all_rows()
        duplicate = any(str(row.get("event_id")) == payload.event_id for row in existing_rows)
        if duplicate:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Duplicate receipt row: {payload.event_id}"
            )
        # The web archive is authoritative. TD may reset or reload its local
        # counter, but the browser history must remain append-only.
        next_index = max(
            (int(row.get("web_row_index", -1)) for row in existing_rows),
            default=-1,
        ) + 1
        row_data["web_row_index"] = next_index
        with open(JSONL_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(row_data, ensure_ascii=False) + "\n")

    # Broadcast to SSE subscribers
    dead_queues = []
    for q in subscribers:
        try:
            q.put_nowait(row_data)
        except asyncio.QueueFull:
            dead_queues.append(q)

    for q in dead_queues:
        if q in subscribers:
            subscribers.remove(q)

    return {"status": "created", "event_id": payload.event_id}

@app.get("/api/stream")
async def sse_stream(request: Request):
    q: asyncio.Queue = asyncio.Queue(maxsize=50)
    subscribers.append(q)

    async def event_generator():
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    # Wait for next payload or send keepalive
                    data = await asyncio.wait_for(q.get(), timeout=15.0)
                    event_id = data.get("event_id", "")
                    yield f"id: {event_id}\nevent: receipt_row\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    # Keepalive comment
                    yield ": keepalive\n\n"
        finally:
            if q in subscribers:
                subscribers.remove(q)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )

# Static file serving
@app.get("/")
def read_index():
    return FileResponse(BASE_DIR / "index.html")

@app.get("/style.css")
def read_style():
    return FileResponse(BASE_DIR / "style.css", media_type="text/css")

@app.get("/app.js")
def read_app_js():
    return FileResponse(BASE_DIR / "app.js", media_type="application/javascript")
