import json
import shutil
import subprocess
from datetime import datetime, timezone
from typing import override

from .....l0.account_probe import AccountProbe

# 에포트 단계, 낮은 것부터(agy --help 의 --effort)
EFFORTS = ('none', 'low', 'medium', 'high', 'xhigh', 'max')
# 한도 창 이름 → 행 이름 앞머리. 첫 묶음(Gemini)은 /usage 의 주간 전체·5시간과 같은 색 종류를 쓰고, 나머지 묶음은 모델별 종류를 쓴다
WINDOWS = {'weekly': ('주간', 'weekly_all', 'weekly_scoped'), '5h': ('5시간', 'session', 'session_scoped')}


# 계정 조회의 Antigravity CLI(agy) 구현. 공식 CLI 의 하위 명령으로 묻는다
# usage: `agy usage --json` 의 모델 묶음(Gemini, Claude·GPT)마다 주간과 5시간 한도. 남은 비율을 쓴 비율로 바꾼다
# models: `agy models` 의 `값\t이름` 줄. 값에 에포트가 붙어 있다(gemini-4-neon-high)
class AgyAccount(AccountProbe):
    # command: agy 실행 명령
    def __init__(self, command: list[str] | None = None, timeout: float = 30):
        self.command = command or ['agy']
        self.timeout = timeout

    @override
    def usage(self, env: dict[str, str] | None = None) -> dict:
        out, failure = self._run(['usage', '--json'], env)
        if failure:
            return {**failure, 'limits': []}
        try:
            body = json.loads(out['stdout'])
        except json.JSONDecodeError:
            return {'status': 'error', 'limits': [], 'at': out['at'], 'message': out['stdout'][-300:] or '사용량 응답을 읽지 못했다'}
        limits = self.limits(((body.get('command') or {}).get('data') or {}).get('groups'))
        if not limits:
            return {'status': 'error', 'limits': [], 'at': out['at'], 'message': '응답에 한도 행이 없다'}
        return {'status': 'ok', 'limits': limits, 'at': out['at'], 'message': ''}

    @override
    def models(self, env: dict[str, str] | None = None) -> dict:
        out, failure = self._run(['models'], env)
        if failure:
            return {**failure, 'models': []}
        models = self.model_rows(out['stdout'])
        if not models:
            return {'status': 'error', 'models': [], 'at': out['at'], 'message': '응답에 모델 목록이 없다'}
        return {'status': 'ok', 'models': models, 'at': out['at'], 'message': ''}

    @override
    def efforts(self) -> tuple[str, ...]:
        return EFFORTS

    # ({stdout, at}, None) 또는 (None, {status, at, message})
    def _run(self, args: list[str], env: dict[str, str] | None) -> tuple[dict | None, dict | None]:
        at = datetime.now(timezone.utc).isoformat()
        exe = shutil.which(self.command[0])
        if not exe:
            return None, {'status': 'missing', 'at': at, 'message': f'{self.command[0]} 명령이 없다'}
        try:
            # 패널은 콘솔 없는 pythonw 로 돈다. 창을 만들지 않게 한다
            run = subprocess.run([exe, *self.command[1:], *args], env=env, capture_output=True, encoding='utf-8',
                                 errors='replace', timeout=self.timeout, stdin=subprocess.DEVNULL,
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except subprocess.TimeoutExpired:
            return None, {'status': 'error', 'at': at, 'message': f'agy 가 {self.timeout:.0f}초 안에 답하지 않았다'}
        except OSError as e:
            return None, {'status': 'error', 'at': at, 'message': str(e)}
        if run.returncode != 0:
            return None, {'status': 'error', 'at': at, 'message': (run.stderr.strip() or run.stdout.strip() or f'종료 코드 {run.returncode}')[-300:]}
        return {'stdout': run.stdout, 'at': at}, None

    # 묶음과 창마다 한 행. 쓴 비율 = 1 - 남은 비율
    @staticmethod
    def limits(groups) -> list[dict]:
        out = []
        for n, group in enumerate(groups if isinstance(groups, list) else []):
            if not isinstance(group, dict):
                continue
            name = str(group.get('name') or '').replace(' models', '').replace(' Models', '').replace(' and ', '·')
            for bucket in group.get('buckets') or []:
                window = WINDOWS.get(bucket.get('window')) if isinstance(bucket, dict) else None
                left = bucket.get('remaining_fraction') if window else None
                if not isinstance(left, (int, float)):
                    continue
                percent = max(0.0, min(100.0, (1 - float(left)) * 100))
                severity = 'critical' if percent >= 90 else 'warning' if percent >= 75 else 'normal'
                out.append({'kind': window[1] if n == 0 else window[2], 'label': f'{window[0]} {name}'.strip(),
                            'percent': percent, 'resets_at': bucket.get('reset_time') or None, 'severity': severity})
        return out

    # `값\t이름` 줄만. 머리말(Fetching ...)은 탭이 없어 빠진다
    @staticmethod
    def model_rows(stdout: str) -> list[dict]:
        out = []
        for line in stdout.splitlines():
            value, tab, name = line.strip().partition('\t')
            if tab and value and ' ' not in value:
                out.append({'value': value, 'resolvedModel': value, 'displayName': name.strip() or value,
                            'description': '', 'efforts': []})
        return out
