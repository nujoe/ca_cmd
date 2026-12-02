"""Read the isolated depth portrait for the glyph being displayed."""
from contextlib import closing
import sqlite3
import zlib

import numpy as np


DEPTH_PALETTE = np.r_[18, np.linspace(55, 235, 32)].astype(np.uint8)


def portrait_levels(database_uri, ident):
    with closing(sqlite3.connect(database_uri, uri=True, timeout=.1)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='depth_thumbnails'").fetchone():
            return None
        row = db.execute("""SELECT t.levels FROM depth_thumbnails t JOIN events e ON e.id=t.event_id
                            WHERE t.event_id=? AND json_extract(e.payload,'$.depth_thumbnail_scope')='person'""",
                         (ident,)).fetchone()
    return None if row is None else np.frombuffer(zlib.decompress(row[0]), np.uint8).reshape(90,160)
