import json
import os
import subprocess
from pathlib import Path

# 프로젝트 안 패널 폴더. git 에서 스스로 빠진다(폴더 안 .gitignore 의 `*`)
FOLDER = '.overseer'
GITIGNORE = '*\n'
FILE = 'launch.json'


# 프로젝트의 탭 실행 환경. 탭을 열 때 claude 보다 먼저 실행할 한 줄(예: `conda activate py314`)을
# `<프로젝트>/.overseer/launch.json` 에 둔다. 경로가 컴퓨터마다 달라 git 에서 빠지는 폴더에 둔다
class LaunchEnv:
    def __init__(self, project: str | Path):
        self.root = Path(project) / FOLDER
        self.path = self.root / FILE

    # 적어 둔 한 줄. 없으면 빈 문자열
    def command(self) -> str:
        try:
            return str(json.loads(self.path.read_text(encoding='utf-8')).get('command') or '').strip()
        except (OSError, ValueError, AttributeError):
            return ''

    # 한 줄을 저장한다. 비우면 파일을 지워 서버 환경 그대로 띄우게 한다
    def save(self, command: str) -> None:
        command = ' '.join(command.split())
        if not command:
            self.path.unlink(missing_ok=True)
            return
        self.root.mkdir(parents=True, exist_ok=True)
        ignore = self.root / '.gitignore'
        if not ignore.exists():
            ignore.write_text(GITIGNORE, encoding='utf-8')
        self.path.write_text(json.dumps({'command': command}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    # 적어 둔 한 줄을 먼저 실행하고 claude 를 띄우는 배치 파일을 script 에 쓴다. 한 줄은 고치지 않고 그대로 넣는다(따옴표, %PATH% 등)
    # 그 줄이 실패하면 claude 를 띄우지 않고 알린다. cmd 가 읽는 OEM 코드 페이지로 쓴다. 적어 둔 한 줄이 없으면 쓰지 않고 None
    def write_script(self, script: str | Path, claude: list[str]) -> Path | None:
        launch = self.command()
        if not launch:
            return None
        path = Path(script)
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = ['@echo off', f'call {launch}',
                 'if errorlevel 1 (echo [overseer] launch env failed & exit /b 1)',
                 subprocess.list2cmdline(claude)]
        path.write_text('\n'.join(lines) + '\n', encoding='oem' if os.name == 'nt' else 'utf-8', newline='\r\n')
        return path
