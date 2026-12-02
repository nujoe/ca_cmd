"""Run slow operator-only backup and preview work away from TouchDesigner's frame thread."""
import argparse
from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path
import sqlite3
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'printing'))


def execute(action, db, current=None):
    from operator_queue import clear_queue, reset_database
    from dispatch import single_writer
    if action == 'preview':
        from core import Store
        from print_preview import render_form_row
        from protocol import FORM95_WIDTH
        store = Store(db)
        with closing(store.connect()) as con:
            row = con.execute("""SELECT rowid,id FROM events WHERE status IN
                               ('print_ready','print_transferred','archived_preview') ORDER BY rowid DESC LIMIT 1""").fetchone()
        if not row:
            raise ValueError('완성된 관객이 들어오면 도안을 볼 수 있습니다.')
        number, ident = row
        image = render_form_row(store.get(ident),number,FORM95_WIDTH)
        path = db.parent/'operator_preview.png'
        image.save(path)
        return dict(path=str(path),number=number)
    with single_writer(ROOT/'data/printing/dispatcher.lock'):
        if not (ROOT/'.runtime/stop_usb_stability').exists():
            raise ValueError('인쇄가 멈춘 뒤 다시 시도하세요.')
        if action == 'clear':
            return clear_queue(db,current_id=current)
        archive = db.parent/'archives'
        archive.mkdir(exist_ok=True)
        dest = archive/(datetime.now().strftime('%Y%m%d_%H%M%S_')+uuid4().hex[:6]+'.sqlite3')
        return reset_database(db,backup_path=dest)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['preview','clear','new'])
    parser.add_argument('--db',type=Path,required=True)
    parser.add_argument('--current')
    parser.add_argument('--result',type=Path,required=True)
    args=parser.parse_args()
    try:
        db=args.db.resolve(strict=True)
        if db.parent.parent!=(ROOT/'.runtime').resolve() or not db.parent.name.startswith('ca_depth_preview_') or db.name!='events.sqlite3':
            raise ValueError('전시 운영 DB를 확인하세요.')
        result=dict(ok=True,**execute(args.action,db,args.current))
    except Exception as error:
        result=dict(ok=False,message=str(error))
    tmp=args.result.with_suffix('.tmp')
    tmp.write_text(json.dumps(result,ensure_ascii=False,default=str),encoding='utf8')
    os.replace(tmp,args.result)
