import json
import shutil
import subprocess
from datetime import datetime, timezone
from typing import override

from .....l0.account_probe import AccountProbe

# CLI 의 SDK 제어 요청. 사용량 미터처럼 요금제 한도만 필요한 쪽은 지난 7일 대화 기록 훑기를 건너뛴다
USAGE_REQUEST = {'type': 'control_request', 'request_id': 'overseer-usage',
                 'request': {'subtype': 'get_usage', 'skip_behaviors': True}}
# CLI 의 SDK 시작 요청. 답에 /model 고르는 창과 같은 모델 목록(models)이 들어 있다
MODELS_REQUEST = {'type': 'control_request', 'request_id': 'overseer-models', 'request': {'subtype': 'initialize'}}
# 대화를 시작하지 않는 헤드리스 실행. 세션 파일을 남기지 않고 MCP 서버를 띄우지 않는다
ARGS = ['-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose',
        '--no-session-persistence', '--strict-mcp-config']
# limits[] 가 없는 응답에서 창 이름을 /usage 의 행 종류로 옮긴다
WINDOWS = (('five_hour', 'session'), ('seven_day', 'weekly_all'), ('seven_day_opus', 'weekly_opus'),
           ('seven_day_sonnet', 'weekly_sonnet'))
LABELS = {'session': '5시간', 'weekly_all': '주간 전체', 'weekly_opus': '주간 Opus', 'weekly_sonnet': '주간 Sonnet'}
# 모델 목록에서 화면이 쓰는 글 칸. 이것과 에포트 단계(efforts) 말고는 버린다
KEYS = ('value', 'resolvedModel', 'displayName', 'description')
# 에포트 단계, 낮은 것부터
EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')


