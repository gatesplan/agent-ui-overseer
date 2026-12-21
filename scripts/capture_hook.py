# CLI 훅 실행 스크립트. 저장소에서는 src 를 경로에 올려 쓰고, 설치한 패키지에서는 패키지 안 _assets 에서 불린다
# Claude Code: 전역 설정에 등록되므로(SessionStart, UserPromptSubmit, Stop, StopFailure, Notification) 모든 세션에서 불린다
# agy: 패널이 탭을 띄울 때 붙이는 플러그인에서 `--agent agy` 로 불린다(SessionStart, PreInvocation, Stop)
# 패널이 띄운 세션(OVERSEER_TAB)이 아니면 무거운 import 전에 바로 끝낸다
import os
import sys

TAB = os.environ.get('OVERSEER_TAB')
if not TAB:
    sys.exit(0)

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if (ROOT / 'src' / 'project_manager').is_dir():
    sys.path.insert(0, str(ROOT / 'src'))

from loguru import logger

from project_manager.l0.director_record import DirectorRecord
from project_manager.l0.install_layout import InstallLayout
from project_manager.l0.record_store import RecordStore
from project_manager.l2.agent_kinds import AgentKinds
from project_manager.l2.capture_hook import CaptureHook

# 패널 서버가 자식 세션에 넘기는 값. 기록 폴더, 탭의 프로젝트 폴더
DATA = InstallLayout.data()
PROJECT = os.environ.get('OVERSEER_PROJECT') or None
# 훅을 건 CLI. 없으면 Claude Code(전역 설정에 건 훅)
AGENT = sys.argv[sys.argv.index('--agent') + 1] if '--agent' in sys.argv[:-1] else None


def main() -> int:
    logger.remove()
    logger.add(DATA / 'logs' / 'capture_hook.log', rotation='1 MB', encoding='utf-8')
    # 시간 초과로 끊길 때 어디서 멈췄는지 가르는 두 줄. 진입이 없으면 프로세스가 늦게 떴고, 입력 받음이 없으면 Claude Code 가 입력을 늦게 보냈다
    logger.debug(f"훅 진입: tab={TAB}")
    try:
        hook_input = json.loads(sys.stdin.buffer.read().decode('utf-8') or '{}')
        kind = AgentKinds().get(AGENT)
        event = kind.hooks.read(hook_input)
        logger.debug(f"입력 받음: event={event.name}, session={event.session_id}")
        # 기록 목록은 세션 시작(목록 주입)과 입력(변경 고지) 때만 읽는다
        starts = event.kind in ('start', 'prompt')
        records = RecordStore() if starts else None
        # 디렉터 폴더에서 띄운 세션이면 디렉터의 목표, 기억, 치프 목록도 넣는다. 다른 폴더인지는 CaptureHook 이 가린다
        director = DirectorRecord(DATA / 'director') if starts else None
        out = CaptureHook(DATA / 'captures', kind.hooks, kind.transcript, InstallLayout().protocol,
                          records=records, director=director, agent=kind.name).run(hook_input, TAB, PROJECT)
        if out:
            sys.stdout.buffer.write(out.encode('utf-8'))
    except Exception:
        # 훅 실패가 에이전트 세션을 막으면 안 된다
        logger.exception("hook 실패")
    return 0


if __name__ == '__main__':
    sys.exit(main())
