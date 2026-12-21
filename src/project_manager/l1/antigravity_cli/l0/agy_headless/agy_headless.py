import json
from typing import override

from .....l0.headless_dialect import HeadlessDialect

# 화면에 보일 도구 입력에서 먼저 고르는 칸
TOOL_FIELDS = ('CommandLine', 'Path', 'TargetFile', 'Query', 'Url', 'Pattern')
# 화면 한 줄에 넣는 글의 길이
CLIP = 2000


# 헤드리스 입출력 줄의 Antigravity CLI(agy) 구현(--input-format stream-json --output-format stream-json -p "")
# 입력 줄은 {"event": "user", "message": {"content": 글}}. 출력은 init, step_update, result 사건이다
# 넣은 입력은 step_type user_input 인 단계로 돌아오고, 답 글은 agent_response 단계의 text_delta 로 조각조각 온다
class AgyHeadless(HeadlessDialect):
    @override
    def input_line(self, text: str) -> str:
        return json.dumps({'event': 'user', 'message': {'content': text}}, ensure_ascii=False)

    @override
    def is_input(self, row: dict) -> bool:
        step = self._step(row)
        return step.get('step_type') == 'user_input' and step.get('state') == 'DONE'

    @override
    def result(self, row: dict) -> dict | None:
        if row.get('event') != 'result':
            return None
        body = row.get('result') or {}
        reason = body.get('status')
        return {'text': str(body.get('response') or ''), 'error': reason != 'SUCCESS', 'reason': reason}

    @override
    def entries(self, rows: list[dict]) -> list[dict]:
        out: list[dict] = []
        text: list[str] = []
        for e in rows:
            event = e.get('event')
            step = self._step(e)
            if event == 'init':
                out.append({'kind': 'start', 'text': str((e.get('init') or {}).get('model') or ''), 'session_id': e.get('conversation_id')})
            elif self.is_input(e):
                out.append({'kind': 'input', 'text': ''})
            elif step.get('step_type') == 'agent_response':
                text.append(str(step.get('text_delta') or ''))
                if step.get('state') == 'DONE' and ''.join(text).strip():
                    out.append({'kind': 'text', 'text': self._clip(''.join(text).strip())})
                if step.get('state') == 'DONE':
                    text = []
            elif step.get('step_type') == 'tool' and step.get('state') == 'DONE':
                info = step.get('tool_info') or {}
                out.append({'kind': 'tool', 'name': str(info.get('name') or step.get('tool_name') or ''),
                            'text': self._clip(self._tool_input(info.get('parameters')))})
            elif event == 'result':
                body = e.get('result') or {}
                out.append({'kind': 'result', 'text': self._clip(str(body.get('response') or '')), 'error': body.get('status') != 'SUCCESS',
                            'subtype': body.get('status'), 'cost': None, 'ms': round(float(body.get('duration_seconds') or 0) * 1000)})
        return out

    @staticmethod
    def _step(row: dict) -> dict:
        step = row.get('step_update') if row.get('event') == 'step_update' else None
        return step if isinstance(step, dict) else {}

    @staticmethod
    def _tool_input(value) -> str:
        if not isinstance(value, dict):
            return str(value or '')
        for key in TOOL_FIELDS:
            if isinstance(value.get(key), str) and value[key].strip():
                return value[key]
        return json.dumps(value, ensure_ascii=False)

    @staticmethod
    def _clip(text: str) -> str:
        return text if len(text) <= CLIP else text[:CLIP] + ' …'
