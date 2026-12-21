import shutil
import subprocess
from collections.abc import Callable
from typing import override

from .....l0.agent_setup import AgentSetup


# 준비 점검의 Antigravity CLI(agy) 구현
# 패널 훅은 탭을 띄울 때마다 붙이므로(AgyLaunch) 전역 설정에 걸 것이 없다. 점검은 agy 명령이 있는지만 본다
# agy 는 고를 수 있는 에이전트일 뿐이라 없어도 점검을 실패로 치지 않는다
class AgySetup(AgentSetup):
    # command: agy 실행 명령
    def __init__(self, command: str = 'agy'):
        self.command = command

    @override
    def install(self, hook: list[str], remove: bool) -> str:
        return ''

    @override
    def check(self, hook: list[str], report: Callable[[bool, str, str], bool]) -> None:
        exe = shutil.which(self.command)
        if not exe:
            report(True, f'{self.command} 명령', '없음. agy 탭을 쓸 때만 필요하다')
            return
        try:
            version = subprocess.run([exe, '--version'], capture_output=True, encoding='utf-8', errors='replace',
                                     timeout=30, stdin=subprocess.DEVNULL).stdout.strip()
        except (OSError, subprocess.TimeoutExpired) as e:
            report(False, f'{self.command} 실행', str(e))
            return
        report(bool(version), f'{self.command} 명령', f'{exe} ({version or "판을 읽지 못함"})')
