"""Route the original TOPs to Windows displays 1, 2 and 3 at their current positions."""
from pathlib import Path
import ctypes
import hashlib
import os
import shutil
import subprocess
import tempfile
import win32api


PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT / 'TouchDesigner' / 'CA_final_live_distribution.toe'
OUTPUT = SOURCE.with_name('CA_final_Windows.toe')
TOOLS = Path(os.environ['ProgramFiles']) / 'Derivative' / 'TouchDesigner' / 'bin'
ROUTING_PANEL = 'exhibition_displays'


def install_capture_runtime(nodes):
    # The two hashes identify the embedded DATs from the transferred Mac project.
    # Never replace later Mac edits with an earlier Windows visual.
    original = {
        'project1/glyph_grid_system/rgb_ca_runtime': ('td_ca.py', '0737ba055d639d33cdd00d67765ddf7ed773a8da832f5e43d96948230f2e154c'),
        'project1/segmentation/input_runtime': ('td_input.py', '0c29889a3abef4d170d52e8810ff31774851f7baecf59fd71e3e68738b0af16c'),
        'project1/final_pipeline/visual_runtime': ('td_visuals.py', '2a886689258dcb37706a5df76eb4b82bd89a22caa51a4af89c2132cb2d926beb'),
    }
    for node, (filename, baseline) in original.items():
        path = nodes / (node + '.text')
        raw = path.read_bytes()
        prefix = bytes.fromhex('320a2a0000000100000001000000010000000100000002')
        if not raw.startswith(prefix) or int.from_bytes(raw[23:27], 'big') != len(raw[27:]):
            raise ValueError(f'Unexpected DAT format in {node}')
        updated = (PROJECT / 'live_distribution' / filename).read_text(encoding='utf-8').encode()
        if raw[27:] == updated:
            continue
        if hashlib.sha256(raw[27:]).hexdigest() != baseline:
            raise ValueError(f'{node} contains newer artwork. Merge the updated {filename} before building.')
        path.write_bytes(prefix + len(updated).to_bytes(4, 'big') + updated)
    params = nodes / 'project1' / 'segmentation.parm'
    raw = params.read_bytes()
    params.write_bytes(raw.replace(b'\nInferencefps 67108928 3\n', b'\nInferencefps 67108928 8\n'))

def monitor_rectangles():
    ctypes.windll.user32.SetProcessDPIAware()
    devices = [win32api.GetMonitorInfo(handle) for handle, _, _ in win32api.EnumDisplayMonitors()]
    rectangles = {device['Device'].rsplit('DISPLAY', 1)[-1]: device['Monitor'] for device in devices}
    if set(rectangles) != {'1', '2', '3'}:
        raise ValueError(f'Expected three extended Windows displays numbered 1, 2, 3. Found {rectangles}')
    return [rectangles[number] for number in ('1', '2', '3')]


def build():
    if OUTPUT.exists():
        raise FileExistsError(f'Presentation copy already exists: {OUTPUT}')
    screens = monitor_rectangles()
    left = min(rect[0] for rect in screens)
    right = max(rect[2] for rect in screens)
    top = min(rect[1] for rect in screens)
    bottom = max(rect[3] for rect in screens)
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        candidate = work / OUTPUT.name
        shutil.copyfile(SOURCE, candidate)
        subprocess.run([TOOLS / 'toeexpand.exe', candidate.name], cwd=work, check=False)
        nodes = work / (candidate.name + '.dir')
        install_capture_runtime(nodes)
        contents = work / (candidate.name + '.toc')
        toc = contents.read_text(encoding='utf-8').splitlines()
        layout = nodes / '.application'
        original_layout = layout.read_text(encoding='utf-8')
        if original_layout.count('perform.path=/perform perform.start=0') != 1:
            raise ValueError('Unexpected source Window Placement settings')
        layout.write_text(original_layout.replace('perform.path=/perform perform.start=0',
                                                   'perform.path=/perform perform.start=1'), encoding='utf-8', newline='\n')
        # Use the whole virtual desktop as the reference. TD's first monitor
        # can differ from the Windows primary display and the leftmost display.
        (nodes / 'perform.parm').write_text(
            '?\nwinop 0 /exhibition_displays\nsize 0 fill\n'
            'justifyoffsetto 17 alldisplays "next(n for n in me.par.justifyoffsetto.menuNames if n.startswith(\'all\'))"\n'
            'justifyh 0 center\njustifyv 0 center\nsingle 0 off\nignoretaskbar 0 on\n'
            'borders 0 off\ncursorvisible 0 nocursor\ndpiscaling 0 native\n?\n', encoding='utf-8', newline='\n')
        added = []

        def panel(path, tile_x, tile_y, parms):
            node = nodes / path
            node.parent.mkdir(parents=True, exist_ok=True)
            node.with_suffix('.n').write_text(
                f'COMP:container\ntile {tile_x} {tile_y} 200 100\n'
                'flags =  parlanguage 0\ncolor 0.67 0.67 0.67\nend\n', encoding='utf-8', newline='\n')
            node.with_suffix('.parm').write_text('?\n' + parms + '?\n', encoding='utf-8', newline='\n')
            added.extend([path + '.n', path + '.parm'])

        panel(ROUTING_PANEL, -500, -220, f'w 0 {right-left}\nh 0 {bottom-top}\n')
        for index, (name, rect) in enumerate(zip(('capture', 'glyph', 'seed'), screens)):
            output = f'project1/final_pipeline/out_{name}'
            if not (nodes / (output + '.n')).is_file():
                raise ValueError(f'Missing source TOP: /{output}')
            x1, y1, x2, y2 = rect
            panel(f'{ROUTING_PANEL}/{name}', index * 250, 0,
                  f'x 0 {x1-left}\ny 0 {bottom-y2}\nw 0 {x2-x1}\nh 0 {y2-y1}\n'
                  f'top 0 /{output}\ntopfill 0 best\ntopsmoothness 0 nearest\n')
        toc[toc.index('.application'):toc.index('.application')] = added
        contents.write_text('\n'.join(toc) + '\n', encoding='utf-8', newline='\n')
        candidate.unlink()  # Only the scratch copy, so a failed build cannot look successful.
        subprocess.run([TOOLS / 'toecollapse.exe', candidate.name], cwd=work, check=False)
        if not candidate.is_file() or candidate.stat().st_size == 0:
            raise RuntimeError('TouchDesigner did not produce the Windows presentation copy')
        # Exclusive creation also protects an operator's existing presentation.
        with candidate.open('rb') as source, OUTPUT.open('xb') as out:
            shutil.copyfileobj(source, out)
    print(OUTPUT)


if __name__ == '__main__':
    build()
