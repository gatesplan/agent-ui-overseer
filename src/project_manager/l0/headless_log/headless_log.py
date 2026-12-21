import json
from pathlib import Path


# 헤드리스 CLI 가 파일에 남긴 출력(줄마다 JSON 하나)을 이어서 읽는다
# 읽은 위치를 기억해 새로 붙은 줄만 더한다. 쓰는 중이라 줄바꿈이 없는 마지막 줄은 다음에 읽는다
# 줄의 뜻은 읽지 않는다. 그 CLI 의 헤드리스 규칙(HeadlessDialect)이 가린다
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
