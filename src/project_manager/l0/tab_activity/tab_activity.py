import json
import os
import re
import subprocess
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from pathlib import Path

# 셸 명령이 아닌 것: 콘솔 호스트. CLI 자신과 그 도우미는 만들 때 받는다
HOST_NAMES = frozenset({'conhost.exe'})
# 명령 줄에 이 글이 있으면 MCP 서버로 보고 그 아래까지 뺀다
MCP_MARK = 'mcp'
# Claude Code 의 Bash 도구가 감싸 띄운 명령에서 실제 명령 부분
BASH_EVAL = re.compile(r"\{ eval '(.*)' < /dev/null; \}", re.S)
# 화면 한 줄에 넣는 명령 길이
CLIP = 200
# 프로세스 목록을 받는 데 기다리는 시간(초)
LIST_TIMEOUT = 20


# 패널 탭들이 지금 일하는 중인지 알려 준다. 패널 서버가 탭 상태(작업 중인지, 터미널 프로세스 번호)를 파일에 적고,
# 디렉터와 치프의 도구가 그 파일과 프로세스 목록을 읽는다. 일하는 중: 에이전트가 턴을 도는 중이거나,
# 턴을 마쳤어도 에이전트가 띄운 셸 명령이 아직 돈다. 탭을 열어만 둔 것은 일하는 중이 아니다
class TabActivity:
    FILE = 'tabs.json'

    # lock: 파일을 읽고 쓰는 동안 거는 잠금. 쓰는 프로세스(서버)와 읽는 프로세스(디렉터·치프의 도구)가 같은 잠금을 쓴다
    #       다른 프로세스가 읽는 동안 바꿔 끼우면 Windows 에서 실패한다
    # agents: 에이전트 CLI 와 그 도우미의 프로세스 이름(소문자). 터미널 아래에서 셸 명령이 아니라고 보고 그 아래로 내려간다
    def __init__(self, folder: str | Path, lock: Callable[[], AbstractContextManager] = nullcontext,
                 agents: frozenset[str] = frozenset()):
        self.path = Path(folder) / self.FILE
        self.lock = lock
        self.agents = agents | HOST_NAMES

    # 서버가 탭 상태를 적는다: [{id, project, cwd, status, pid}]. 같으면 쓰지 않는다. 썼으면 True
    def write(self, tabs: list[dict]) -> bool:
        with self.lock():
            if self._read() == tabs:
                return False
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(tabs, ensure_ascii=False), encoding='utf-8')
            tmp.replace(self.path)
            return True

    def read(self) -> list[dict]:
        with self.lock():
            return self._read()

    def _read(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return []
        return [t for t in data if isinstance(t, dict)] if isinstance(data, list) else []

    # 탭마다 일하는 중인지와 돌고 있는 셸 명령 [{project, cwd, status, working, commands}]
    # processes: 프로세스 목록 [{pid, ppid, name, cmd}]. 없으면 받아 온다
    def report(self, processes: list[dict] | None = None) -> list[dict]:
        tabs = self.read()
        procs = processes if processes is not None else (self.processes() if tabs else [])
        out = []
        for t in tabs:
            commands = self.commands(t.get('pid'), procs, self.agents) if t.get('status') != 'exited' else []
            out.append({'project': t.get('project'), 'cwd': t.get('cwd'), 'status': t.get('status'),
                        'working': t.get('status') in ('working', 'attention') or bool(commands), 'commands': commands})
        return out

    # 터미널 프로세스 아래에서 도는 셸 명령. 에이전트 CLI 자신과 그 도우미(agents), MCP 서버(와 그 아래)는 뺀다
    @staticmethod
    def commands(root: int | None, procs: list[dict], agents: frozenset[str]) -> list[str]:
        if not root:
            return []
        children: dict[int, list[dict]] = {}
        for p in procs:
            children.setdefault(p['ppid'], []).append(p)
        out, stack = [], list(children.get(root, []))
        while stack:
            p = stack.pop()
            name, cmd = str(p.get('name') or '').lower(), str(p.get('cmd') or '')
            if MCP_MARK in cmd.lower():
                continue
            if name in agents or (name == 'cmd.exe' and p['ppid'] == root):
                stack += children.get(p['pid'], [])
                continue
            out.append(TabActivity.command_text(name, cmd))
        return out

    # 보일 명령 글. Bash 도구가 감싼 명령이면 실제 명령만 꺼낸다
    @staticmethod
    def command_text(name: str, cmd: str) -> str:
        m = BASH_EVAL.search(cmd)
        text = m.group(1).replace("'\\''", "'").replace('\'\\"\'\\"\'', "'").replace('\\"', '"') if m else (cmd or name)
        text = ' '.join(text.split())
        return text if len(text) <= CLIP else text[:CLIP] + ' …'

    # 이 컴퓨터의 프로세스 목록 [{pid, ppid, name, cmd}]. 받지 못하면 빈 목록
    @staticmethod
    def processes() -> list[dict]:
        try:
            if os.name == 'nt':
                script = ('Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,CommandLine | '
                          'ConvertTo-Json -Compress')
                run = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
                                     capture_output=True, timeout=LIST_TIMEOUT, encoding='utf-8', errors='replace',
                                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                rows = json.loads(run.stdout or '[]')
                rows = rows if isinstance(rows, list) else [rows]
                return [{'pid': r.get('ProcessId'), 'ppid': r.get('ParentProcessId'), 'name': r.get('Name') or '',
                         'cmd': r.get('CommandLine') or ''} for r in rows if isinstance(r, dict)]
            run = subprocess.run(['ps', '-eo', 'pid=,ppid=,comm=,args='], capture_output=True, timeout=LIST_TIMEOUT,
                                 encoding='utf-8', errors='replace')
            out = []
            for line in run.stdout.splitlines():
                parts = line.split(None, 3)
                if len(parts) >= 3:
                    out.append({'pid': int(parts[0]), 'ppid': int(parts[1]), 'name': parts[2], 'cmd': parts[3] if len(parts) > 3 else ''})
            return out
        except (OSError, ValueError, subprocess.SubprocessError):
            return []
