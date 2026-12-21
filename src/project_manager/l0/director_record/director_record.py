import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

# 디렉터 폴더(패널 기록 폴더 안 director/)
#   goals.json      {"goals": [...]}                   사용자가 정한 목표. 없으면 GOALS
#   settings.json   {"model": ..., "effort": ...}       옵션만. 주관적 지시(역할 글, 프롬프트)는 받지 않는다
#   memory.json     {"next": n, "items": [...]}         기억: 경험들에서 얻은 사용자 경향 {id, kind, line, at}
#   experience.json {"next": n, "items": [...]}         경험: 작업 지시 하나의 기록 {id, at, goal, chief, result, reaction: {kind, text}}
#   review.json     {"through": n, "at": ...}           마지막 정리 지시가 다룬 경험 번호. 그 뒤 번호의 경험이 다음 정리 거리다
#   chiefs/<이름>/settings.json                         디렉터가 조직한 치프. 옵션만
#   chiefs/<이름>/duty.json   {"duty": "..."}           그 치프가 맡은 일 한 줄. 디렉터가 일을 나눌 때 읽는다. 치프 세션에 넣는 역할 지시가 아니다
# 번호(E-n, M-n)는 지운 뒤에도 다시 쓰지 않는다. 쓰기는 임시 파일을 만든 뒤 바꿔 끼워 읽는 쪽이 반쯤 쓴 파일을 보지 않게 한다


