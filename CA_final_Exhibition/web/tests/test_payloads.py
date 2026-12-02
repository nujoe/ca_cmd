#!/usr/bin/env python3
import json
import time
import urllib.request
import urllib.error
from datetime import datetime

SERVER_URL = "http://127.0.0.1:8000/api/receipt-rows"

def send_mock_row(event_id, web_row_index, td_cycle, slot_range, elements):
    payload = {
        "event_id": event_id,
        "event": "receipt_row",
        "receipt_id": f"receipt_{datetime.now().strftime('%Y%m%d')}_001",
        "web_row_index": web_row_index,
        "td_cycle": td_cycle,
        "slot_range": slot_range,
        "created_at": datetime.now().astimezone().isoformat(),
        "elements": elements,
        "source": {
            "glyph_count": 3,
            "rule_profile": "birth3_survival23"
        }
    }

    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        SERVER_URL,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    try:
        with urllib.request.urlopen(req) as res:
            print(f"[SUCCESS {res.status}] Event ID {event_id} sent successfully.")
    except urllib.error.HTTPError as e:
        print(f"[HTTP ERROR {e.code}] {e.read().decode('utf-8')}")
    except urllib.error.URLError as e:
        print(f"[URL ERROR] Could not connect to server: {e.reason}")

def main():
    print("Sending mock TouchDesigner glyph receipt rows...")
    sample_rows = [
        (1, 0, 1, [0, 1, 2], [
            {"type": "text", "value": "A-01"},
            {"type": "bar", "value": 0.62},
            {"type": "marker", "value": 0.31}
        ]),
        (2, 1, 1, [3, 4, 5], [
            {"type": "text", "value": "B-02"},
            {"type": "bar", "value": 0.85},
            {"type": "marker", "value": 0.44}
        ]),
        (3, 2, 1, [6, 7, 8], [
            {"type": "text", "value": "C-03"},
            {"type": "bar", "value": 0.41},
            {"type": "marker", "value": 0.12}
        ]),
    ]

    for event_id, web_row_idx, td_cycle, slots, elements in sample_rows:
        send_mock_row(event_id, web_row_idx, td_cycle, slots, elements)
        time.sleep(1)

if __name__ == "__main__":
    main()
