import json
from typing import override

from .....l0.headless_dialect import HeadlessDialect

# 화면에 보일 도구 입력에서 먼저 고르는 칸
TOOL_FIELDS = ('command', 'file_path', 'path', 'pattern', 'url', 'query', 'description', 'prompt')
# 화면 한 줄에 넣는 글의 길이
CLIP = 2000


# 헤드리스 입출력 줄의 Claude Code 구현(-p --input-format stream-json --output-format stream-json --replay-user-messages)
# 넣은 입력은 isReplay 가 붙은 user 줄로 되돌아오고, 턴이 끝나면 result 줄이 나온다
class ClaudeHeadless(HeadlessDialect):
    @override
    def input_line(self, text: str) -> str:
        return json.dumps({'type': 'user', 'message': {'role': 'user', 'content': text}}, ensure_ascii=False)

    @override
    def is_input(self, row: dict) -> bool:
        return row.get('type') == 'user' and bool(row.get('isReplay'))

    # 실패: is_error 이거나 subtype 이 success 가 아니다
    @override
    def result(self, row: dict) -> dict | None:
        if row.get('type') != 'result':
            return None
        reason = row.get('subtype')
        return {'text': str(row.get('result') or ''), 'error': bool(row.get('is_error')) or reason not in (None, 'success'),
                'reason': reason}

    @override
    def entries(self, rows: list[dict]) -> list[dict]:
        out = []
        for e in rows:
            kind = e.get('type')
            if kind == 'system' and e.get('subtype') == 'init':
                out.append({'kind': 'start', 'text': str(e.get('model') or ''), 'session_id': e.get('session_id')})
            elif self.is_input(e):
                out.append({'kind': 'input', 'text': self._clip(self._input_text(e)), 'at': e.get('timestamp')})
            elif kind == 'assistant':
                for c in (e.get('message') or {}).get('content') or []:
                    if not isinstance(c, dict):
                        continue
                    if c.get('type') == 'text' and c.get('text', '').strip():
                        out.append({'kind': 'text', 'text': self._clip(c['text'])})
                    elif c.get('type') == 'tool_use':
                        out.append({'kind': 'tool', 'name': str(c.get('name') or ''), 'text': self._clip(self._tool_input(c.get('input')))})
            elif kind == 'user':
                for c in (e.get('message') or {}).get('content') or []:
                    if isinstance(c, dict) and c.get('type') == 'tool_result' and c.get('is_error'):
                        out.append({'kind': 'tool_error', 'text': self._clip(self._result_text(c.get('content')))})
            elif kind == 'result':
                out.append({'kind': 'result', 'text': self._clip(str(e.get('result') or '')), 'error': bool(e.get('is_error')),
                            'subtype': e.get('subtype'), 'cost': e.get('total_cost_usd'), 'ms': e.get('duration_ms')})
        return out

    # 서버가 넣은 입력의 글
    @staticmethod
    def _input_text(e: dict) -> str:
        content = (e.get('message') or {}).get('content')
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return '\n'.join(c.get('text', '') for c in content if isinstance(c, dict) and c.get('type') == 'text')
        return ''

    @staticmethod
    def _tool_input(value) -> str:
        if not isinstance(value, dict):
            return str(value or '')
        for key in TOOL_FIELDS:
            if isinstance(value.get(key), str) and value[key].strip():
                return value[key]
        return json.dumps(value, ensure_ascii=False)

    @staticmethod
    def _result_text(content) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return '\n'.join(c.get('text', '') for c in content if isinstance(c, dict))
        return ''

    @staticmethod
    def _clip(text: str) -> str:
        return text if len(text) <= CLIP else text[:CLIP] + ' …'
