"""Open the operator panel from the Windows exhibition PC."""
from pathlib import Path
import os
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'TouchDesigner/td_pipeline'))
from bridge import command, request


def verify_bridge(toe):
    import psutil
    health=request('/health')
    if not (health.get('ok') and health.get('enabled') and health.get('service')=='mactd-bridge'):
        raise RuntimeError('전시용 로컬 연결 상태를 확인하세요.')
    owners={c.pid for c in psutil.net_connections(kind='tcp') if c.laddr and c.laddr.port==9980 and c.status=='LISTEN' and c.pid}
    if len(owners)!=1:raise RuntimeError('전시 프로젝트의 로컬 연결을 찾을 수 없습니다.')
    proc=psutil.Process(owners.pop())
    if proc.name().lower()!='touchdesigner.exe':
        raise RuntimeError('9980 포트를 다른 프로그램이 사용하고 있습니다.')
    projects=[Path(a).resolve() for a in proc.cmdline()[1:] if a.lower().endswith('.toe')]
    if projects and toe.resolve() not in projects:
        raise RuntimeError('다른 TouchDesigner 프로젝트가 열려 있습니다. CA_final_Windows.toe를 열어 주세요.')
    result=command('get_operator',path='/project1/exhibition_control')
    if result.get('operator',{}).get('path')!='/project1/exhibition_control':
        raise RuntimeError('이 송출본에 전시 운영 씬이 없습니다.')


def main():
    toe=ROOT/'TouchDesigner/CA_final_Windows.toe'
    try:
        request('/health')
    except OSError:
        import psutil
        existing=any((p.info['name'] or '').lower()=='touchdesigner.exe' and any(
            str(a).lower()==str(toe).lower() for a in p.info['cmdline'] or [])
            for p in psutil.process_iter(['name','cmdline']))
        if not existing:
            exe=Path(os.environ['ProgramFiles'])/'Derivative/TouchDesigner/bin/TouchDesigner.exe'
            subprocess.Popen([str(exe),str(toe)],cwd=toe.parent)
        deadline=time.monotonic()+100
        while time.monotonic()<deadline:
            try:
                request('/health')
                break
            except OSError:
                time.sleep(.5)
        else:raise RuntimeError('TouchDesigner 운영 연결을 열 수 없습니다.')
    verify_bridge(toe)
    command('pulse_parameter',path='/project1/exhibition_control',parameter='Openpanel')


if __name__=='__main__':
    try:main()
    except Exception as exc:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0,str(exc),'전시 운영',16)
        sys.exit(1)
