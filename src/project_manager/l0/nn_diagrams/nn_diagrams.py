import json
from pathlib import Path

# 프로젝트 루트에서 도면이 놓이는 폴더. 도면마다 JSON 파일 하나이고, 코드와 같은 브랜치를 따라가게 git 으로 추적한다
FOLDER = 'nnview'
# 화면이 읽을 줄 아는 도면 형식. 기록기(scripts/nn_record.py)의 VERSION 과 같다
VERSION = 1
KEYS = {'name', 'root', 'groups', 'nodes', 'edges'}


# 프로젝트의 신경망 도면들. 프로젝트 에이전트가 기록기로 남긴 파일을 읽기만 한다
# 도면 하나를 읽지 못해도 나머지는 내준다. 읽지 못한 도면은 까닭을 달아 함께 내준다
class NnDiagrams:
    def __init__(self, project: str | Path):
        self.folder = Path(project) / FOLDER

    # 도면이 바뀌었는지 알아볼 서명: 파일마다 (이름, 바뀐 때, 크기). 폴더가 없으면 None
    def signature(self) -> tuple | None:
        files = self._files()
        if files is None:
            return None
        out = []
        for path in files:
            try:
                st = path.stat()
            except OSError:
                continue
            out.append((path.name, st.st_mtime_ns, st.st_size))
        return tuple(out)

    # {'status': 'ok', 'diagrams': [{'file', 'diagram'} | {'file', 'error'}]} | {'status': 'none'}
    def read(self) -> dict:
        files = self._files()
        if not files:
            return {'status': 'none'}
        return {'status': 'ok', 'diagrams': [self._read_one(path) for path in files]}

    def _files(self) -> list[Path] | None:
        if not self.folder.is_dir():
            return None
        return sorted((p for p in self.folder.glob('*.json') if p.is_file()), key=lambda p: p.name.lower())

    @staticmethod
    def _read_one(path: Path) -> dict:
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as e:
            return {'file': path.name, 'error': f'{path.name} 를 읽지 못했다: {e}'}
        if not isinstance(data, dict) or not KEYS <= data.keys():
            return {'file': path.name, 'error': f'{path.name} 는 신경망 도면이 아니다. 기록기로 다시 남긴다'}
        if data.get('v') != VERSION:
            return {'file': path.name, 'error': f"{path.name} 는 형식 {data.get('v')} 이다. 이 패널은 형식 {VERSION} 을 읽는다. 기록기로 다시 남긴다"}
        return {'file': path.name, 'diagram': data}
