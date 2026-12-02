"""TD Execute DAT: one asynchronous request, paired original frame and masks."""
import base64
import json
import subprocess
import time
import uuid
from pathlib import Path
import numpy as np

ROOT = Path(project.folder).parent / 'td_RGB_GLYPHS'
pending = None
process = None
last_send = 0
last_good = 0
serial = 0
session = uuid.uuid4().hex
was_enabled = False
worker_source = None
frames = {}


def upload(name, pixels):
    frames[name] = pixels
    parent().op(name).cook(force=True)


def status(message):
    parent().op('input_status').text = message


def clear_result():
    b = parent()
    upload('instance_masks', np.zeros((360, 640, 4), np.uint8))
    upload('out_people', np.zeros((360, 640, 4), np.uint8))
    upload('out_silhouettes', np.zeros((360, 640, 4), np.uint8))
    upload('color_swatches', np.zeros((32, 256, 4), np.uint8))
    b.op('confirmed_colors').clear()
    b.op('confirmed_colors').appendRow(['slot','track_id','state','r','g','b','seconds','dominant_fraction'])
    table = b.op('people_rgb')
    table.clear()
    table.appendRow(['slot', 'track_id', 'valid', 'r', 'g', 'b', 'coverage', 'frame_id'])


def stop():
    global pending, process, was_enabled, last_good
    if pending is not None:
        parent().op('inference_http').closeConnection(pending['request'])
    pending = None
    if process is not None:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=0.5)
        process = None
    was_enabled = False
    last_good = 0
    clear_result()
    upload('source_frame', np.zeros((360, 640, 4), np.uint8))
    status('OFF')
    parent().op('collection_status').text = 'PAUSED | saved records preserved'


def onStart():
    parent().par.Enable = False
    stop()


def onExit():
    stop()


def onFrameStart(frame):
    global pending, process, was_enabled, last_send, last_good, serial, session, worker_source
    b = parent()
    now = time.monotonic()
    if not b.par.Enable.eval():
        if was_enabled:
            stop()
        return
    try:
        if b.par.Inputsource.eval() == 'external' and not b.par.Externaltop.eval():
            if was_enabled:
                stop()
            status('Select an External TOP')
            return
        if was_enabled and worker_source != b.par.Inputsource.eval():
            stop()
            return
        if not was_enabled:
            log = ROOT / '.runtime' / 'td_worker.log'
            log.parent.mkdir(exist_ok=True)
            worker_source = b.par.Inputsource.eval()
            queue_path = (ROOT / '.runtime' / 'td_color_test.sqlite3' if worker_source == 'sample'
                          else Path(project.folder, 'td_pipeline', 'observations.sqlite3'))
            session = uuid.uuid4().hex
            with log.open('a') as output:
                process = subprocess.Popen([str(ROOT / '.venv/bin/python'), '-u', str(ROOT / 'td_worker.py'),
                                            '--queue-path', str(queue_path), '--source', worker_source],
                                           cwd=str(ROOT), stdout=output, stderr=output)
            was_enabled = True
            last_send = now + 5
            clear_result()
            status('Starting YOLO CPU worker...')
            b.op('collection_status').text = 'Starting | ' + str(queue_path)
            return
        if process is not None and process.poll() is not None:
            raise RuntimeError('Worker stopped. See td_RGB_GLYPHS/.runtime/td_worker.log')
        if pending is not None:
            if now - pending['time'] > 8:
                b.op('inference_http').closeConnection(pending['request'])
                pending = None
                clear_result()
                status('Inference timeout; retrying')
            return
        if last_good and now - last_good > 3:
            clear_result()
            last_good = 0
        if now - last_send < 1 / max(1, min(10, b.par.Inferencefps.eval())):
            return
        last_send = now
        camera = b.op('camera_in')
        camera.cook(force=True)
        pixels = camera.numpyArray(delayed=True)
        if pixels is None:
            status('Waiting for TD camera frame')
            return
        rgb = np.ascontiguousarray(np.round(np.clip(pixels[::-1, :, :3], 0, 1) * 255).astype(np.uint8))
        serial += 1
        frame_id = session + ':' + str(serial)
        packet = {'frame_id': frame_id, 'width': rgb.shape[1], 'height': rgb.shape[0],
                  'confidence': b.par.Confidence.eval(), 'rgb': base64.b64encode(rgb.tobytes()).decode(),
                  'capacity':int(b.par.Capacity.eval()), 'seconds':b.par.Observe.eval(),
                  'tolerance':b.par.Colortolerance.eval(), 'clusters':int(b.par.Colorclusters.eval()),
                  'collect':bool(b.par.Collect.eval())}
        request = b.op('inference_http').request('http://127.0.0.1:8791/infer', 'POST',
                    header={'Content-Type': 'application/json'}, data=json.dumps(packet), timeout=7000)
        pending = {'frame_id': frame_id, 'rgb': rgb, 'request': request, 'time': now}
    except Exception as exc:
        stop()
        status(type(exc).__name__ + ': ' + str(exc))
        b.par.Enable = False


