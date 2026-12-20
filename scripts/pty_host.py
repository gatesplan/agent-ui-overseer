# 보관 프로세스: 패널 탭들의 claude 터미널을 서버와 따로 열어 둔다. 서버를 다시 띄워도 세션은 끊기지 않는다
# 패널 서버가 켜질 때 없으면 띄운다(서버와 무관한 프로세스로). 손으로 띄울 일은 없다
#   python scripts/pty_host.py --data ~/.overseer
# 연결 정보는 <기록 폴더>/pty_host.json, 로그는 <기록 폴더>/logs/pty_host.log
# 보관 프로세스 쪽 코드(l2/pty_host, l1/pty_session, l0/pty_wire)를 고쳤으면 restart_server.ps1 -Full 로 다시 띄운다
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if (ROOT / 'src' / 'project_manager').is_dir():
    sys.path.insert(0, str(ROOT / 'src'))

from project_manager.l2.pty_host import PtyHost

if __name__ == '__main__':
    PtyHost.main()
