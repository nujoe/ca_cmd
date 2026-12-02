"""Install the independent Windows operator panel inside TouchDesigner."""

import td


WIDTH, HEIGHT = 1080, 650
FONT = 'GulimChe'
PAPER = (0.93,) * 3
CARD = (1.0,) * 3
INK = (0.06,) * 3
MUTED = (0.32,) * 3
BUTTON = (0.88,) * 3
SELECTED = (0.16,) * 3
DANGER = (0.74,) * 3

ROLE_KEYS = ['capture', 'seed', 'glyph']
ROLE_NAMES = ['01 카메라', '02 시드', '03 글리프']
WELCOME = '전시 시작 전, 상단의 ‘상태 점검’을 눌러 카메라와 세 화면, Pi, 프린터를 확인하세요.'

CONTROLLER = """from pathlib import Path
__file__ = str(Path(project.folder).parent / 'live_distribution' / 'operator_control.py')
exec(compile(Path(__file__).read_text(encoding='utf-8'), __file__, 'exec'), globals())
"""

VIEW = """import unicodedata

def set_status(message):
    # Reserve a full-width cell for Hangul, and fold long paths and URLs.
    lines = []
    for paragraph in str(message).splitlines() or ['']:
        line = ''
        width = 0
        for char in paragraph:
            step = 2 if unicodedata.east_asian_width(char) in ('F', 'W', 'A') else 1
            if width + step > 42:
                lines.append(line.rstrip())
                line = ''
                width = 0
            if width or not char.isspace():
                line += char
                width += step
        lines.append(line.rstrip())
    panel = parent()
    panel.store('status_pages', ['\\n'.join(lines[i:i+17]) for i in range(0, len(lines), 17)])
    show_page(0)

def show_page(index):
    panel = parent()
    pages = panel.fetch('status_pages', [''])
    index = max(0, min(index, len(pages) - 1))
    panel.store('status_page', index)
    panel.op('status').par.text = pages[index]
    panel.op('page_number').par.text = f'{index + 1} / {len(pages)}'
    panel.op('page_prev').par.enable = index > 0
    panel.op('page_next').par.enable = index + 1 < len(pages)

def dispatch(name):
    panel = parent()
    if name in ('page_prev', 'page_next'):
        show_page(panel.fetch('status_page', 0) + (1 if name == 'page_next' else -1))
        return
    if name in ('slot_a', 'slot_b'):
        par = panel.par.Screena if name == 'slot_a' else panel.par.Screenb
        par.menuIndex = (par.menuIndex + 1) % len(par.menuNames)
        return
    action = name.removeprefix('act_').replace('_', '-')
    if action.startswith('observe-'):
        action = 'observe:' + action.removeprefix('observe-').replace('-', '.')
    try:
        panel.op('controller').module.action(action)
    except Exception as error:
        set_status('작업을 완료하지 못했습니다.\\n\\n' + str(error))
        raise
"""

PANEL_EVENTS = """def onOffToOn(panelValue):
    parent().op('view').module.dispatch(panelValue.owner.name)
"""


def _create(parent, kind, name):
    node = parent.create(kind, name)
    # Some built-in panel templates append a digit even for a unique name.
    node.name = name
    return node


def _rect(node, x, top, w, h):
    node.par.x, node.par.y = x, HEIGHT - top - h
    node.par.w, node.par.h = w, h


def _color(node, prefix, values):
    for channel, value in zip('rgb', values):
        setattr(node.par, prefix + channel, value)


def _card(panel, name, x, top, w, h, color):
    card = _create(panel, td.containerCOMP, name)
    _rect(card, x, top, w, h)
    _color(card, 'bgcolor', color)
    card.par.bgalpha = 1
    card.par.layer = -1
    card.par.clickthrough = True
    return card


def _label(panel, name, value, x, top, w, h, size=16, color=INK):
    label = _create(panel, td.textCOMP, name)
    _rect(label, x, top, w, h)
    label.par.text = value
    label.par.font = FONT
    label.par.typeface = 'Regular'
    label.par.fontsize = size
    label.par.alignx = 'left'
    label.par.clickthrough = True
    _color(label, 'fontcolor', color)
    # Read-only labels do not use the Text COMP's generated edit callback.
    generated = label.par.callbacks.eval()
    label.par.callbacks = ''
    if generated and generated.parent() == panel:
        generated.destroy()
    return label


