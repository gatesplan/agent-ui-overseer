import json
import re
from pathlib import Path
from typing import override

from .....l0.transcript import Transcript

# 파일 내용을 바꾸는 도구와 경로 칸
EDIT_TOOLS = ('write_file', 'replace_file_content', 'multi_replace_file_content', 'sed_file', 'notebook_edit')
PATH_FIELDS = ('Path', 'TargetFile', 'AbsolutePath')
# 입력 단계의 글. 사용자가 친 글을 감싸고 뒤에 시각 같은 덧붙임을 단다
USER_REQUEST = re.compile(r'<USER_REQUEST>\n?(.*?)\n?</USER_REQUEST>', re.S)


# 대화 기록 읽기의 Antigravity CLI(agy) 구현
# 기록은 ~/.gemini/antigravity-cli/brain/<대화>/.system_generated/logs/transcript_full.jsonl, 한 줄이 한 단계(step)다
# 사용자 입력(USER_INPUT) 단계가 턴을 연다. 턴 끝 표시는 없어서 다음 사용자 입력 앞까지를 한 턴으로 본다
# 세션 시작 훅은 첫 입력을 적은 뒤 불리므로, 그때 남긴 기록 길이(since)가 첫 입력 뒤를 가리킨다. 턴 경계는 since 가 아니라 입력 단계로 정한다
class AgyTranscript(Transcript):
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else None
        self._cache: tuple[int, list[dict]] | None = None

    # 훅이 주는 경로에 .jsonl 이 빠진 판이 있다
    @override
    def open(self, path: str | Path) -> 'AgyTranscript | None':
        path = Path(path)
        for candidate in (path, path.with_name(path.name + '.jsonl')):
            if candidate.is_file():
                return AgyTranscript(candidate)
        return None

    @override
    def row_count(self) -> int:
        return self._load()[0]

    @override
    def last_turn_text(self) -> str:
        turn = self._last()
        return self._text(turn) if turn is not None else ''

    @override
    def turn_prompts(self, since: int | None = None) -> list[str] | None:
        turn = self._last()
        return self._prompts(turn) if turn is not None else None

    # 시스템 메시지 단계는 패널 훅이 넣은 규약과 agy 의 알림이다. 턴을 연 입력이 아니다
    @override
    def turn_system_prompts(self, since: int | None = None) -> list[str] | None:
        return [] if self._last() is not None else None

    @override
    def turn_usage(self, since: int | None = None) -> dict | None:
        turn = self._last()
        return self._usage(turn) if turn is not None else None

    @override
    def turn_files(self, since: int | None = None) -> list[str] | None:
        turn = self._last()
        return self._files(turn) if turn is not None else None

    # 마지막 턴 앞의 턴 중 since 뒤에서 끝난 것. 마지막 턴은 지금 끝나는(또는 진행 중인) 턴이다
    @override
    def ended_turns(self, since: int) -> list[dict]:
        out = []
        for start, end in self._bounds()[:-1]:
            if end <= since:
                continue
            turn = self._load()[1][start:end]
            out.append({'text': self._text(turn), 'prompts': self._prompts(turn), 'system_prompts': [],
                        'usage': self._usage(turn), 'files': self._files(turn), 'transcript_rows': end})
        return out

    @override
    def open_turn(self, since: int | None = None) -> bool:
        bounds = self._bounds()
        return bool(bounds) and bounds[-1][1] > (since or 0)

    # (줄 수, 읽은 단계들). 파일은 처음 물을 때 한 번만 읽는다. 읽지 못한 줄도 줄 수에 센다
    def _load(self) -> tuple[int, list[dict]]:
        if self._cache is None:
            count, rows = 0, []
            if self.path and self.path.is_file():
                with self.path.open(encoding='utf-8') as f:
                    for line in f:
                        count += 1
                        try:
                            row = json.loads(line)
                        except json.JSONDecodeError:
                            row = {}
                        rows.append(row if isinstance(row, dict) else {})
            self._cache = (count, rows)
        return self._cache

    # 턴마다 (시작 줄, 끝 줄). 사용자 입력 단계에서 다음 사용자 입력 앞까지
    def _bounds(self) -> list[tuple[int, int]]:
        rows = self._load()[1]
        starts = [i for i, row in enumerate(rows) if row.get('type') == 'USER_INPUT']
        return [(s, starts[n + 1] if n + 1 < len(starts) else len(rows)) for n, s in enumerate(starts)]

    def _last(self) -> list[dict] | None:
        bounds = self._bounds()
        if not bounds:
            return None
        start, end = bounds[-1]
        return self._load()[1][start:end]

    @staticmethod
    def _responses(turn: list[dict]) -> list[dict]:
        return [row for row in turn if row.get('type') == 'PLANNER_RESPONSE']

    def _text(self, turn: list[dict]) -> str:
        return '\n\n'.join(row['content'] for row in self._responses(turn) if isinstance(row.get('content'), str) and row['content'].strip())

    # 턴의 입력은 사용자가 친 글만 돌려준다. 감싼 표시를 남기면 다른 CLI 의 규칙으로 읽을 때(종류를 바꾼 탭) 입력 훅의 글과 맞지 않는다
    @staticmethod
    def _prompts(turn: list[dict]) -> list[str]:
        out = []
        for row in turn:
            if row.get('type') == 'USER_INPUT' and isinstance(row.get('content'), str):
                found = USER_REQUEST.search(row['content'])
                out.append((found.group(1) if found else row['content']).strip())
        return out

    def _usage(self, turn: list[dict]) -> dict:
        calls = self._responses(turn)
        model = next((row['model'] for row in reversed(calls) if row.get('model')), None)
        total = lambda key: sum(int(row.get(key) or 0) for row in calls)
        return {'model': model, 'calls': len(calls), 'tools': sum(len(row.get('tool_calls') or []) for row in calls),
                'input_tokens': total('input_tokens'), 'cache_creation_input_tokens': 0,
                'cache_read_input_tokens': total('cache_read_tokens'), 'output_tokens': total('output_tokens')}

    def _files(self, turn: list[dict]) -> list[str]:
        files: dict[str, None] = {}
        for row in self._responses(turn):
            for call in row.get('tool_calls') or []:
                if not isinstance(call, dict) or call.get('name') not in EDIT_TOOLS:
                    continue
                args = call.get('args') or {}
                path = next((args[k] for k in PATH_FIELDS if isinstance(args.get(k), str) and args[k]), None)
                if path:
                    files[path] = None
        return list(files)