# 계정 조회의 Claude Code 구현. 공식 CLI 를 헤드리스로 띄워 SDK 제어 요청으로 묻는다. 구독 토큰을 꺼내 API 를 직접 부르지 않는다
# usage: get_usage 의 요금제 한도 행. /usage 화면의 막대와 같다. CLI 가 실험 기능으로 밝힌 요청이라 응답 모양이 바뀔 수 있다
# models: initialize 의 모델 목록. /model 고르는 창과 같은 목록, 같은 순서다. 새 모델이 나와도 여기를 고치지 않는다
#   value 는 /model 에 넘기는 값(opus 같은 별칭이나 claude-opus-4-8 같은 모델 ID), resolvedModel 은 그 값이 지금 가리키는 모델 ID
#   efforts 는 그 모델에서 고를 수 있는 에포트 단계(low, high 등). 고를 수 없는 모델은 빈 목록
# 모르는 모양이면 error 로 돌려준다
class ClaudeAccount(AccountProbe):
    # command: claude 실행 명령
    def __init__(self, command: list[str] | None = None, timeout: float = 30):
        self.command = command or ['claude']
        self.timeout = timeout

    @override
    def usage(self, env: dict[str, str] | None = None) -> dict:
        response, failure = self._ask(USAGE_REQUEST, env, 'get_usage')
        if failure:
            return {**failure, 'limits': []}
        body = response.get('response') or {}
        at = response['at']
        if not body.get('rate_limits_available') or not isinstance(body.get('rate_limits'), dict):
            return {'status': 'unavailable', 'limits': [], 'at': at, 'message': '요금제 사용 한도가 없는 로그인이다'}
        limits = self.limits(body['rate_limits'])
        if not limits:
            return {'status': 'error', 'limits': [], 'at': at, 'message': '응답에 한도 행이 없다'}
        return {'status': 'ok', 'limits': limits, 'at': at, 'message': ''}

    @override
    def models(self, env: dict[str, str] | None = None) -> dict:
        response, failure = self._ask(MODELS_REQUEST, env, 'initialize')
        if failure:
            return {**failure, 'models': []}
        models = self.model_rows((response.get('response') or {}).get('models'))
        if not models:
            return {'status': 'error', 'models': [], 'at': response['at'], 'message': '응답에 모델 목록이 없다'}
        return {'status': 'ok', 'models': models, 'at': response['at'], 'message': ''}

    @override
    def efforts(self) -> tuple[str, ...]:
        return EFFORTS

    # 요청 하나를 묻는다. (성공한 답에 물은 시각 at 을 더한 것, None) 또는 (None, {status, at, message})
    def _ask(self, request: dict, env: dict[str, str] | None, name: str) -> tuple[dict | None, dict | None]:
        at = datetime.now(timezone.utc).isoformat()
        exe = shutil.which(self.command[0])
        if not exe:
            return None, {'status': 'missing', 'at': at, 'message': f'{self.command[0]} 명령이 없다'}
        try:
            # 패널은 콘솔 없는 pythonw 로 돈다. 창을 만들지 않게 한다
            run = subprocess.run([exe, *self.command[1:], *ARGS], input=json.dumps(request) + '\n', env=env,
                                 capture_output=True, encoding='utf-8', errors='replace', timeout=self.timeout,
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except subprocess.TimeoutExpired:
            return None, {'status': 'error', 'at': at, 'message': f'claude 가 {self.timeout:.0f}초 안에 답하지 않았다'}
        except OSError as e:
            return None, {'status': 'error', 'at': at, 'message': str(e)}
        response = self._response(run.stdout, request['request_id'])
        if response is None:
            return None, {'status': 'error', 'at': at, 'message': (run.stderr.strip() or f'{name} 응답이 없다')[-300:]}
        if response.get('subtype') != 'success':
            return None, {'status': 'error', 'at': at, 'message': str(response.get('error') or response)[:300]}
        return {**response, 'at': at}, None

    # stdin 을 닫으면 CLI 가 남은 요청에 답하고 끝난다. 받은 줄 중 우리 요청의 답
    @staticmethod
    def _response(stdout: str, request_id: str) -> dict | None:
        for line in stdout.splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            response = row.get('response') if isinstance(row, dict) and row.get('type') == 'control_response' else None
            if isinstance(response, dict) and response.get('request_id') == request_id:
                return response
        return None

    # 한도 행. 서버가 /usage 에 주는 limits[] 를 그 순서대로 쓴다. 없으면 창별 값과 모델별 주간 창으로 만든다
    @classmethod
    def limits(cls, rate: dict) -> list[dict]:
        rows = rate.get('limits')
        if isinstance(rows, list) and rows:
            return [r for r in (cls._row(row) for row in rows if isinstance(row, dict)) if r]
        out = []
        for key, kind in WINDOWS:
            window = rate.get(key)
            if isinstance(window, dict):
                out.append(cls._row({'kind': kind, 'percent': window.get('utilization'), 'resets_at': window.get('resets_at')}))
        for window in rate.get('model_scoped') or []:
            if isinstance(window, dict):
                out.append(cls._row({'kind': 'weekly_scoped', 'percent': window.get('utilization'),
                                     'resets_at': window.get('resets_at'), 'model': window.get('display_name')}))
        return [r for r in out if r]

    @staticmethod
    def _row(row: dict) -> dict | None:
        percent = row.get('percent')
        if not isinstance(percent, (int, float)):
            return None
        kind = str(row.get('kind') or '')
        scope = row.get('scope') if isinstance(row.get('scope'), dict) else {}
        model = row.get('model') or ((scope.get('model') or {}).get('display_name') if isinstance(scope.get('model'), dict) else None)
        label = f'주간 {model}' if kind == 'weekly_scoped' and model else LABELS.get(kind, kind or '한도')
        severity = row.get('severity')
        if severity not in ('normal', 'warning', 'critical'):
            severity = 'critical' if percent >= 90 else 'warning' if percent >= 75 else 'normal'
        return {'kind': kind, 'label': label, 'percent': max(0.0, min(100.0, float(percent))),
                'resets_at': row.get('resets_at'), 'severity': severity}

    # 값과 이름이 있는 항목만 받은 순서대로. 가리키는 모델을 모르면 값 그대로 둔다. 에포트를 고를 수 없다고 하면 단계가 적혀 있어도 비운다
    @staticmethod
    def model_rows(rows) -> list[dict]:
        out = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict) or not isinstance(row.get('value'), str) or not row['value']:
                continue
            item = {k: row.get(k) if isinstance(row.get(k), str) else '' for k in KEYS}
            item['resolvedModel'] = item['resolvedModel'] or item['value']
            item['displayName'] = item['displayName'] or item['value']
            levels = row.get('supportedEffortLevels')
            item['efforts'] = [x for x in levels if isinstance(x, str) and x] if row.get('supportsEffort') and isinstance(levels, list) else []
            out.append(item)
        return out
