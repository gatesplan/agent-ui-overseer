# 치프 도구 MCP 서버(stdio). 패널 서버가 띄우는 치프 세션에만 --mcp-config 로 붙는다
# 환경변수: OVERSEER_DATA(패널 기록 폴더. 작업 기록은 그 안의 work/), OVERSEER_CHIEF(이 세션의 치프 이름),
#          OVERSEER_PROJECTS_ROOT(프로젝트들이 모인 폴더. 없으면 작업 폴더)
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if (ROOT / 'src' / 'project_manager').is_dir():
    sys.path.insert(0, str(ROOT / 'src'))

from project_manager.l0.install_layout import InstallLayout
from project_manager.l0.tab_activity import TabActivity
from project_manager.l0.work_ledger import WorkLedger
from project_manager.l1.work_view import WorkView
from project_manager.l2.agent_kinds import AgentKinds
from project_manager.l2.chief_mcp import ChiefMcp


def main() -> int:
    data = InstallLayout.data()
    chief = os.environ.get('OVERSEER_CHIEF', '').strip()
    if not chief:
        print('OVERSEER_CHIEF 가 없다', file=sys.stderr)
        return 1
    root = os.environ.get('OVERSEER_PROJECTS_ROOT') or os.getcwd()
    ledger = WorkLedger(data / 'work')
    ChiefMcp(ledger, WorkView(ledger, TabActivity(data / 'work', ledger.locked, AgentKinds().process_names())), chief, root).run()
    return 0


if __name__ == '__main__':
    sys.exit(main())
