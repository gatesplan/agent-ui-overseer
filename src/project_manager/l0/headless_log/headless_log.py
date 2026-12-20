import json
from pathlib import Path

# 화면에 보일 도구 입력에서 먼저 고르는 칸
TOOL_FIELDS = ('command', 'file_path', 'path', 'pattern', 'url', 'query', 'description', 'prompt')
# 화면 한 줄에 넣는 글의 길이
CLIP = 2000


# 헤드리스 claude(-p --output-format stream-json --replay-user-messages)가 파일에 남긴 출력을 이어서 읽는다
# 읽은 위치를 기억해 새로 붙은 줄만 더한다. 쓰는 중이라 줄바꿈이 없는 마지막 줄은 다음에 읽는다
# 넣은 입력(되돌려 받은 user 줄)과 턴 끝(result 줄)을 세어 지금 턴이 도는 중인지 알려 준다
class HeadlessLog:
    # offset: 이번 실행이 쓰기 시작한 자리. 그 앞은 같은 대화의 지난 실행이라 세지 않는다
    def __init__(self, path: str | Path, offset: int = 0):
        self.path = Path(path)
        self.start = offset
        self.events: list[dict] = []
        self._offset = offset

    # 새 줄을 events 에 더하고 더한 것을 돌려준다
    def poll(self) -> list[dict]:
        try:
            with self.path.open('rb') as f:
                f.seek(self._offset)
                chunk = f.read()
        except OSError:
            return []
        end = chunk.rfind(b'\n')
        if end < 0:
            return []
        self._offset += end + 1
        added = []
        for line in chunk[:end].decode('utf-8', errors='replace').splitlines():
            line = line.strip().strip('\x00').strip()
            if not line.startswith('{'):
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                added.append(row)
        self.events += added
        return added

    # 파일 끝 자리. 다음 실행이 쓰기 시작할 자리로 쓴다
    def size(self) -> int:
        try:
            return self.path.stat().st_size
        except OSError:
            return 0

    # 받은 입력 수(되돌려 받은 user 줄)
    @property
    def inputs(self) -> int:
        return sum(1 for e in self.events if self.is_input(e))

    # 끝난 턴 수(result 줄)
    @property
    def results(self) -> int:
        return sum(1 for e in self.events if e.get('type') == 'result')

    # 대화 ID. 시작 줄(system init)이 아직 없으면 None
    @property
    def session_id(self) -> str | None:
        for e in reversed(self.events):
            if e.get('session_id'):
                return e['session_id']
        return None

    @staticmethod
    def is_input(e: dict) -> bool:
        return e.get('type') == 'user' and bool(e.get('isReplay'))

    # 서버가 넣은 입력의 글
    @staticmethod
    def input_text(e: dict) -> str:
        content = (e.get('message') or {}).get('content')
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return '\n'.join(c.get('text', '') for c in content if isinstance(c, dict) and c.get('type') == 'text')
        return ''

    # 화면에 보일 진행 줄 [{kind, text, ...}]. kind: start(시작), input(넣은 글), text(답 글), tool(도구 호출),
    # tool_error(실패한 도구 결과), result(턴 끝)
    @classmethod
    def entries(cls, events: list[dict]) -> list[dict]:
        out = []
        for e in events:
            kind = e.get('type')
            if kind == 'system' and e.get('subtype') == 'init':
                out.append({'kind': 'start', 'text': str(e.get('model') or ''), 'session_id': e.get('session_id')})
            elif cls.is_input(e):
                out.append({'kind': 'input', 'text': cls._clip(cls.input_text(e)), 'at': e.get('timestamp')})
            elif kind == 'assistant':
                for c in (e.get('message') or {}).get('content') or []:
                    if not isinstance(c, dict):
                        continue
                    if c.get('type') == 'text' and c.get('text', '').strip():
                        out.append({'kind': 'text', 'text': cls._clip(c['text'])})
                    elif c.get('type') == 'tool_use':
                        out.append({'kind': 'tool', 'name': str(c.get('name') or ''), 'text': cls._clip(cls._tool_input(c.get('input')))})
            elif kind == 'user':
                for c in (e.get('message') or {}).get('content') or []:
                    if isinstance(c, dict) and c.get('type') == 'tool_result' and c.get('is_error'):
                        out.append({'kind': 'tool_error', 'text': cls._clip(cls._result_text(c.get('content')))})
            elif kind == 'result':
                out.append({'kind': 'result', 'text': cls._clip(str(e.get('result') or '')), 'error': bool(e.get('is_error')),
                            'subtype': e.get('subtype'), 'cost': e.get('total_cost_usd'), 'ms': e.get('duration_ms')})
        return out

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
