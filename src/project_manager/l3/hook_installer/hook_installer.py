import shutil
import socket
import sys
import urllib.request
from pathlib import Path

from ...l0.install_layout import InstallLayout
from ...l2.agent_kinds import AgentKinds

PORT = 47310


# 패널 준비 점검 진입점. 에이전트 종류마다 그 CLI 의 준비(전역 훅 등)를 갖추고 점검하며, 패널 공통 준비(훅 실행 파일, 포트)도 본다
# 훅 명령은 이 패키지가 설치된 환경의 python 을 직접 가리킨다
# 사용: overseer-setup [--check | --uninstall]  (저장소에서는 uv run python scripts/setup.py 도 같다)
class HookInstaller:
    def __init__(self, kinds: AgentKinds, layout: InstallLayout | None = None):
        self.kinds = kinds
        self.layout = layout or InstallLayout()
        self.hook = self.layout.hook_command
        self.results: list[tuple[bool, str, str]] = []

    @classmethod
    def main(cls) -> int:
        return cls(AgentKinds()).run(sys.argv[1:])

    def run(self, argv: list[str]) -> int:
        if '--uninstall' in argv:
            self._install(remove=True)
            return 0
        if '--check' not in argv:
            self._install(remove=False)
        self.check()
        failed = [name for ok, name, _ in self.results if not ok]
        if failed:
            print(f'\n실패 {len(failed)}건: {", ".join(failed)}. INSTALL.md 의 문제 해결을 본다')
            return 1
        run = 'overseer' if self.layout.installed else 'uv run overseer'
        print(f'\n준비 완료. 실행: {run}  →  http://127.0.0.1:{PORT}/')
        return 0

    def _install(self, remove: bool) -> None:
        for kind in self.kinds.all():
            done = kind.setup.install(self.hook, remove)
            if done:
                print(done)

    def check(self) -> None:
        self.report(sys.platform == 'win32', 'Windows', sys.platform)
        self.report(all(Path(part).exists() for part in self.hook), '훅 실행 파일', ' '.join(self.hook))

        # 재시작 스크립트(scripts/restart_server.ps1)는 저장소에만 있고 PowerShell 7 을 쓴다
        if not self.layout.installed:
            pwsh = shutil.which('pwsh')
            self.report(bool(pwsh), 'pwsh 명령', pwsh or 'PowerShell 7 설치 필요: winget install Microsoft.PowerShell')

        for kind in self.kinds.all():
            kind.setup.check(self.hook, self.report)

        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/api/tabs', timeout=2):
                self.report(True, f'포트 {PORT}', 'Overseer 가 이미 떠 있다')
        except Exception:
            with socket.socket() as s:
                free = s.connect_ex(('127.0.0.1', PORT)) != 0
            self.report(free, f'포트 {PORT}', '비어 있음' if free else '다른 프로그램이 쓰는 중. overseer --port <다른 번호>')

    def report(self, ok: bool, name: str, detail: str = '') -> bool:
        self.results.append((ok, name, detail))
        print(f"[{'OK' if ok else '실패'}] {name}{f' - {detail}' if detail else ''}", flush=True)
        return ok