def _button(panel, name, caption, x, y, w, h=35, color=BUTTON):
    button = _create(panel, td.buttonCOMP, name)
    button.par.clone = ''
    _rect(button, x, y, w, h)
    button.par.label = caption
    button.par.fontsize = 15
    button.par.buttontype = 'momentary'
    button.par.cursor = 'linkselect'
    button.par.dodisablecolor = True
    button.par.disablealpha = 0.35
    label = button.op('text')
    label.par.font = FONT
    label.par.typeface = 'Regular'
    _color(label, 'fontcolor', INK)
    for channel, value in zip('rgb', color):
        getattr(label.par, 'bgcolor' + channel).expr = (
            f'{value} - 0.12 * parent().panel.lselect - 0.055 * parent().panel.rollover'
        )
    for side in ('top', 'bottom', 'left', 'right'):
        setattr(label.par, side + 'border', 'off')
    return button


def ensure_collection_button(panel):
    """Also upgrade the panel embedded in previously saved Windows projects."""
    name = 'act_resume_collection'
    if panel.op(name) is not None:
        return
    panel.op('capture_heading').par.w = 215
    button = _button(panel, name, '관객 접수 재개', 263, 90, 165)
    button.par.enable.expr = (
        "not (op('/project1/segmentation').par.Collect.eval() and "
        "op('/project1/glyph_grid_system').par.Runrgbca.eval())"
    )
    button.nodeX = 0
    button.nodeY = min(node.nodeY for node in panel.children if node != button) - 145
    button.nodeWidth, button.nodeHeight = 180, 95
    button.viewer = False
    clicks = panel.op('clicks')
    clicks.par.panels = clicks.par.panels.val + ' ' + name


def _build_camera_and_displays(panel):
    _card(panel, 'capture_card', 22, 82, 606, 202, CARD)
    _label(panel, 'capture_heading', '카메라와 화면', 40, 93, 330, 32, 22)
    power = _button(panel, 'act_camera_power', '카메라 켜기', 442, 90, 166)
    power.par.label.expr = (
        "'카메라 끄기' if op('/project1/segmentation').par.Enable.eval() "
        "and op('/project1/segmentation').par.Inputsource.eval() == 'camera' else '카메라 켜기'"
    )
    observe = _label(panel, 'observe_title', '인식 시간', 40, 136, 100, 34, 15, MUTED)
    observe.par.text.expr = (
        "'인식  {:g}초'.format(op('/project1/segmentation').par.Observe.eval())"
        " if op('/project1/segmentation') else '인식 시간'"
    )
    for index, seconds in enumerate(('3.5', '4.0', '4.5', '5.0')):
        name = 'act_observe_' + seconds.replace('.', '_')
        button = _button(panel, name, seconds + '초', 137 + index * 73, 136, 65)
        value = (
            f"abs(op('/project1/segmentation').par.Observe.eval() - {seconds}) < 0.001 "
            "if op('/project1/segmentation') else False"
        )
        label = button.op('text')
        for channel in 'rgb':
            getattr(label.par, 'bgcolor' + channel).expr = (
                f'({SELECTED[0]} if ({value}) else {BUTTON[0]}) - 0.07 * parent().panel.rollover'
            )
            getattr(label.par, 'fontcolor' + channel).expr = f'{CARD[0]} if ({value}) else {INK[0]}'
    _button(panel, 'act_camera', '깊이 화면', 442, 136, 166)
    _label(panel, 'displays_title', '화면 01~03', 40, 182, 95, 35, 15, MUTED)
    _button(panel, 'act_displays', '송출 상태', 137, 182, 138)
    _button(panel, 'act_find', '모니터 식별', 283, 182, 144)
    _label(panel, 'swap_title', '교환할 화면', 40, 230, 95, 35, 15, MUTED)
    for slot, x in (('a', 137), ('b', 283)):
        button = _button(panel, 'slot_' + slot, '', x, 230, 138)
        par_name = 'Screen' + slot
        button.par.label.expr = (
            f"parent().par.{par_name}.menuLabels[parent().par.{par_name}.menuIndex] + ' 변경'"
        )
    _button(panel, 'act_swap', '두 화면 교환', 442, 230, 166)


def _build_devices(panel):
    _card(panel, 'devices_card', 22, 296, 606, 189, CARD)
    _label(panel, 'devices_heading', 'Pi와 프린터', 40, 305, 330, 31, 22)
    for name, text, y in (
        ('pi_title', 'Pi 표시기', 341),
        ('printer_title', '프린터', 386),
        ('printing_title', '자동 인쇄', 431),
    ):
        _label(panel, name, text, 40, y, 95, 35, 15, MUTED)
    _button(panel, 'act_pi', '연결 상태', 137, 341, 112)
    _button(panel, 'act_reconnect', '다시 연결', 257, 341, 112)
    _button(panel, 'act_printer', '프린터 상태', 137, 386, 112)
    _button(panel, 'act_preview', '최근 도안', 257, 386, 112)
    _button(panel, 'act_test', '시험 한 줄', 377, 386, 112)
    _button(panel, 'act_align', '용지 정렬', 497, 386, 111)
    _button(panel, 'act_print_start', '연속 인쇄 시작', 137, 431, 160)
    _button(panel, 'act_print_stop', '연속 인쇄 중지', 305, 431, 160)


