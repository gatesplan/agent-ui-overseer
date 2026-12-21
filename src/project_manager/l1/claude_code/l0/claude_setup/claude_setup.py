import json
import os
import re
import shutil
import subprocess
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import override

from .....l0.agent_setup import AgentSetup
from .....l0.install_layout import InstallLayout

SETTINGS = Path.home() / '.claude' / 'settings.json'
EVENTS = ('SessionStart', 'UserPromptSubmit', 'Stop', 'StopFailure', 'Notification')
# 예전에 걸던 훅. 다시 등록할 때 우리 것을 지운다. 권한 확인은 터미널에서 답하고 화면은 Notification 으로 알린다
RETIRED = ('PermissionRequest',)
# API 오류로 끝난 턴의 훅(StopFailure)이 생긴 Claude Code 판. 그 전 판은 모르는 훅 이름이 있으면 설정 파일 전체를 무시한다
STOP_FAILURE_SINCE = (2, 1, 78)
# 훅 시간 제한(초). 부하가 크면 python 이 뜨고 import 를 마치는 데만 10초를 넘긴 적이 있다. 넘기면 그 턴이 패널에서 빠진다
TIMEOUT = 30
# 훅 명령에 들어 있으면 우리 훅이다
HOOK_MARK = 'capture_hook.py'


# 패널과 함께 쓸 준비의 Claude Code 구현. 전역 설정(~/.claude/settings.json)에 패널 훅을 걸고 풀며, 걸린 훅이 제대로 도는지 점검한다
# 훅은 패널이 띄운 세션(OVERSEER_TAB)에서만 동작한다. 훅 명령은 이 패키지가 설치된 환경의 python 을 직접 가리킨다
class ClaudeSetup(AgentSetup):
    def __init__(self, settings: Path = SETTINGS):
        self.settings = settings
        self._version: tuple[int, ...] | None = None

    # 이 컴퓨터의 Claude Code 판. 모르면 빈 튜플
    def claude_version(self) -> tuple[int, ...]:
        if self._version is None:
            self._version = ()
            try:
                out = subprocess.run('claude --version', shell=True, capture_output=True, text=True, timeout=60)
                m = re.search(r'(\d+)\.(\d+)\.(\d+)', out.stdout or '')
                if m:
                    self._version = tuple(int(x) for x in m.groups())
            except (OSError, subprocess.TimeoutExpired):
                pass
        return self._version

    # 걸 훅. StopFailure 는 그 훅을 아는 판에만 건다. 판을 모르면 걸지 않는다
    def events(self) -> tuple[str, ...]:
        if self.claude_version() >= STOP_FAILURE_SINCE:
            return EVENTS
        return tuple(e for e in EVENTS if e != 'StopFailure')

    @override
    def install(self, hook: list[str], remove: bool) -> str:
        self.write_hooks(hook, remove)
        if remove:
            return f'훅 제거: {self.settings}'
        return f'훅 등록: {self.settings} ({", ".join(self.events())}). 이전 설정: settings.json.bak-overseer'

    @staticmethod
    def ours(group: dict) -> bool:
        return any(HOOK_MARK in h.get('command', '') for h in group.get('hooks', []))

    def load_settings(self) -> dict:
        return json.loads(self.settings.read_text(encoding='utf-8')) if self.settings.exists() else {}

    # 전역 설정에 훅을 한 벌만 남긴다. remove 면 우리 것만 지운다. 고치기 전 설정은 settings.json.bak-overseer 로 남긴다
    # 이 판에 걸지 않는 훅(StopFailure)과 예전에 걸던 훅(RETIRED)도 우리 것이 있으면 지운다
    def write_hooks(self, hook: list[str], remove: bool) -> None:
        settings = self.load_settings()
        if self.settings.exists():
            shutil.copy2(self.settings, self.settings.with_name('settings.json.bak-overseer'))
        hooks = settings.setdefault('hooks', {})
        command = ' '.join(f'"{part}"' for part in hook)
        events = () if remove else self.events()
        for event in EVENTS + RETIRED:
            groups = [g for g in hooks.get(event, []) if not self.ours(g)]
            if event in events:
                groups.append({'hooks': [{'type': 'command', 'command': command, 'timeout': TIMEOUT}]})
            if groups:
                hooks[event] = groups
            else:
                hooks.pop(event, None)
        if not hooks:
            settings.pop('hooks')
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    @override
    def check(self, hook: list[str], report: Callable[[bool, str, str], bool]) -> None:
        claude = shutil.which('claude')
        if report(bool(claude), 'claude 명령', claude or 'Claude Code CLI 설치 필요: https://docs.claude.com/claude-code'):
            try:
                out = subprocess.run('claude --version', shell=True, capture_output=True, text=True, timeout=60)
                report(out.returncode == 0, 'claude 실행', out.stdout.strip() or out.stderr.strip())
            except subprocess.TimeoutExpired:
                report(False, 'claude 실행', '응답 없음')

        registered = self.load_settings().get('hooks', {})
        # 빠졌거나 예전 시간 제한(10초)으로 걸린 훅. overseer-setup 을 다시 실행해야 바뀐다
        missing = [e for e in self.events() if not any(
            self.ours(g) and all(h.get('timeout') == TIMEOUT for h in g.get('hooks', []))
            for g in registered.get(e, []))]
        report(not missing, '전역 훅 등록', f'빠졌거나 예전 설정: {", ".join(missing)}' if missing else str(self.settings))

        if all(Path(part).exists() for part in hook):
            # 패널 세션이 아니면 아무것도 하지 않고 끝나야 한다
            idle = self.run_hook(hook, {'hook_event_name': 'Stop'}, None)
            report(idle.returncode == 0 and not idle.stdout, '훅: 패널 밖 세션은 무시', '')
            # 패널 세션이면 규약을 주입하고 기록을 남긴다
            tab = f'setup-{uuid.uuid4().hex[:6]}'
            start = self.run_hook(hook, {'hook_event_name': 'SessionStart', 'session_id': 'setup', 'source': 'startup'}, tab)
            report('사안' in start.stdout.decode('utf-8', 'replace'), '훅: 사안 규약 주입', '')
            self.run_hook(hook, {'hook_event_name': 'Stop', 'session_id': 'setup', 'last_assistant_message': '### [보고] 점검'}, tab)
            record = InstallLayout.data() / 'captures' / f'{tab}.jsonl'
            rows = record.read_text(encoding='utf-8').splitlines() if record.exists() else []
            report(len(rows) == 2 and '"점검"' in rows[-1], '훅: 기록', str(record))
            record.unlink(missing_ok=True)

    @staticmethod
    def run_hook(hook: list[str], payload: dict, tab: str | None) -> subprocess.CompletedProcess:
        # 패널 탭 안에서 점검해도 그 탭의 프로젝트에 점검 세션이 생기지 않게 탭 표식을 모두 걷어 낸다
        env = {k: v for k, v in os.environ.items() if k not in ('OVERSEER_TAB', 'OVERSEER_PROJECT')}
        if tab:
            env['OVERSEER_TAB'] = tab
        return subprocess.run(hook, input=json.dumps(payload).encode('utf-8'), capture_output=True, env=env, timeout=30)
