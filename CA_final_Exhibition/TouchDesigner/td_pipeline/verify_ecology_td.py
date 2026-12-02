"""Frame-separated GPU checks. Temporary state only; never writes observations."""
import json
import traceback
from pathlib import Path
import numpy as np

phase = 0
delay = 0
expected = None
checks = []
before = None
history_before = None


def pixels(name):
    n = op('/project1/ca_ecology/' + name)
    n.cook(force=True)
    return n.numpyArray(delayed=False).copy()


def cleanup(error=None):
    b = op('/project1/ca_ecology')
    b.op('state_feedback').inputConnectors[0].connect(b.op('empty_state'))
    if b.op('verification_input'):
        b.op('verification_input').destroy()
    b.par.Historyretain = .99
    b.par.Historyopacity = .45
    b.par.Gridshow = False
    b.op('ecology_runtime').module.initialized = False
    b.op('ecology_runtime').par.active = True
    result = {'ok': error is None, 'error': error, 'checks': checks}
    op('/project1/segmentation/rgb_inspection').text = json.dumps(result)
    output = Path(project.folder) / 'td_pipeline' / 'ecology_verification.json'
    output.write_text(json.dumps(result, indent=2))
    me.par.active = False


def onFrameStart(frame):
    global phase, delay, expected, before, history_before
    b = op('/project1/ca_ecology')
    m = b.op('ecology_runtime').module
    try:
        if delay:
            delay -= 1
            b.op('out_ecology').cook(force=True)
            return
        if phase == 0:
            b.par.Run = False
            b.op('ecology_runtime').par.active = False
            before = m.rgb_ca.completed(Path(project.folder) / 'td_pipeline' / 'ca_glyphs.sqlite3')
            n = b.op('verification_input') or b.create(scriptTOP, 'verification_input')
            n.par.callbacks.eval().text = 'def onCook(scriptOp):\n    pass\n'
            n.par.modoutsidecook = True
            n.bypass = False
            expected = np.zeros((288,512), np.uint8)
            expected[120,120:123] = 1
            expected[20:40,20:40] = np.random.default_rng(123).integers(0,2,(20,20))
            expected[1,1:4] = 1
            a = np.ones((288,512,4), np.float32)
            a[:,:,:3] = 0
            a[:,:,0] = expected
            n.copyNumpyArray(a)
            m.reset_world()
            b.op('state_feedback').inputConnectors[0].connect(n)
            phase, delay = 1, 3
        elif phase == 1:
            assert np.array_equal(pixels('state_out')[:,:,0], expected), 'Reset source mismatch'
            for name in ('state_feedback','history_feedback'):
                b.op(name).par.reset = False
            phase, delay = 2, 2
        elif 2 <= phase <= 21:
            if phase % 2 == 0:
                expected = m.ecology.step_reference(expected,[3],[2,3])
                m.issue(advance=True)
            else:
                a = pixels('state_out')
                assert np.array_equal(a[:,:,0],expected), 'GPU generation mismatch at '+str(m.generation)
                assert np.isin(a[:,:,0],[0,1]).all(), 'Nonbinary state'
            phase += 1
            delay = 1
        elif phase == 22:
            checks.append('GPU matches CPU reference for 10 generations, blinker and dead boundary')
            record = m.records[0]
            seed,_ = m.ecology.seed_for(record,0)
            for x,y in m.ecology.positions(0,int(b.par.Copies.eval()),512,288):
                expected[y:y+36,x:x+36] |= seed[::-1]
            history_before = pixels('history_out')
            b.par.Historyretain = .5
            m.issue(item=(0,record))
            phase,delay = 23,2
        elif phase == 23:
            state = pixels('state_out')
            history = pixels('history_out')
            assert np.array_equal(state[:,:,0],expected), 'Injection did not use OR or seed orientation differs'
            dead = (state[:,:,0]==0) & (history_before[:,:,1]>.01)
            assert dead.any(), 'Need dead history to verify decay'
            assert np.allclose(history[:,:,1][dead], history_before[:,:,1][dead]*.5), 'History decay not once'
            history_before = history
            checks.append('Seed OR injection matches original 36x36 engine; history decays once per observation')
            b.par.Agescale = 20
            b.par.Historyopacity = .8
            b.par.Gridshow = True
            phase,delay = 24,5
        elif phase == 24:
            assert np.array_equal(pixels('state_out')[:,:,0],expected), 'Display changes changed CA'
            assert np.array_equal(pixels('history_out'),history_before), 'Display change or idle frame repeated fade'
            assert before == m.rgb_ca.completed(Path(project.folder)/'td_pipeline'/'ca_glyphs.sqlite3'), 'Glyph archive changed'
            checks.append('Palette age/grid/opacity and idle frames leave CA/history unchanged; glyph archive unchanged')
            m.tick=1023
            m.issue(advance=True)
            expected=m.ecology.step_reference(expected,[3],[2,3])
            phase,delay=25,2
        elif phase == 25:
            a=pixels('state_out')
            assert np.array_equal(a[:,:,0],expected), 'Clock wrap changed CA evolution'
            assert np.all(a[:,:,2]==0), 'Operation clock did not wrap'
            checks.append('Bounded GPU operation clock wraps correctly for long-running use')
            cleanup()
    except Exception:
        cleanup(traceback.format_exc())
