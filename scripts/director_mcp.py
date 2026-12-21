# 디렉터 기록 MCP 서버(stdio). 디렉터 세션에만 --mcp-config 로 붙는다. 패널의 다른 세션에는 overseer_mcp.py 가 붙는다
# 환경변수: OVERSEER_DATA(패널 기록 폴더). 디렉터 기록은 그 안의 director/, 치프에게 맡긴 작업은 work/,
# 카드 처리를 셀 프로젝트는 그 안의 overseer.db 에 남은 탭들
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if (ROOT / 'src' / 'project_manager').is_dir():
    sys.path.insert(0, str(ROOT / 'src'))

from project_manager.l0.director_record import DirectorRecord
from project_manager.l0.install_layout import InstallLayout
from project_manager.l0.panel_store import PanelStore
from project_manager.l0.tab_activity import TabActivity
from project_manager.l0.work_ledger import WorkLedger
from project_manager.l1.reaction_stats import ReactionStats
from project_manager.l1.work_view import WorkView
from project_manager.l2.agent_kinds import AgentKinds
from project_manager.l2.director_mcp import DirectorMcp


def main() -> int:
    data = InstallLayout.data()
    kinds = AgentKinds()
    # 치프는 기본 종류로 띄운다. 치프 설정의 에포트는 그 CLI 의 단계만 받는다
    record = DirectorRecord(data / 'director', kinds.get().account.efforts())
    store = PanelStore(data / 'overseer.db')
    stats = ReactionStats(record, lambda: [t['cwd'] for t in store.tabs()])
    work = WorkLedger(data / 'work')
    DirectorMcp(record, stats, work, WorkView(work, TabActivity(data / 'work', work.locked, kinds.process_names()))).run()
    return 0


if __name__ == '__main__':
    sys.exit(main())
