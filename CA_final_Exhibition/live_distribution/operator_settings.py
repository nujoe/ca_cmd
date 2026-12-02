"""Portable settings for the Windows operator panel. Paths are relative to live_distribution."""
import json
import os
from pathlib import Path
from uuid import uuid4


def read(root):
    path = Path(root) / '.runtime' / 'operator_settings.json'
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding='utf8'))


def database(root, fallback=None):
    root = Path(root)
    session = read(root).get('session')
    if not session:
        if fallback is None:
            raise ValueError('운영 회차 설정 파일이 필요합니다.')
        return Path(fallback)
    if not session.startswith('ca_depth_preview_') or Path(session).name != session:
        raise ValueError('운영 회차 경로를 확인하세요.')
    return root / '.runtime' / session / 'events.sqlite3'


def update(root, **changes):
    path = Path(root) / '.runtime' / 'operator_settings.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    settings = read(root)
    settings.update(changes)
    temp = path.with_name(f'.operator-{uuid4().hex}.tmp')
    try:
        temp.write_text(json.dumps(settings,ensure_ascii=False,indent=2),encoding='utf8')
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)