# 디렉터의 목표, 기억, 경험, 설정과 디렉터가 조직한 치프의 설정, 맡은 일을 디렉터 폴더에 지킨다
# 디렉터 세션은 MCP 도구로, 화면은 패널 서버로 이 기록을 읽고 쓴다. 세션에는 목표, 기억, 치프 목록을 넣고 경험은 도구로 찾게 한다
class DirectorRecord:
    # 사용자가 정한 디렉터 목표. 목표 파일이 없을 때 쓴다
    GOALS = (
        '사용자의 여러 지시를 작업의 성격, 내용에 따라 구분하고 걸맞는 치프 세션을 생성 및 관리한다',
        '사용자 대화, 치프 세션의 보고를 종합해서 사용자에게 자연스러운 한국어로 보고한다',
    )
    # 설정 칸. 이것 말고는 받지 않는다
    OPTIONS = ('model', 'effort')
    DEFAULTS = {'model': 'default', 'effort': ''}
    # 경험의 사용자 반응. none 은 뚜렷한 반응이 없던 것으로, 눈에 띄는 문제나 장점 없이 잘 된 것으로 본다
    REACTIONS = {'pos': '긍정 반응', 'neg': '부정 반응', 'none': '반응 없음', 'late': '나중에 반려'}
    # 기억(사용자 경향)의 종류
    MEMORY_KINDS = {'value': '추구하는 가치', 'pos': '긍정 반응', 'neg': '부정 반응', 'late': '나중에 반려'}
    # 경험 글 칸
    EXPERIENCE_FIELDS = ('goal', 'chief', 'result')
    # 치프 이름은 폴더 이름이 된다. 경로를 가르거나 Windows 가 받지 않는 글자는 뺀다
    CHIEF_NAME_MAX = 40
    _BAD_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')

    # efforts: 치프와 디렉터 설정에 받을 에포트 단계(그 세션을 띄울 CLI 의 것), 낮은 것부터. 빈 글은 CLI 기본이라 늘 받는다
    def __init__(self, folder: str | Path, efforts: tuple[str, ...] = ()):
        self.folder = Path(folder)
        self.efforts = efforts

    # 목표 --------------------------------------------------------------------

    def goals(self) -> list[str]:
        data = self._read('goals.json')
        goals = data.get('goals') if isinstance(data, dict) else None
        if isinstance(goals, list) and all(isinstance(g, str) for g in goals):
            return list(goals)
        return list(self.GOALS)

    # 설정 --------------------------------------------------------------------

    def settings(self) -> dict:
        return self._options(self._read('settings.json'))

    # 준 칸만 바꾸고 바뀐 설정 전체를 돌려준다
    def set_settings(self, **options) -> dict:
        settings = {**self.settings(), **self._check_options(options)}
        self._write('settings.json', settings)
        return settings

    # 경험 --------------------------------------------------------------------

    def add_experience(self, goal: str, chief: str, result: str, reaction: str = 'none', reaction_text: str = '') -> dict:
        fields = self._check_fields({'goal': goal, 'chief': chief, 'result': result})
        item = {'id': '', 'at': self._now(), **fields, 'reaction': self._reaction(reaction, reaction_text)}
        return self._add('experience.json', 'E', item)

    def experience(self, ref: str) -> dict | None:
        return next((x for x in self._items('experience.json') if x['id'] == ref), None)

    # 최근 것부터. query 는 띄어 쓴 낱말마다 목표, 치프, 결과, 반응 글 어디엔가 있어야 한다. chief, reaction 은 같은 것만
    def experiences(self, query: str = '', chief: str = '', reaction: str = '', limit: int = 0) -> list[dict]:
        words = query.lower().split()
        out = []
        for x in reversed(self._items('experience.json')):
            text = ' '.join([x['goal'], x['chief'], x['result'], x['reaction']['text']]).lower()
            if chief and x['chief'] != chief or reaction and x['reaction']['kind'] != reaction:
                continue
            if all(w in text for w in words):
                out.append(x)
        return out[:limit] if limit > 0 else out

    # 준 칸만 바꾼다. 없는 번호면 None
    def edit_experience(self, ref: str, goal: str | None = None, chief: str | None = None, result: str | None = None,
                        reaction: str | None = None, reaction_text: str | None = None) -> dict | None:
        def change(x: dict) -> None:
            x.update(self._check_fields({k: v for k, v in (('goal', goal), ('chief', chief), ('result', result)) if v is not None}))
            if reaction is not None or reaction_text is not None:
                now = x['reaction']
                x['reaction'] = self._reaction(now['kind'] if reaction is None else reaction, now['text'] if reaction_text is None else reaction_text)
        return self._edit('experience.json', ref, change)

    def remove_experience(self, ref: str) -> dict | None:
        return self._remove('experience.json', ref)

    # 정리할 거리: 마지막 정리 지시가 다룬 번호 뒤로 남긴 경험. 오래된 것부터
    def unreviewed(self) -> list[dict]:
        data = self._read('review.json')
        through = data.get('through') if isinstance(data, dict) and isinstance(data.get('through'), int) else 0
        return [x for x in self._items('experience.json') if self._number('E', x['id']) > through]

    # 정리 지시가 경험 ref 까지 다뤘다고 적는다. 다룬 번호는 앞으로만 간다
    def mark_reviewed(self, ref: str) -> None:
        n = self._number('E', ref)
        if n < 0:
            raise ValueError(f'경험 번호가 아니다: {ref}')
        data = self._read('review.json')
        through = data.get('through') if isinstance(data, dict) and isinstance(data.get('through'), int) else 0
        self._write('review.json', {'through': max(n, through), 'at': self._now()})

    def reaction_counts(self) -> dict[str, int]:
        counts = dict.fromkeys(self.REACTIONS, 0)
        for x in self._items('experience.json'):
            counts[x['reaction']['kind']] += 1
        return counts

    # 기억 --------------------------------------------------------------------

    def memory(self) -> list[dict]:
        return self._items('memory.json')

    def add_memory(self, kind: str, line: str) -> dict:
        return self._add('memory.json', 'M', {'id': '', 'kind': self._memory_kind(kind), 'line': self._text('line', line), 'at': self._now()})

    def edit_memory(self, ref: str, kind: str | None = None, line: str | None = None) -> dict | None:
        def change(m: dict) -> None:
            if kind is not None:
                m['kind'] = self._memory_kind(kind)
            if line is not None:
                m['line'] = self._text('line', line)
            m['at'] = self._now()
        return self._edit('memory.json', ref, change)

    def remove_memory(self, ref: str) -> dict | None:
        return self._remove('memory.json', ref)

    # 치프 조직 ---------------------------------------------------------------

    def chiefs(self) -> list[dict]:
        root = self.folder / 'chiefs'
        if not root.is_dir():
            return []
        return [self._chief(d) for d in sorted(root.iterdir(), key=lambda p: p.name) if (d / 'settings.json').is_file()]

    # 치프 폴더를 만들고 옵션과 맡은 일을 적는다. 같은 이름이 있거나 이름, 맡은 일, 옵션이 잘못되면 아무것도 만들지 않는다
    def add_chief(self, name: str, duty: str, model: str, effort: str) -> dict:
        name = self._chief_name(name)
        duty = self._duty(duty)
        settings = {**self.DEFAULTS, **self._check_options({'model': model, 'effort': effort})}
        folder = self.folder / 'chiefs' / name
        if folder.exists():
            raise ValueError(f'이미 있는 치프다: {name}')
        folder.mkdir(parents=True)
        self._dump(folder / 'settings.json', settings)
        self._dump(folder / 'duty.json', {'duty': duty})
        return {'name': name, **settings, 'duty': duty}

    # 맡은 일 한 줄을 바꾼다. 설정은 그대로다. 없는 치프면 None. 이름은 만들 때와 같이 검사해 치프 폴더 밖을 가리키지 못하게 한다
    def set_chief_duty(self, name: str, duty: str) -> dict | None:
        folder = self.folder / 'chiefs' / self._chief_name(name)
        if not (folder / 'settings.json').is_file():
            return None
        self._dump(folder / 'duty.json', {'duty': self._duty(duty)})
        return self._chief(folder)

    # 치프 한 줄: 이름 (모델, 에포트): 맡은 일. 세션 시작 글과 디렉터 도구가 같은 꼴로 보인다
    @staticmethod
    def chief_line(c: dict) -> str:
        return f'{c["name"]} ({c["model"]}, {c["effort"] or "에포트 기본"}): {c["duty"] or "맡은 일이 적히지 않았다"}'

    # 세션과 화면 -------------------------------------------------------------

    # 디렉터 세션이 시작할 때 넣는 글: 목표, 기억, 치프 목록. 경험은 넣지 않는다
    def briefing(self) -> str:
        lines = ['## 디렉터 목표', '']
        lines += [f'{i}. {g}' for i, g in enumerate(self.goals(), 1)]
        lines += ['', '## 기억: 경험에서 얻은 사용자 경향', '']
        memory = self.memory()
        lines += [f'- [{self.MEMORY_KINDS[m["kind"]]}] {m["line"]}' for m in memory] or ['아직 없다']
        lines += ['', '## 치프: 디렉터가 조직한 부서와 맡은 일', '']
        lines += [f'- {self.chief_line(c)}' for c in self.chiefs()] or ['아직 없다']
        lines += ['', '경험(작업 지시마다 하나)은 여기 넣지 않는다. 필요할 때 experience_search 로 찾는다']
        return '\n'.join(lines)

    # 화면이 그릴 것. 경험은 최근 것부터
    def snapshot(self) -> dict:
        return {'goals': self.goals(), 'settings': self.settings(), 'memory': self.memory(),
                'experience': self.experiences(), 'chiefs': self.chiefs()}

    # 기록 파일과 치프 설정의 서명. 바뀌었는지 보는 데 쓴다
    def signature(self) -> tuple:
        paths = [self.folder / n for n in ('goals.json', 'settings.json', 'memory.json', 'experience.json')]
        root = self.folder / 'chiefs'
        if root.is_dir():
            paths += sorted([*root.glob('*/settings.json'), *root.glob('*/duty.json')])
        out = []
        for p in paths:
            try:
                st = p.stat()
                out.append((str(p), st.st_mtime_ns, st.st_size))
            except OSError:
                out.append((str(p), None, None))
        return tuple(out)

    # 내부 --------------------------------------------------------------------

    def _check_options(self, options: dict) -> dict:
        unknown = [k for k in options if k not in self.OPTIONS]
        if unknown:
            raise ValueError(f'설정은 {", ".join(self.OPTIONS)} 만 받는다: {", ".join(unknown)}')
        out = {}
        if 'model' in options:
            model = str(options['model']).strip()
            if not model:
                raise ValueError('모델이 비었다')
            out['model'] = model
        if 'effort' in options:
            effort = str(options['effort']).strip()
            if effort and effort not in self.efforts:
                raise ValueError(f'모르는 에포트다: {effort}. {", ".join(self.efforts)} 중 하나')
            out['effort'] = effort
        return out

    def _options(self, data) -> dict:
        data = data if isinstance(data, dict) else {}
        return {k: data[k] if isinstance(data.get(k), str) else self.DEFAULTS[k] for k in self.OPTIONS}

    def _check_fields(self, fields: dict) -> dict:
        return {k: self._text(k, v) for k, v in fields.items()}

    @staticmethod
    def _text(name: str, value) -> str:
        text = str(value or '').strip()
        if not text:
            raise ValueError(f'{name} 이(가) 비었다')
        return text

    def _reaction(self, kind: str, text: str) -> dict:
        if kind not in self.REACTIONS:
            raise ValueError(f'모르는 반응이다: {kind}. {", ".join(self.REACTIONS)} 중 하나')
        return {'kind': kind, 'text': str(text or '').strip()}

    def _memory_kind(self, kind: str) -> str:
        if kind not in self.MEMORY_KINDS:
            raise ValueError(f'모르는 기억 종류다: {kind}. {", ".join(self.MEMORY_KINDS)} 중 하나')
        return kind

    def _chief_name(self, name: str) -> str:
        name = str(name or '').strip()
        if not name or name in ('.', '..') or name.endswith('.') or self._BAD_NAME.search(name):
            raise ValueError(f'치프 이름으로 쓸 수 없다: "{name}". 폴더 이름이 되니 \\ / : * ? " < > | 를 빼고 쓴다')
        if len(name) > self.CHIEF_NAME_MAX:
            raise ValueError(f'치프 이름은 {self.CHIEF_NAME_MAX}자까지다')
        return name

    def _duty(self, duty: str) -> str:
        duty = self._text('duty', duty)
        if '\n' in duty or '\r' in duty:
            raise ValueError('맡은 일은 한 줄로 쓴다')
        return duty

    # 치프 폴더 하나. 맡은 일이 적히지 않았으면 빈 글
    def _chief(self, folder: Path) -> dict:
        data = self._load(folder / 'duty.json')
        duty = data.get('duty') if isinstance(data, dict) and isinstance(data.get('duty'), str) else ''
        return {'name': folder.name, **self._options(self._load(folder / 'settings.json')), 'duty': duty}

    # 번호 'E-3' 의 3. 다른 꼴이면 -1
    @staticmethod
    def _number(prefix: str, ref: str) -> int:
        m = re.fullmatch(rf'{prefix}-(\d+)', str(ref))
        return int(m.group(1)) if m else -1

    def _items(self, name: str) -> list[dict]:
        data = self._read(name)
        items = data.get('items') if isinstance(data, dict) else None
        return [x for x in items if isinstance(x, dict) and x.get('id')] if isinstance(items, list) else []

    def _add(self, name: str, prefix: str, item: dict) -> dict:
        data = self._read(name)
        items = self._items(name)
        used = [int(x['id'].split('-')[1]) for x in items if re.fullmatch(rf'{prefix}-\d+', x['id'])]
        n = max([data.get('next', 1) if isinstance(data, dict) and isinstance(data.get('next'), int) else 1, *(u + 1 for u in used)])
        item['id'] = f'{prefix}-{n}'
        self._write(name, {'next': n + 1, 'items': [*items, item]})
        return item

    def _edit(self, name: str, ref: str, change) -> dict | None:
        data, items = self._read(name), self._items(name)
        hit = next((x for x in items if x['id'] == ref), None)
        if hit is None:
            return None
        change(hit)
        self._write(name, {'next': data.get('next', 1), 'items': items})
        return hit

    def _remove(self, name: str, ref: str) -> dict | None:
        data, items = self._read(name), self._items(name)
        hit = next((x for x in items if x['id'] == ref), None)
        if hit is None:
            return None
        used = [int(x['id'].split('-')[1]) for x in items if re.fullmatch(r'[A-Z]-\d+', x['id'])]
        self._write(name, {'next': max([data.get('next', 1), *(u + 1 for u in used)]), 'items': [x for x in items if x is not hit]})
        return hit

    def _read(self, name: str):
        return self._load(self.folder / name)

    @staticmethod
    def _load(path: Path):
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None

    def _write(self, name: str, data) -> None:
        self._dump(self.folder / name, data)

    @staticmethod
    def _dump(path: Path, data) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f'.{path.name}.', suffix='.tmp')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec='seconds')
