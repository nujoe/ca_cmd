import os
import json
import pytest
from pathlib import Path
from fastapi.testclient import TestClient

import sys
from pathlib import Path

# Add parent directory to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server

# Make sure we use an isolated temporary JSONL for testing
os.environ["TESTING"] = "true"

from server import app, JSONL_PATH


client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_teardown_jsonl(tmp_path, monkeypatch):
    global JSONL_PATH
    JSONL_PATH = tmp_path / "receipt_rows.jsonl"
    JSONL_PATH.touch()
    monkeypatch.setattr(server, "JSONL_PATH", JSONL_PATH)
    yield

def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["total_rows"] == 0

def test_post_receipt_row_success():
    payload = {
        "event_id": 1,
        "event": "receipt_row",
        "receipt_id": "receipt_20260803_001",
        "web_row_index": 0,
        "td_cycle": 1,
        "slot_range": [0, 1, 2],
        "created_at": "2026-08-03T14:30:00+09:00",
        "elements": [
            {"type": "text", "value": "A-01"},
            {"type": "bar", "value": 0.62},
            {"type": "marker", "value": 0.31}
        ],
        "source": {
            "glyph_count": 3,
            "rule_profile": "birth3_survival23"
        }
    }
    response = client.post("/api/receipt-rows", json=payload)
    assert response.status_code == 201
    assert response.json()["status"] == "created"

    # Verify receipt-rows endpoint returns the row
    res_get = client.get("/api/receipt-rows")
    assert res_get.status_code == 200
    rows = res_get.json()
    assert len(rows) == 1
    assert rows[0]["event_id"] == 1

def test_post_duplicate_event_id_conflict():
    payload = {
        "event_id": 1,
        "event": "receipt_row",
        "receipt_id": "receipt_20260803_001",
        "web_row_index": 0,
        "td_cycle": 1,
        "slot_range": [0, 1, 2],
        "created_at": "2026-08-03T14:30:00+09:00",
        "elements": [
            {"type": "text", "value": "A-01"},
            {"type": "bar", "value": 0.5},
            {"type": "marker", "value": 0.2}
        ],
        "source": {
            "glyph_count": 3,
            "rule_profile": "birth3_survival23"
        }
    }
    # First POST
    res1 = client.post("/api/receipt-rows", json=payload)
    assert res1.status_code == 201

    # Second POST (Duplicate)
    res2 = client.post("/api/receipt-rows", json=payload)
    assert res2.status_code == 409
    assert "Duplicate event_id" in res2.json()["detail"]

def test_post_invalid_element_type_unprocessable():
    payload = {
        "event_id": 2,
        "event": "receipt_row",
        "receipt_id": "receipt_20260803_001",
        "web_row_index": 1,
        "td_cycle": 1,
        "slot_range": [3, 4, 5],
        "created_at": "2026-08-03T14:35:00+09:00",
        "elements": [
            {"type": "invalid_type", "value": "test"}
        ],
        "source": {
            "glyph_count": 3,
            "rule_profile": "birth3_survival23"
        }
    }
    response = client.post("/api/receipt-rows", json=payload)
    assert response.status_code == 422

def test_post_invalid_slot_range_length():
    payload = {
        "event_id": 3,
        "event": "receipt_row",
        "receipt_id": "receipt_20260803_001",
        "web_row_index": 2,
        "td_cycle": 1,
        "slot_range": [0, 1],  # Only 2 slots instead of 3
        "created_at": "2026-08-03T14:40:00+09:00",
        "elements": [
            {"type": "text", "value": "A-01"},
            {"type": "bar", "value": 0.5},
            {"type": "marker", "value": 0.2}
        ],
        "source": {
            "glyph_count": 3,
            "rule_profile": "birth3_survival23"
        }
    }
    response = client.post("/api/receipt-rows", json=payload)
    assert response.status_code == 422
