"""Replay immutable completed glyphs for a movie; restore the live view afterwards."""
import json
from pathlib import Path
from datetime import datetime
import numpy as np

session = None


def finish(error=None):
    b = op('/project1/glyph_grid_system')
    movie = b.op('ca_movie_record')
    movie.par.record = False
    if session:
        for name, pixels in session['original'].items():
            b.op(name).copyNumpyArray(pixels)
        b.op('rgb_ca_runtime').par.active = session['runtime_active']
        b.par.Runrgbca = session['run']
        op('/project1/segmentation/rgb_inspection').text = json.dumps({
            'state': 'error' if error else 'complete', 'error': error,
            'file': session['file'], 'frames': session['frame'], 'fps': 30,
            'glyphs': len(session['records']), 'movie_errors': movie.errors()})
    me.par.active = False


def onStart():
    me.par.active = False


def onFrameStart(frame):
    global session
    b = op('/project1/glyph_grid_system')
    runtime = b.op('rgb_ca_runtime')
    m = runtime.module
    movie = b.op('ca_movie_record')
    try:
        if session is None:
            records = m.ca.completed(m.paths()[1])
            if not records:
                raise RuntimeError('No completed glyphs to record')
            folder = Path(project.folder) / 'Movie'
            folder.mkdir(exist_ok=True)
            target = folder / ('rgb_ca_generation_' + datetime.now().strftime('%Y%m%d_%H%M%S') + '.mov')
            session = {'records': records, 'frame': 0, 'file': str(target),
                       'run': b.par.Runrgbca.eval(), 'runtime_active': runtime.par.active.eval(),
                       'original': {name: b.op(name).numpyArray(delayed=False).copy()
                                    for name in ('rgb_ca_state', 'rgb_seed_array', 'rgb_archive_snapshot')},
                       'index': -1, 'generation': -1}
            runtime.par.active = False
            b.par.Runrgbca = False
            movie.par.record = False
            movie.par.type = 'stopframemovie'
            movie.par.videocodec = 'rle'
            movie.par.moviecontainer = 'mov'
            movie.par.file = str(target)
            movie.par.fps = 30
            movie.par.maxthread = 2
            movie.par.record = True
            op('/project1/segmentation/rgb_inspection').text = json.dumps({
                'state': 'recording', 'file': str(target), 'glyphs': len(records)})
        s = session
        index = min(s['frame'] // 150, len(s['records']))
        if index != s['index']:
            m.upload('rgb_archive_snapshot', m.ca.archive_grid(s['records'][:index]))
            s['index'], s['generation'] = index, -1
            if index < len(s['records']):
                record = s['records'][index]
                states = [np.asarray(record['seed_grid'], dtype=np.uint8)]
                for _ in range(record['generations']):
                    states.append(m.ca.step(states[-1], record['birth'], record['survival']))
                assert np.array_equal(states[-1], record['final_grid'])
                s['states'] = states
                m.upload('rgb_seed_array', states[0])
        if index < len(s['records']):
            generation = m.ca.generation_at((s['frame'] % 150) / 30, 5, len(s['states']) - 1)
            if generation != s['generation']:
                m.upload('rgb_ca_state', s['states'][generation])
                s['generation'] = generation
        b.op('glyph_system_out').cook(force=True)
        movie.par.addframe.pulse()
        s['frame'] += 1
        if s['frame'] >= len(s['records']) * 150 + 60:
            finish()
    except Exception as exc:
        finish(type(exc).__name__ + ': ' + str(exc))