def _build_session(panel):
    _card(panel, 'queue_card', 22, 497, 606, 131, CARD)
    _label(panel, 'queue_heading', '관객 대기열', 40, 505, 310, 31, 22)
    _label(panel, 'queue_hint', '처리 중인 관객은 글리프 생성과 인쇄 전송을 마친 후 전환합니다.',
           40, 540, 570, 24, 15, MUTED)
    _button(panel, 'act_clear', '대기열만 비우기', 40, 574, 190, color=DANGER)
    _button(panel, 'act_new', '전체 초기화 · 새 전시', 240, 574, 225, color=DANGER)


def _build_status(panel):
    _card(panel, 'status_card', 642, 82, 416, 546, CARD)
    _label(panel, 'status_heading', '상태와 작업 결과', 662, 94, 370, 32, 22)
    status = _label(panel, 'status', '', 662, 145, 376, 415, 16)
    status.par.type = 'multiline'
    status.par.aligny = 'top'
    status.par.linespacing = 1.12
    _button(panel, 'page_prev', '이전', 662, 574, 90)
    page = _label(panel, 'page_number', '1 / 1', 776, 574, 150, 35, 16, MUTED)
    page.par.alignx = 'center'
    _button(panel, 'page_next', '다음', 948, 574, 90)


def install(parent=None, name='exhibition_control', controller_source=CONTROLLER):
    """Build once, returning a panel. Never open a window or run an action here."""
    workspace = parent if parent is not None else td.op('/project1')
    if workspace.op(name) is not None:
        raise ValueError('이미 같은 이름의 운영 패널이 있습니다: ' + workspace.op(name).path)
    panel = _create(workspace, td.containerCOMP, name)
    try:
        panel.par.w, panel.par.h = WIDTH, HEIGHT
        _color(panel, 'bgcolor', PAPER)
        panel.par.bgalpha = 1
        page = panel.appendCustomPage('운영')
        page.appendPulse('Openpanel', label='운영 화면 열기')
        opener = _create(panel, td.parameterexecuteDAT, 'open_panel')
        opener.par.op = '..'
        opener.par.pars = 'Openpanel'
        opener.par.valuechange = False
        opener.par.onpulse = True
        opener.text = "def onPulse(par):\n    p=parent()\n    p.openViewer(unique=False, borders=True)\n    p.op('controller').module.action('refresh')\n"
        for key, label, default in (
            ('Screena', '교환할 첫 번째 화면', 'capture'),
            ('Screenb', '교환할 두 번째 화면', 'seed'),
        ):
            parameter = page.appendMenu(key, label=label)[0]
            parameter.menuNames, parameter.menuLabels = ROLE_KEYS, ROLE_NAMES
            parameter.default = default
            parameter.val = default
        _create(panel, td.textDAT, 'controller').text = controller_source
        view = _create(panel, td.textDAT, 'view')
        view.text = VIEW
        _card(panel, 'header', 0, 0, WIDTH, 68, INK)
        _label(panel, 'title', '전시 운영', 24, 9, 420, 50, 29, CARD)
        _button(panel, 'act_refresh', '상태 점검', 741, 15, 143, 38)
        _button(panel, 'act_start', '전시 시작', 894, 15, 164, 38, CARD)
        _build_camera_and_displays(panel)
        _build_devices(panel)
        _build_session(panel)
        _build_status(panel)
        clicks = _create(panel, td.panelexecuteDAT, 'clicks')
        clicks.par.panels = ' '.join(n.name for n in panel.children if n.OPType == 'buttonCOMP')
        clicks.par.panelvalue = 'lselect'
        clicks.par.offtoon = True
        clicks.text = PANEL_EVENTS
        ensure_collection_button(panel)
        view.module.set_status(WELCOME)
        for index, node in enumerate(sorted(panel.children, key=lambda child: (child.name == 'act_camera_power', child.name))):
            node.nodeX = index % 7 * 240
            node.nodeY = -(index // 7) * 145
            node.nodeWidth, node.nodeHeight = 180, 95
            node.viewer = False
        siblings = [n.nodeX + n.nodeWidth for n in workspace.children if n != panel]
        panel.nodeX, panel.nodeY = max(siblings, default=0) + 240, 0
        panel.nodeWidth, panel.nodeHeight = 280, 168
        panel.viewer = False
        return panel
    except Exception:
        panel.destroy()
        raise
