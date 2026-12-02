"""Callbacks for exhibition_control/controller. Runs only on a click or during that operation."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from uuid import uuid4

LIVE = Path(project.folder).parent / 'live_distribution'
if str(LIVE) not in sys.path:
    sys.path.insert(0,str(LIVE))
import operator_settings as settings
from runtime_paths import python_path

ROLE = {'capture':'카메라','seed':'시드','glyph':'글리프'}
job = None
session_change = None
confirmation = None
last_service = {}
identifying = {}
startup = None
resume_camera_collection = False
camera_started = None
camera_check_pending = False


def panel():
    return me.parent()


def note(message):
    panel().op('view').module.set_status(str(message))


def later(function, milliseconds=350):
    run(f"op({me.path!r}).module.{function}()",delayMilliSeconds=milliseconds,wallTime=True)


def seg():
    return op('/project1/segmentation')


def ca():
    return op('/project1/glyph_grid_system')


def engine():
    return ca().op('rgb_ca_runtime').module


def dbpath():
    return settings.database(LIVE)


def query(sql, args=()):
    with closing(sqlite3.connect(dbpath().as_uri()+'?mode=ro',uri=True,timeout=.08)) as conn:
        return conn.execute(sql,args).fetchall()


def active_id():
    e=engine()
    if e.active:
        return e.active['observation_id']
    displaying=query("SELECT id FROM events WHERE status='displaying' ORDER BY rowid LIMIT 1")
    if displaying:return displaying[0][0]
    if e.last_event:
        ident=e.last_event['observation_id']
        if query("SELECT 1 FROM events WHERE id=? AND status='print_ready'",(ident,)):
            return ident
    return None


def flags_ok():
    for path in ('/project1/test_only_preview_archive','/project1/final_pipeline/test_only_preview_archive'):
        node=op(path)
        if node is not None and node.par.active.eval():
            raise ValueError('자동 미리보기 보관이 켜져 있습니다. 전시 모드에서 꺼 주세요.')


def same_queue():
    if engine().paths()[0].resolve()!=dbpath().resolve():
        raise ValueError('현재 CA와 운영 패널의 회차가 다릅니다. Windows 전시 송출본을 확인하세요.')
    if not dbpath().is_file():
        raise ValueError('현재 전시 회차 DB가 없습니다.')


def begin(script, action, callback, extra=()):
    global job
    path=dbpath().parent/('.operator-'+uuid4().hex+'.json')
    args=[str(python_path()),'-B','-X','utf8',str(LIVE/script),action,'--db',str(dbpath()),'--result',str(path),*extra]
    child=subprocess.Popen(args,cwd=LIVE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                           creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    job=(child,path,callback)
    later('poll')


def service(action, callback, extra=()):
    begin('operator_services.py',action,callback,extra)


def poll():
    global job,last_service
    if job is None:return
    child,path,callback=job
    if child.poll() is None:
        later('poll');return
    job=None
    try:
        if not path.is_file():
            raise RuntimeError(f'운영 도우미가 결과를 남기지 않았습니다 (코드 {child.returncode}).')
        result=json.loads(path.read_text(encoding='utf8'))
        if 'usb' in result:last_service=result
        if not result.get('ok'):raise RuntimeError(result.get('message','운영 동작 실패'))
        callback(result)
    except Exception as exc:
        fail(exc)
    finally:
        path.unlink(missing_ok=True)


def display_summary():
    rows=[]
    for role,label in ROLE.items():
        node=op('/exhibition_displays/'+role)
        rows.append((node.par.y.eval(),node.par.x.eval(),label,node.par.w.eval(),node.par.h.eval()))
    return '\n'.join(f'{name}   {w}×{h}   ({x}, {y})' for y,x,name,w,h in sorted(rows))


def verify_screens():
    import ctypes
    from ctypes import wintypes
    rectangles=[]
    callback=ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HANDLE,wintypes.HDC,ctypes.POINTER(wintypes.RECT),wintypes.LPARAM)
    @callback
    def monitor(handle,dc,rect,data):
        r=rect.contents
        rectangles.append((r.left,r.top,r.right,r.bottom))
        return True
    if not ctypes.windll.user32.EnumDisplayMonitors(None,None,monitor,0) or len(rectangles)!=3:
        raise ValueError(f'Windows 확장 화면 {len(rectangles)}개 감지 · 세 모니터의 연결을 확인하세요.')
    left=min(r[0] for r in rectangles);bottom=max(r[3] for r in rectangles)
    actual=sorted([x-left,bottom-y2,x2-x,y2-y] for x,y,x2,y2 in rectangles)
    if actual!=sorted(route_settings().values()):
        raise ValueError('Windows 화면 배치와 송출 좌표가 다릅니다. Windows 디스플레이 설정을 확인하세요.')


def show_status(result):
    usb=result['usb'];pi=result['pi']
    data=seg().op('input_runtime').module
    camera_live=bool(seg().par.Enable.eval() and data.last_good and time.monotonic()-data.last_good<3)
    n=query("SELECT count(*) FROM events WHERE status IN ('queued','displaying','print_ready')")[0][0]
    latest=query("SELECT rowid FROM events WHERE status='print_transferred' ORDER BY rowid DESC LIMIT 1")
    current=query("SELECT rowid FROM events WHERE status='displaying' ORDER BY rowid LIMIT 1")
    printer='전송 중' if usb['state']=='usb_test_sending' else '연속 출력 대기' if usb['matches_db'] and usb['running'] else '정지'
    if usb['unresolved']:printer=f"확인할 작업 {usb['unresolved']}건"
    cam='프레임 수신 중' if camera_live else '프레임 대기'
    where='글리프 생성 · ID '+str(current[0][0]) if current else '다음 관객 대기'
    note(f"{where}\n카메라  {cam} · {seg().par.Observe.eval():g}초\n출력 대기 포함  {n}명\n프린터  {printer}\n마지막 전송  "+(f'ID {latest[0][0]}' if latest else '없음')+
         '\nPi  '+('연결됨' if pi['connected'] and pi['matches_db'] else '연결 확인 필요')+'\n'+pi['url'])


def printer_details(result):
    u=result['usb']
    attached={True:'연결됨',False:'연결 확인',None:'확인 불가'}[u.get('attached')]
    output='줄 전송 중' if u['state']=='usb_test_sending' else '연속 인쇄 켜짐' if u['running'] and u['matches_db'] else '정지'
    position='확인 필요' if u['position'] is None else f"{u['position']}도트"
    note(f"LQ-2090H   {attached}\n{output}\n저장된 용지 위치  {position}\n미해결 전송  {u['unresolved']}건\n"+
         (str(u.get('error') or '') or '시험 인쇄와 용지 정렬은 연속 인쇄를 멈춘 뒤 사용할 수 있습니다.'))


def pi_details(result):
    p=result['pi']
    note('Pi 글리프 이력\n'+('표시 서버 정상' if p['healthy'] and p['matches_db'] else '표시 서버 확인 필요')+
         '\n'+('Pi 접속 확인' if p['connected'] else 'Pi에서 아래 주소를 열어 주세요.')+'\n'+p['url'])


def route_settings():
    routing={}
    for role in ROLE:
        node=op('/exhibition_displays/'+role)
        routing[role]=[int(getattr(node.par,k).eval()) for k in ('x','y','w','h')]
    return routing


def apply_routing(routing):
    verify_screens()
    if set(routing)!=set(ROLE):raise ValueError('세 화면의 저장 위치를 확인하세요.')
    old=route_settings()
    if sorted(old.values())!=sorted(routing.values()):
        raise ValueError('Windows 모니터 배치가 달라졌습니다. 디스플레이 설정을 확인하세요.')
    for role,coords in routing.items():
        for k,val in zip(('x','y','w','h'),coords):
            getattr(op('/exhibition_displays/'+role).par,k).val=val


def resume_collection():
    s = seg()
    if not s.par.Enable.eval() or s.par.Inputsource.eval() != 'camera':
        note('먼저 ‘카메라 켜기’를 누른 뒤 관객 접수를 재개하세요.')
        return
    received = s.op('input_runtime').module.last_good
    if not received or time.monotonic() - received >= 3:
        note('카메라 프레임을 기다리는 중입니다. LIVE 표시 후 ‘관객 접수 재개’를 눌러 주세요.')
        return
    ca().store('operator_queue_hold', False)
    ca().par.Runrgbca = True
    s.par.Collect = True
    if s.op('collection_status').text.startswith('FULL'):
        note('관객 접수 켜짐 · 대기열이 가득 찼습니다. 자리가 나면 측정을 재개합니다.')
    else:
        note('관객 접수를 재개했습니다.')


def toggle_camera():
    global resume_camera_collection, camera_started, camera_check_pending
    source = seg().par
    if source.Enable.eval() and source.Inputsource.eval() == 'camera':
        resume_camera_collection = bool(source.Collect.eval() and ca().par.Runrgbca.eval())
        source.Collect = False
        source.Enable = False
        note('카메라를 껐습니다.')
        return
    resume = resume_camera_collection and bool(ca().par.Runrgbca.eval())
    source.Collect = resume
    source.Inputsource = 'camera'
    camera_started = time.monotonic()
    source.Enable = True
    resume_camera_collection = False
    note('카메라를 켜는 중입니다.\n' +
         ('관객 인식을 재개합니다.' if resume else '미리보기 모드 · 관객 접수 꺼짐') +
         '\n‘깊이 화면’에서 영상을 확인하세요.')
    if not camera_check_pending:
        later('check_camera',500)
        camera_check_pending = True


def check_camera():
    global camera_started, camera_check_pending
    if camera_started is not None:
        s = seg()
        now = time.monotonic()
        received = s.op('input_runtime').module.last_good
        if s.par.Enable.eval() and received > camera_started and now-received < 3:
            mode = '관객 접수 켜짐' if s.par.Collect.eval() else '미리보기 · 관객 접수 꺼짐'
            note('카메라 프레임 수신 확인\n' + mode +
                 '\n사람이 들어오면 깊이 화면에 실루엣이 나타납니다.')
        elif not s.par.Enable.eval() or now-camera_started >= 35:
            note('카메라 첫 프레임 수신 실패\n' + s.op('input_status').text +
                 '\nUSB 웹캠 연결 후 상태 점검을 눌러 주세요.')
        else:
            later('check_camera',500)
            return
    camera_started = None
    camera_check_pending = False


def start_done(result):
    global startup, resume_camera_collection
    resume_camera_collection = False
    # Collection is enabled last, after USB / history services have selected this DB.
    if not op('/perform').isOpen:op('/perform').par.winopen.pulse()
    if not seg().par.Enable.eval() or not seg().op('input_runtime').module.last_good:
        seg().par.Collect=False
    ca().store('operator_queue_hold',False)
    ca().par.Runrgbca=True
    seg().par.Enable=True
    startup=dict(deadline=time.monotonic()+35,result=result)
    check_start()


def check_start():
    global startup
    s=seg();inp=s.op('input_runtime').module
    if s.par.Enable.eval() and inp.last_good and time.monotonic()-inp.last_good<3:
        result=startup['result'];startup=None
        s.par.Collect=True;show_status(result)
    elif not s.par.Enable.eval() or time.monotonic()>startup['deadline']:
        startup=None
        note('카메라 프레임 확인 필요\n'+s.op('input_status').text+'\n프린터 세부 상태도 확인하세요.')
    else:
        note('카메라 첫 프레임을 기다립니다.');later('check_start',600)


def confirmed(key, prompt):
    global confirmation
    now=time.monotonic()
    if confirmation and confirmation[0]==key and now<confirmation[1]:
        confirmation=None;return True
    confirmation=(key,now+15)
    note(prompt+'\n15초 안에 같은 버튼을 다시 누르면 실행합니다.')
    return False


def release():
    global session_change
    state=session_change
    if state:
        ca().store('operator_queue_hold',False)
        seg().par.Collect=state['collect']
    session_change=None
    return state


def fail(exc):
    state=release()
    if state and state.get('backup'):
        seg().par.Collect=False
        note('새 회차 보관 및 초기화 완료\n보관본  '+Path(state['backup']).name+
             '\n관객 접수 일시정지 · ‘관객 접수 재개’를 눌러 주세요.\n'+str(exc))
        return
    extra='\n연속 인쇄 상태를 확인하세요.' if state else ''
    note('확인 필요\n'+str(exc)+extra)


def prepare_change(kind):
    global session_change
    same_queue();flags_ok()
    if not confirmed(kind,'대기 출력만 취소합니다. 현재 작품은 끝까지 출력합니다.' if kind=='clear' else
                          '현재 작품 출력 후 회차를 보관하고 관객 ID 1과 빈 Pi 이력으로 시작합니다.'):
        return
    ident=active_id()
    if ident and not ca().par.Runrgbca.eval():
        raise ValueError('진행 중인 관객이 일시정지 상태입니다. 전시를 재개한 뒤 실행하세요.')
    if 'operator_queue_hold' not in ca().op('rgb_ca_runtime').text:
        raise RuntimeError('대기열 제어가 설치된 Windows 송출본이 필요합니다.')
    session_change=dict(kind=kind,ident=ident,collect=bool(seg().par.Collect.eval()),started=time.monotonic(),
                        last_good=seg().op('input_runtime').module.last_good,frames=0)
    ca().store('operator_queue_hold',True)
    seg().par.Collect=False
    note('새 관객 접수를 잠시 멈추고 현재 관객과 프린터 상태를 확인합니다.')
    service('stop',stopped_for_clear)


def stopped_for_clear(result):
    if not result['usb']['boundary']:raise RuntimeError('프린터가 줄을 마무리하는 중입니다.')
    session_change['printing']=result['was_running']
    if session_change['ident'] and not session_change['printing']:
        raise ValueError('현재 관객을 마무리하려면 먼저 연속 인쇄를 시작하세요.')
    wait_camera()


def wait_camera():
    try:
        state=session_change
        inp=seg().op('input_runtime').module
        if seg().par.Enable.eval() and inp.was_enabled:
            if inp.last_good!=state['last_good']:
                state['frames']+=1
                state['last_good']=inp.last_good
            if state['frames']<2:
                if time.monotonic()-state['started']>215:raise TimeoutError('카메라 응답이 멈췄습니다.')
                later('wait_camera');return
        args=['--current',state['ident']] if state['ident'] else []
        begin('operator_admin.py','clear',cleared,args)
    except Exception as exc:fail(exc)


def cleared(result):
    state=session_change
    state['cancelled']=result['ready_cleared']+result['queued_cleared']
    state['protected']=[p['id'] for p in result['protected']]
    if state['protected']:
        if not state['printing']:raise RuntimeError('진행 중인 관객의 인쇄 상태를 확인하세요.')
        note('진행 중인 관객이 글리프 생성과 한 줄 출력을 마칠 때까지 기다립니다.')
        state['deadline']=time.monotonic()+240
        service('print-start',lambda unused:wait_receipt())
    else:after_receipt()


def wait_receipt():
    try:
        state=session_change
        for ident in state['protected']:
            rows=query('SELECT status FROM events WHERE id=?',(ident,))
            if rows!=[('print_transferred',)]:
                if time.monotonic()>state['deadline']:
                    raise TimeoutError('현재 관객의 인쇄 영수증이 아직 없습니다.')
                later('wait_receipt',500);return
        after_receipt()
    except Exception as exc:fail(exc)


def after_receipt():
    state=session_change
    if state['kind']=='new':
        service('stop',lambda r:begin('operator_admin.py','new',reset_done) if r['usb']['boundary'] else fail('프린터 상태를 확인하세요.'))
    elif state['printing']:
        service('print-start',lambda r:finished())
    else:finished()


def reset_done(result):
    global resume_camera_collection
    resume_camera_collection = False
    session_change['backup']=result['backup']
    e=engine()
    e.active=None;e.records=[];e.last_event=None;e.queue_revision=None;e.last_poll=0;e.shown=-1
    e.queue_info={};e.elapsed=0
    visual=op('/project1/final_pipeline')
    for key in ('drawn_final','seed_selected'):visual.store(key,None)
    v=visual.op('visual_runtime').module
    v.last_event_view=None;v.idle_event=None
    v.confirmed_number.cache_clear();v.capture_thumbnail.cache_clear()
    if v.gallery is not None:
        v.gallery.event_keys.clear();v.gallery.last_rows=None
    op('/project1/pi_glyph_display').store('operator_history_epoch',result['epoch'])
    pi=op('/project1/pi_glyph_display/display_runtime').module
    pi.last_snapshot_key=None;pi.replay_key=None;pi.replay_cache=None;pi.replay_start=None
    pi.audience_number.cache_clear()
    if session_change['printing']:
        service('print-start',lambda r:finished(),['--reset-cursor'])
    else:
        # The next start must disregard an old adopted --after floor, even if no
        # sender was running when the reset finished.
        cursor=dbpath().parent/'operator_usb_cursor.json'
        cursor.unlink(missing_ok=True)
        finished()


def finished():
    state=release()
    note('새 회차 준비 완료 · 다음 관객 ID 1\n보관본  '+Path(state['backup']).name
         if state['kind']=='new' else f"대기 {state['cancelled']}건을 비웠습니다. 다음 관객 번호는 이어집니다.")


def swap():
    a=str(panel().par.Screena.eval());b=str(panel().par.Screenb.eval())
    if a==b or a not in ROLE or b not in ROLE:raise ValueError('서로 다른 두 화면을 선택하세요.')
    routing=route_settings();routing[a],routing[b]=routing[b],routing[a]
    apply_routing(routing);settings.update(LIVE,routing=routing)
    note('위치를 교환했습니다.\n'+display_summary())


def identify():
    if identifying:return
    for role,label in ROLE.items():
        tile=op('/exhibition_displays/'+role)
        if tile.op('operator_identify') is not None:raise ValueError('이전 화면 식별이 아직 끝나지 않았습니다.')
    later('restore_tiles',1800)
    for role,label in ROLE.items():
        tile=op('/exhibition_displays/'+role)
        overlay=tile.create(textTOP,'operator_identify')
        identifying[role]=(tile.par.top.val,overlay)
        overlay.par.text=label;overlay.par.fontsizex=85;overlay.par.resolutionw=1280;overlay.par.resolutionh=720
        tile.par.top=overlay
    note('각 화면에 역할 이름을 잠시 표시합니다.')


def restore_tiles():
    for role,(original,overlay) in identifying.items():
        tile=op('/exhibition_displays/'+role)
        if tile.par.top.eval()==overlay:tile.par.top=original
        overlay.destroy()
    identifying.clear()


def action(key):
    global confirmation, camera_started
    try:
        if key=='refresh':
            from operator_scene import ensure_collection_button
            ensure_collection_button(panel())
        if job is not None or session_change is not None or startup is not None:
            note('앞서 누른 작업을 처리하고 있습니다.');return
        # A new panel action owns the status area, including a second power click.
        camera_started = None
        if confirmation and confirmation[0]!=key:confirmation=None
        if key.startswith('observe:'):
            seconds=float(key.split(':',1)[1])
            if not 3.5<=seconds<=5:raise ValueError('인식 시간 범위는 3.5~5초입니다.')
            seg().par.Observe=seconds
            settings.update(LIVE,observe=seconds)
            note(f'카메라 인식 시간  {seg().par.Observe.eval():g}초');return
        if key=='camera-power':
            toggle_camera();return
        if key=='camera':
            op('/project1/final_pipeline/out_capture').openViewer()
            note('깊이·사람 마스크 미리보기\n인식 시간은 카메라 행에서 조정합니다.');return
        if key=='displays':verify_screens();note('Windows 확장 화면 3개 연결\n'+display_summary());return
        if key=='find':identify();return
        if key=='swap':swap();return
        same_queue()
        if key=='resume-collection':
            resume_collection();return
        if key in ('clear','new'):prepare_change(key);return
        if key=='start':
            flags_ok()
            verify_screens()
            if seg().par.Inputsource.eval()!='camera':raise ValueError('카메라 입력을 선택하세요.')
            config=settings.read(LIVE)
            if not seg().par.Enable.eval():seg().par.Observe=float(config.get('observe',4.5))
            if config.get('routing'):apply_routing(config['routing'])
            service('start',start_done);return
        if key=='preview':
            begin('operator_admin.py','preview',lambda r:(os.startfile(r['path']),note(f"ID {r['number']} 인쇄 도안")))
            return
        if key in ('test','align'):
            prompt='연속 인쇄를 멈춘 상태에서 시험 한 줄을 인쇄합니다.' if key=='test' else '연속 인쇄를 멈추고 종이를 첫 인쇄 위치에 맞췄는지 확인하세요.'
            if confirmed(key,prompt):
                service('test-row' if key=='test' else 'align',lambda r:note('시험 한 줄 전송 완료' if key=='test' else '용지 첫 위치 등록 완료'),
                        ['--confirm','--request-id',str(uuid4())])
            return
        commands={'refresh':'status','pi':'status','printer':'status','reconnect':'pi-start','print-start':'print-start','print-stop':'stop'}
        if key not in commands:raise ValueError('등록되지 않은 운영 동작입니다.')
        cb=pi_details if key in ('pi','reconnect') else printer_details if key in ('printer','print-start','print-stop') else show_status
        service(commands[key],cb)
    except Exception as exc:fail(exc)
