"""Bounded in-app benchmark. Keeps existing input settings unchanged."""
import time
import json
import resource
from pathlib import Path

started = None
stage = 'baseline'
count = 0
last_report = 0
result = {'samples': []}


def onFrameStart(frame):
    global started, stage, count, last_report
    b = parent()
    now = time.monotonic()
    if started is None:
        b.par.Run = False
        started = now
        result['camera_bypass'] = op('/project1/segmentation/input_runtime').bypass
        result['camera_enabled'] = op('/project1/segmentation').par.Enable.eval()
    count += 1
    elapsed = now-started
    if now-last_report >= 10:
        last_report = now
        errors = {n.name:n.errors() for n in b.children if n.errors()}
        result['samples'].append({'stage':stage,'seconds':round(elapsed,1),
            'fps':round(count/max(elapsed,.01),2), 'peak_rss_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            'nodes':len(b.children),'errors':errors,
            'top_cpu_ms':{n.name:n.cookTime for n in b.children if n.isTOP}})
        b.op('benchmark_status').text = '{} {:.0f}s | {:.1f} FPS | errors {}'.format(
            stage,elapsed,count/max(elapsed,.01),len(errors))
    if stage == 'baseline' and elapsed >= 15:
        result['baseline_fps'] = count/elapsed
        stage,started,count = 'running',now,0
        b.par.Run = True
    elif stage == 'running' and elapsed >= 300:
        result['running_fps'] = count/elapsed
        result['fps_drop_percent'] = 100*(1-result['running_fps']/result['baseline_fps'])
        result['complete'] = True
        path = Path(project.folder)/'td_pipeline'/'ecology_performance.json'
        path.write_text(json.dumps(result,indent=2))
        b.op('benchmark_status').text = 'COMPLETE | see ecology_performance.json'
        me.par.active = False
