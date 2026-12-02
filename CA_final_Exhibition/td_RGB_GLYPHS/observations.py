"""A bounded, persistent queue of RGB observations, not a people-identity database."""

from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import numpy as np


class ObservationQueue:
    def __init__(self, path, capacity=12):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS observations (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value INTEGER NOT NULL)")
            db.execute("INSERT OR IGNORE INTO settings VALUES ('capacity', ?)", (capacity,))

    def snapshot(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT payload FROM observations ORDER BY rowid").fetchall()
            capacity = db.execute("SELECT value FROM settings WHERE key='capacity'").fetchone()[0]
        return {"capacity": capacity, "count": len(rows), "items": [json.loads(row[0]) for row in rows]}

    def resize(self, capacity):
        if isinstance(capacity, bool) or not isinstance(capacity, int) or not 1 <= capacity <= 100:
            raise ValueError("Queue capacity must be an integer from 1 to 100.")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM observations").fetchone()[0] > capacity:
                raise ValueError("Capacity cannot be smaller than the saved observation count.")
            db.execute("UPDATE settings SET value=? WHERE key='capacity'", (capacity,))

    def append_frame(self, frame):
        people = [person for person in frame["people"] if person["present"] and person.get("ready")]
        if not people:
            raise ValueError("There are no valid person observations in this frame.")
        observations = []
        for person in people:
            observations.append({
                "observation_id": f"{frame['run_id']}:track:{person['track_id']}",
                "frame_id": frame["frame_id"], "slot": person["slot"],
                "track_id": person["track_id"],
                "rgb": person["stable_rgb"], "coverage": person["coverage"],
                "pixels": person["pixels"], "box": person["box"],
                "detection_confidence": person["detection_confidence"],
                "measured_at": frame["measured_at"],
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "source": frame["source"], "model": frame["model"],
                "color_space": person["color_space"],
                "status": "queued", "rule_mapping": None,
                "stable_seconds": person["stable_seconds"],
                "rgb_method": person.get("rgb_method", "mean of per-frame masked RGB over the latest observation window"),
                "mean_rgb": person.get("mean_rgb", person.get("rgb")),
                "dominant_fraction": person.get("dominant_fraction"),
            })
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            existing = {row[0] for row in db.execute("SELECT id FROM observations")}
            new = [item for item in observations if item["observation_id"] not in existing]
            capacity = db.execute("SELECT value FROM settings WHERE key='capacity'").fetchone()[0]
            new = new[:max(0, capacity - len(existing))]
            db.executemany("INSERT INTO observations VALUES (?, ?)", [
                (item["observation_id"], json.dumps(item, allow_nan=False)) for item in new
            ])
        return {"added": len(new), "queue": self.snapshot()}


class RepresentativeCollector:
    """Only visible tracks retain candidates. Saved colors are immutable in SQLite."""
    def __init__(self, queue):
        self.queue = queue
        self.tracks = {}

    def observe(self, result, now, run_id, seconds=1.0, tolerance=.08, collect=True, source="TD camera"):
        snapshot = self.queue.snapshot()
        saved = {item['observation_id']:item for item in snapshot['items']}
        current = {}
        ready = []
        measured_at = datetime.now(timezone.utc).isoformat()
        for slot, person in enumerate(result['people'], 1):
            track = person['track_id']
            key = f'{run_id}:track:{track}'
            color = np.asarray(person['representative_rgb'], dtype=float)
            state = self.tracks.get(key)
            if key in saved:
                state = {'fixed':saved[key]['rgb'], 'start':now, 'last':now, 'count':3,
                         'duration':saved[key]['stable_seconds'], 'mean_fixed':saved[key]['mean_rgb']}
            elif state is None or ('fixed' not in state and (
                    now - state['last'] > 1.5 or state['settings'] != (seconds,tolerance)
                    or np.max(np.abs(color - state['anchor'])) > tolerance)):
                state = {'start':now,'last':now,'anchor':color.copy(), 'sum':np.zeros(3),
                         'mean_sum':np.zeros(3), 'fraction_sum':0, 'count':0, 'settings':(seconds,tolerance)}
            if 'fixed' not in state:
                state['sum'] += color
                state['mean_sum'] += person['rgb']
                state['fraction_sum'] += person.get('dominant_fraction',0)
                state['count'] += 1
                if track is not None and now - state['start'] >= seconds and state['count'] >= 3:
                    state['fixed'] = (state['sum']/state['count']).tolist()
                    state['mean_fixed'] = (state['mean_sum']/state['count']).tolist()
                    state['fraction_fixed'] = state['fraction_sum']/state['count']
                    state['duration'] = now-state['start']
            state['last'] = now
            current[key] = state
            confirmed = 'fixed' in state
            person.update(slot=slot, confirmed=confirmed, saved=key in saved,
                display_rgb=state.get('fixed',[.45,.45,.45]),
                stable_rgb=state.get('fixed'), ready=confirmed,
                stable_seconds=state.get('duration',max(0,now-state['start'])),
                mean_rgb=state.get('mean_fixed',person['rgb']),
                rgb_method='time mean of dominant-area Lab-cluster RGB; black/white included',
                detection_confidence=person.get('score',0))
            if confirmed and key not in saved and collect and snapshot['count'] < snapshot['capacity']:
                person['dominant_fraction'] = state.get('fraction_fixed',person.get('dominant_fraction'))
                ready.append(person)
        self.tracks = current
        if ready:
            snapshot = self.queue.append_frame({'people':ready,'run_id':run_id,
                'frame_id':result['frame_id'],'measured_at':measured_at,'source':source,
                'model':'yolo11n-seg'})['queue']
            keys = {item['observation_id'] for item in snapshot['items']}
            for person in result['people']:
                person['saved'] = f"{run_id}:track:{person['track_id']}" in keys
        result.update(queue=snapshot, collection_full=snapshot['count'] >= snapshot['capacity'])
        return result