def response(dat, code, headers, data, request):
    global pending, last_good
    if pending is None or pending['request'] != request:
        return
    item, pending = pending, None
    try:
        result = json.loads(data)
        if time.monotonic() - item['time'] > 3:
            raise ValueError('Stale inference frame discarded')
        if code['code'] != 200 or not result.get('ok'):
            raise RuntimeError(result.get('error', str(code)))
        if result['frame_id'] != item['frame_id']:
            raise ValueError('Source/mask frame mismatch')
        rgb = item['rgb']
        h, w = rgb.shape[:2]
        if [result['height'], result['width']] != [h, w]:
            raise ValueError('Source/mask size mismatch')
        masks = np.zeros((h, w, 4), np.uint8)
        people = result['people']
        if len(people) > 4:
            raise ValueError('Too many masks')
        table = parent().op('people_rgb')
        table.clear()
        table.appendRow(['slot', 'track_id', 'valid', 'r', 'g', 'b', 'coverage', 'frame_id'])
        silhouettes = np.zeros((h,w,4), np.uint8)
        swatches = np.zeros((32,256,4), np.uint8)
        colors = parent().op('confirmed_colors')
        colors.clear()
        colors.appendRow(['slot','track_id','state','r','g','b','seconds','dominant_fraction'])
        for i, person in enumerate(people):
            raw = base64.b64decode(person['mask'], validate=True)
            if len(raw) != (h * w + 7) // 8:
                raise ValueError('Mask byte count mismatch')
            masks[:, :, i] = np.unpackbits(np.frombuffer(raw, np.uint8))[:h*w].reshape(h,w) * 255
            table.appendRow([i + 1, person['track_id'], 1, *person['rgb'], person['coverage'], result['frame_id']])
            color = np.rint(np.asarray(person['display_rgb']) * 255).astype(np.uint8)
            active = (masks[:,:,i] > 0) & (silhouettes[:,:,3] == 0)
            silhouettes[active,:3] = color
            silhouettes[active,3] = 255
            swatches[:,i*64:(i+1)*64,:3] = color
            swatches[:,i*64:(i+1)*64,3] = 255
            state = 'SAVED' if person['saved'] else ('CONFIRMED' if person['confirmed'] else 'OBSERVING')
            colors.appendRow([i+1,person['track_id'],state,*(person['stable_rgb'] or ['', '', '']),
                              round(person['stable_seconds'],2),person['dominant_fraction']])
        rgba = np.concatenate([rgb, np.full((h,w,1),255,np.uint8)], axis=2)
        upload('source_frame', np.ascontiguousarray(rgba[::-1]))
        upload('instance_masks', np.ascontiguousarray(masks[::-1]))
        union = masks.max(axis=2) > 0
        rgba[~union] = 0
        upload('out_people', np.ascontiguousarray(rgba[::-1]))
        upload('out_silhouettes', np.ascontiguousarray(silhouettes[::-1]))
        upload('color_swatches', swatches)
        queue = result['queue']
        saved = parent().op('saved_colors')
        saved.clear()
        saved.appendRow(['index','observation_id','track_id','r','g','b','mean_r','mean_g','mean_b','captured_at'])
        for index, observation in enumerate(queue['items'],1):
            saved.appendRow([index,observation['observation_id'],observation['track_id'],
                *observation['rgb'],*observation['mean_rgb'],observation['captured_at']])
        collection = 'FULL' if result['collection_full'] else ('COLLECTING' if parent().par.Collect.eval() else 'PAUSED')
        parent().op('collection_status').text = '{} | {}/{} | {}'.format(collection, queue['count'], queue['capacity'], worker_source)
        last_good = time.monotonic()
        status('LIVE | {} people | {} ms | frame {}'.format(len(people), result['processing_ms'], serial))
    except Exception as exc:
        clear_result()
        status('Response error: ' + str(exc))


def error(dat, request, url, exc):
    global pending
    if pending is not None and pending['request'] == request:
        pending = None
        clear_result()
        status(('Waiting for local YOLO worker: ' if not last_good else 'Connection error: ') + str(exc))
