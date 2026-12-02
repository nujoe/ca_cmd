"""Publish the frozen observation separately from the small live heartbeat."""
import json


class PipelineStatus:
    def __init__(self, folder):
        self.folder = folder
        self.observation = None
        self.heartbeat = None
        self.last_write = None

    def write(self, name, data):
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / name
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(data, allow_nan=False, separators=(',', ':')), encoding='utf8')
        tmp.replace(path)

    def publish(self, state, now):
        current = state.get('current') or {}
        event = (current.get('observation_id'), current.get('signature'), current.get('status'))
        if self.observation != event:
            self.write('state.json', state)
            self.observation = event
        people = tuple((p.get('track_id'), p.get('state')) for p in state['people'])
        key = (event, state['active_id'], state['generation'], state['camera_live'], people,
               state['queue'], state['printer'].get('state'))
        if key == self.heartbeat and self.last_write is not None and now-self.last_write < 1:
            return
        live = {k: v for k, v in state.items() if k != 'current'}
        live.update(current_id=event[0], current_signature=event[1], current_status=event[2])
        self.write('heartbeat.json', live)
        self.heartbeat = key
        self.last_write = now
