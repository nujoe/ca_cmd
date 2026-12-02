"""Schedule GPU operations and read observations without changing either archive."""
import sys
import time
from pathlib import Path
import numpy as np

ROOT = Path(project.folder).parent / 'td_RGB_GLYPHS'
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import ecology
import rgb_ca

initialized = False
actions = []
records = []
seen = set()
mode = 'manual'
tick = 0
generation = 0
injected = 0
wait_reset = 0
last_step = 0.0
last_poll = 0.0
since_inject = 999.0
input_error = ''
simulation_error = ''
last_record = None


def read_records():
    return rgb_ca.read_observations(Path(project.folder) / 'td_pipeline' / 'observations.sqlite3')


def status():
    b = parent()
    text = '{} | {} | generation {} | observations {} | pending {}\nWorld rule {} / {} | {}'.format(
        'RUN' if b.par.Run.eval() else 'PAUSED', mode.upper(), generation, injected,
        len(ecology.pending(records, seen)), b.fetch('birth_label', 'B3'),
        b.fetch('survival_label', 'S23'), simulation_error or input_error or 'OK')
    if b.op('status').text != text:
        b.op('status').text = text


def show_records():
    table = parent().op('input_records')
    table.clear()
    table.appendRow(['sequence', 'observation_id', 'r', 'g', 'b', 'source_rule', 'state'])
    for i, record in enumerate(records):
        mapping = rgb_ca.map_rgb(record['rgb'], i)
        table.appendRow([i, record['observation_id'], *record['rgb'], mapping['rule'],
                         'seen' if record['observation_id'] in seen else 'pending'])


def set_mode(value):
    global mode, records, seen, input_error
    if value == 'test':
        fresh = [{'observation_id': 'test-{}'.format(i),
                  'rgb': [float(c.val) for c in row[:3]]}
                 for i, row in enumerate(parent().op('test_colors').rows()[1:])]
        for i, record in enumerate(fresh):
            rgb_ca.map_rgb(record['rgb'], i)
    else:
        fresh = read_records()
    mode, records = value, fresh
    seen = {r['observation_id'] for r in fresh} if value == 'live' else set()
    input_error = ''
    show_records()


def reset_world():
    global tick, generation, wait_reset
    b = parent()
    width, height = {'small': (256, 144), 'medium': (512, 288), 'large': (1024, 576)}[b.par.Worldsize.eval()]
    birth = rgb_ca.BIRTH[b.par.Birth.menuIndex]
    survival = rgb_ca.SURVIVAL[b.par.Survival.menuIndex]
    b.store('birth_label', 'B' + ''.join(map(str, birth)))
    b.store('survival_label', 'S' + ''.join(map(str, survival)))
    n = b.op('empty_state')
    n.par.resolutionw, n.par.resolutionh = width, height
    for name in ('state_step', 'history_step'):
        b.op(name).par.resolutionw, b.op(name).par.resolutionh = width, height
    n = b.op('state_step')
    n.par.vec1valuex = sum(1 << c for c in birth)
    n.par.vec1valuey = sum(1 << c for c in survival)
    n.par.vec0valuex = 0
    n.par.vec0valuey = 0
    n.par.vec0valuez = 0
    tick, generation, wait_reset = 0, 0, 2
    for name in ('state_feedback', 'history_feedback'):
        b.op(name).par.reset = True


def issue(advance=False, item=None):
    global tick, generation, injected, since_inject, last_record, simulation_error
    b = parent()
    state = b.op('state_step')
    if item is not None:
        sequence, record = item
        seed, mapping = ecology.seed_for(record, sequence)
        pixels = np.ones((36, 36, 4), np.float32)
        pixels[:, :, :3] = seed[::-1, :, None]
        b.op('seed_input').copyNumpyArray(pixels)
        state.par.vec1valuez = sequence
        last_record = {'observation_id': record['observation_id'], **mapping}
    tick = ecology.next_tick(tick)
    state.par.vec0valuex = tick
    state.par.vec0valuey = int(advance)
    state.par.vec0valuez = int(item is not None)
    state.par.vec0valuew = b.par.Copies.eval()
    b.op('history_step').par.vec0valuex = int(item is not None)
    b.op('history_step').par.vec0valuey = b.par.Historyretain.eval()
    if advance:
        generation += 1
        since_inject += 1.0 / b.par.Stepspersec.eval()
    b.op('out_ecology').cook(force=True)
    errors = [b.op(name).errors() for name in ('state_step', 'history_step', 'display')]
    if any(errors):
        raise RuntimeError(' | '.join(e for e in errors if e))
    simulation_error = ''
    if item is not None:
        seen.add(record['observation_id'])
        injected += 1
        since_inject = 0.0
        show_records()


def onStart():
    global initialized
    parent().par.Run = False
    initialized = False


def onFrameStart(frame):
    global initialized, records, last_step, last_poll, since_inject
    global injected, wait_reset, input_error, simulation_error
    b = parent()
    now = time.monotonic()
    try:
        if not initialized:
            b.par.Run = False
            set_mode(b.par.Inputmode.eval())
            reset_world()
            initialized = True
        if wait_reset:
            b.op('out_ecology').cook(force=True)
            wait_reset -= 1
            if not wait_reset:
                for name in ('state_feedback', 'history_feedback'):
                    b.op(name).par.reset = False
            last_step = now
            status()
            return
        if b.par.Inputmode.eval() != mode:
            b.par.Run = False
            set_mode(b.par.Inputmode.eval())
        if actions:
            action = actions.pop(0)
            if action == 'Applyreset':
                b.par.Run = False
                reset_world()
            elif action in ('Replaystart', 'Teststart'):
                b.par.Run = False
                b.par.Inputmode = 'test' if action == 'Teststart' else 'replay'
                set_mode(b.par.Inputmode.eval())
                injected, since_inject = 0, 999.0
                reset_world()
            elif action == 'Step' and not b.par.Run.eval():
                issue(advance=True)
            elif action == 'Injectnext':
                eligible = ecology.pending(records, seen)
                if eligible:
                    issue(item=eligible[0])
            last_step = now
        elif b.par.Run.eval():
            if mode == 'live' and now-last_poll >= 1.0:
                last_poll = now
                try:
                    records = read_records()
                    input_error = ''
                    show_records()
                except Exception as exc:
                    input_error = 'INPUT: ' + str(exc)
            if now-last_step >= 1.0 / b.par.Stepspersec.eval():
                last_step = now
                eligible = ecology.pending(records, seen)
                item = eligible[0] if (not input_error and mode != 'manual' and eligible
                                       and since_inject >= b.par.Injectinterval.eval()) else None
                issue(advance=True, item=item)
        else:
            last_step = now
        status()
    except Exception as exc:
        b.par.Run = False
        simulation_error = type(exc).__name__ + ': ' + str(exc)
        b.op('status').text = simulation_error


def pulse(name):
    if name in ('Applyreset', 'Replaystart', 'Teststart', 'Step', 'Injectnext') and len(actions) < 8:
        actions.append(name)
