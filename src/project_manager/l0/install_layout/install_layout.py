import os
import sys
from pathlib import Path

# 설치한 패키지 안에서 화면, 규약, 실행 스크립트가 놓이는 폴더. wheel 을 만들 때 저장소의 것을 여기로 옮겨 담는다(pyproject)
ASSETS = '_assets'
# 이 컴퓨터의 패널 기록 폴더. 환경변수 OVERSEER_DATA 가 있으면 그것
DATA = Path.home() / '.overseer'


# overseer 가 놓인 자리. 저장소에서 바로 돌 때와 설치한 패키지로 돌 때 화면, 규약, 실행 스크립트, 기록 폴더의 위치가 다르다
# 설치한 패키지면 패키지 안 _assets, 아니면 저장소의 web/, docs/, scripts/
class InstallLayout:
    def __init__(self, package: str | Path | None = None):
        self.package = Path(package) if package else Path(__file__).resolve().parents[2]
        self.installed = (self.package / ASSETS).is_dir()
        self.root = self.package / ASSETS if self.installed else self.package.parents[1]

    @property
    def web(self) -> Path:
        return self.root / 'web'

    # 패널 세션에 넣는 사안 출력 규약
    @property
    def protocol(self) -> Path:
        return self.root / ('item-protocol.md' if self.installed else 'docs/item-protocol.md')

    # 치프 세션과 태스크 세션에 넣는 규약. 사안 카드 대신 맡긴 쪽에 보고한다
    @property
    def chief_protocol(self) -> Path:
        return self.root / ('chief-protocol.md' if self.installed else 'docs/chief-protocol.md')

    @property
    def task_protocol(self) -> Path:
        return self.root / ('task-protocol.md' if self.installed else 'docs/task-protocol.md')

    # CLI 훅으로 거는 실행 스크립트
    @property
    def hook_script(self) -> Path:
        return self.root / 'scripts' / 'capture_hook.py'

    # 훅 스크립트를 띄우는 명령 [python, 스크립트]. 이 패키지가 설치된 환경의 python 을 직접 가리킨다
    # 화면 없는 pythonw 로 돌고 있어도 python 으로 건다. 훅의 출력을 CLI 가 읽는다
    @property
    def hook_command(self) -> list[str]:
        exe = Path(sys.executable)
        python = exe.with_name('python.exe') if exe.name.lower() == 'pythonw.exe' else exe
        return [str(python), str(self.hook_script)]

    # 패널 세션에 붙이는 결정 아카이브 조회 MCP 서버
    @property
    def mcp_script(self) -> Path:
        return self.root / 'scripts' / 'overseer_mcp.py'

    # 디렉터 세션에만 붙이는 디렉터 기록 MCP 서버
    @property
    def director_mcp_script(self) -> Path:
        return self.root / 'scripts' / 'director_mcp.py'

    # 치프 세션에만 붙이는 치프 도구 MCP 서버
    @property
    def chief_mcp_script(self) -> Path:
        return self.root / 'scripts' / 'chief_mcp.py'

    # 탭들의 claude 터미널을 서버와 따로 열어 두는 보관 프로세스. 서버가 켜질 때 없으면 띄운다
    @property
    def pty_host_script(self) -> Path:
        return self.root / 'scripts' / 'pty_host.py'

    # 프로젝트 에이전트가 PyTorch 모델의 도면을 남길 때 쓰는 기록기. 패널은 실행하지 않고 자리만 알려 준다
    @property
    def nn_recorder(self) -> Path:
        return self.root / 'scripts' / 'nn_record.py'

    # 이 컴퓨터의 패널 기록 폴더(탭, 캡처, 로그). 환경변수 OVERSEER_DATA, 없으면 ~/.overseer
    @staticmethod
    def data() -> Path:
        return Path(os.environ.get('OVERSEER_DATA') or DATA)
