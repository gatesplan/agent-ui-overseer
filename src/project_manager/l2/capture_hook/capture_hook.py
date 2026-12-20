import json
from datetime import datetime, timezone
from pathlib import Path

from loguru import logger

from ...l0.director_record import DirectorRecord
from ...l0.permission_gate import PermissionGate
from ...l0.project_journal import ProjectJournal
from ...l0.project_key import ProjectKey
from ...l0.record_store import RecordStore
from ...l0.transcript_reader import TranscriptReader
from ...l1.item_splitter import ItemSplitter

# 권한 요청 기록에 남길 도구 입력 문자열 길이. Write 본문 같은 큰 입력을 다 남기지 않는다
INPUT_PREVIEW = 2000


# 패널이 띄운 세션의 훅 진입점. 세션 시작, 입력, 턴 끝, 사용자 확인 요청을 탭별 JSONL 에 쌓는다
# SessionStart 에는 사안 규약을 돌려줘 세션 컨텍스트에 넣는다
class CaptureHook:
    # gate: 권한 요청을 패널 화면에 넘겨 결정을 받는다. 없으면 권한 요청은 그대로 터미널 확인 창으로 간다
    # records: 프로젝트 결정 아카이브. 있으면 SessionStart 에 그 프로젝트의 유효한 기록 목록을 함께 넣는다
    # director: 디렉터 기록. 있으면 디렉터 폴더에서 띄운 세션의 SessionStart 에 디렉터의 목표, 기억, 치프 목록을 함께 넣는다
    def __init__(self, store_dir: str | Path, protocol_path: str | Path | None = None, gate: PermissionGate | None = None,
                 records: RecordStore | None = None, director: DirectorRecord | None = None):
        self.store_dir = Path(store_dir)
        self.protocol_path = Path(protocol_path) if protocol_path else None
        self.gate = gate
        self.records = records
        self.director = director
        self.splitter = ItemSplitter()

    # project: 탭의 프로젝트 폴더(패널이 OVERSEER_PROJECT 로 넘긴다). 없으면 훅 입력의 cwd
    def run(self, hook_input: dict, tab_id: str, project: str | None = None) -> str:
        event = hook_input.get('hook_event_name') or 'Stop'
        session_id = hook_input.get('session_id') or 'unknown'
        logger.info(f"hook 시작: event={event}, tab={tab_id}, session={session_id}")
        base = {'at': datetime.now(timezone.utc).isoformat(), 'session_id': session_id}
        cwd = project or hook_input.get('cwd')

        if event == 'SessionStart':
            source = hook_input.get('source')
            # session: 프로젝트에서 받은 세션 번호. 사안 ID 의 앞자리가 된다
            # records_seen: 이 세션이 받은 기록 목록의 끝. 이후 생긴 기록은 다음 입력 때 변경 고지로 알린다
            self._append(tab_id, {**base, 'event': 'session_start', 'source': source, 'cwd': hook_input.get('cwd'),
                                  'session': self._session(cwd, tab_id, session_id, source),
                                  'transcript_rows': self._rows(hook_input.get('transcript_path')),
                                  'records_seen': self._records_last(cwd)})
            return self._context(cwd)
        if event == 'UserPromptSubmit':
            if not self._started(tab_id, session_id):
                # 시작 훅이 실패해 규약을 못 받은 세션. 이번 입력에 규약과 기록 목록을 넣고 시작 기록을 남긴다
                seen = self._records_last(cwd)
                self._append(tab_id, {**base, 'event': 'session_start', 'source': 'recovered', 'cwd': hook_input.get('cwd'),
                                      'session': self._session(cwd, tab_id, session_id, 'recovered'), 'records_seen': seen})
                self._append(tab_id, {**base, 'event': 'prompt', 'prompt': hook_input.get('prompt') or '', 'records_seen': seen})
                logger.info(f"세션 시작 기록이 없어 규약을 입력과 함께 넣는다: tab={tab_id}, session={session_id}")
                return self._context(cwd)
            notice, seen = self._notice(cwd, tab_id, session_id)
            self._append(tab_id, {**base, 'event': 'prompt', 'prompt': hook_input.get('prompt') or '', 'records_seen': seen})
            return notice
        if event == 'Stop':
            # 대화 기록은 훅 한 번에 한 번만 읽는다. 수백 MB 까지 자란다
            reader, since = self._reader(hook_input), self._since(tab_id, session_id)
            ended, _ = self._scan(reader, since)
            self._recover(tab_id, base, ended)
            text, source = self._text(hook_input, reader)
            self._append(tab_id, {**base, 'event': 'turn', **self._turn(text, source, reader, since)})
            return ''
        if event == 'StopFailure':
            # API 오류(한도 초과, 로그인 만료 등)로 끝난 턴. Stop 훅은 불리지 않는다. 오류 문구를 응답으로 남긴다
            reader, since = self._reader(hook_input), self._since(tab_id, session_id)
            ended, open_turn = self._scan(reader, since)
            text = (hook_input.get('last_assistant_message') or hook_input.get('error_details')
                    or f"API 오류: {hook_input.get('error') or 'unknown'}")
            # 오류 턴의 끝 표시가 이미 붙었으면 그 턴은 끝난 턴 목록의 마지막이다
            record = self._record(text, 'stop_failure', ended.pop()) if ended and not open_turn \
                else self._turn(text, 'stop_failure', reader, since)
            self._recover(tab_id, base, ended)
            self._append(tab_id, {**base, 'event': 'turn', 'error': hook_input.get('error'), **record})
            return ''
        if event == 'Notification':
            kind = hook_input.get('notification_type')
            if kind == 'idle_prompt':
                # 입력을 기다린다. 앞에서 훅이 남기지 못한 턴이 있으면 지금 되살린다. 화면은 이 알림에서 남은 입력을 지운다
                ended, _ = self._scan(self._reader(hook_input), self._since(tab_id, session_id))
                self._recover(tab_id, base, ended)
            # 권한 확인 등 터미널에서 사용자 응답을 기다린다는 알림. 화면이 탭에 띄운다
            self._append(tab_id, {**base, 'event': 'notification', 'message': hook_input.get('message') or '', 'kind': kind})
            return ''
        if event == 'PermissionRequest':
            return self._permission(hook_input, tab_id, base)
        logger.debug(f"처리하지 않는 이벤트: {event}")
        return ''

    # 권한 요청을 기록하고 패널 화면의 결정을 기다린다. 패널이 받을 수 없으면 기다리지 않는다
    def _permission(self, hook_input: dict, tab_id: str, base: dict) -> str:
        if not self.gate or not self.gate.ready():
            logger.info("패널이 권한 결정을 받을 수 없다. 터미널 확인 창으로 넘긴다")
            return ''
        request_id = self.gate.new_id()
        self._append(tab_id, {**base, 'event': 'permission', 'request_id': request_id,
                              'tool_name': hook_input.get('tool_name'), 'tool_input': self._preview(hook_input.get('tool_input'))})
        decision = self.gate.wait(request_id)
        behavior = decision['behavior'] if decision else 'timeout'
        self._append(tab_id, {**base, 'at': datetime.now(timezone.utc).isoformat(), 'event': 'permission_done',
                              'request_id': request_id, 'behavior': behavior})
        logger.info(f"권한 결정: tool={hook_input.get('tool_name')}, behavior={behavior}")
        return self.gate.hook_output(decision)

    def _preview(self, value):
        if isinstance(value, str):
            return value if len(value) <= INPUT_PREVIEW else value[:INPUT_PREVIEW] + '…'
        if isinstance(value, dict):
            return {k: self._preview(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._preview(v) for v in value[:50]]
        return value

    # 지금 끝난 턴의 기록. 입력, 토큰 사용량, 고친 파일은 기록 파일에서 읽는다. 실패해도 응답 기록은 남긴다
    def _turn(self, text: str, source: str, reader: TranscriptReader | None, since: int | None) -> dict:
        record = self._record(text, source)
        if reader:
            try:
                record['prompts'] = reader.turn_prompts(since)
                record['system_prompts'] = reader.turn_system_prompts(since)
                record['usage'] = reader.turn_usage(since)
                record['files'] = reader.turn_files(since)
                record['transcript_rows'] = reader.row_count()
            except Exception:
                logger.exception("기록 파일 읽기 실패")
        logger.info(f"turn 캡처: source={source}, items={len(record['items'])}, text_len={len(text)}, usage={record['usage']}")
        return record

    # 턴 기록. facts: 기록 파일에서 읽은 prompts, system_prompts, usage, files, transcript_rows (없으면 모름)
    def _record(self, text: str, source: str, facts: dict | None = None) -> dict:
        facts = facts or {}
        preamble, items = self.splitter.split(text)
        return {'source': source, 'text': text, 'preamble': preamble, 'items': [item.to_dict() for item in items],
                **{k: facts.get(k) for k in ('prompts', 'system_prompts', 'usage', 'files', 'transcript_rows')}}

    # 훅이 남기지 못하고 지나간 턴을 기록 파일에서 읽은 대로 남긴다
    def _recover(self, tab_id: str, base: dict, turns: list[dict]) -> None:
        for t in turns:
            self._append(tab_id, {**base, 'event': 'turn', **self._record(t['text'], 'recovered', t)})
        if turns:
            logger.info(f"빠진 턴 {len(turns)}개를 기록 파일에서 되살림: tab={tab_id}, rows={[t['transcript_rows'] for t in turns]}")

    # 지난 기록 뒤에 끝난 턴들과, 진행 중인 턴이 있는지. 지난 기록 길이를 모르면 찾지 않는다
    def _scan(self, reader: TranscriptReader | None, since: int | None) -> tuple[list[dict], bool]:
        if not reader or since is None:
            return [], True
        try:
            return reader.ended_turns(since), reader.open_turn(since)
        except Exception:
            logger.exception("기록 파일 읽기 실패")
            return [], True

    def _reader(self, hook_input: dict) -> TranscriptReader | None:
        path = hook_input.get('transcript_path')
        return TranscriptReader(path) if path and Path(path).exists() else None

    # 이 세션에서 훅이 지난번에 남긴 기록 파일 길이. 이번 턴은 그 뒤에서 시작한다
    def _since(self, tab_id: str, session_id: str) -> int | None:
        return self._last_value(tab_id, session_id, 'transcript_rows')

    # 이 세션의 시작 기록이 있는지. 없으면 시작 훅이 실패해 규약을 못 받은 것이다
    def _started(self, tab_id: str, session_id: str) -> bool:
        path = self.store_dir / f'{tab_id}.jsonl'
        if not path.exists():
            return False
        for line in path.open(encoding='utf-8'):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get('event') == 'session_start' and row.get('session_id') == session_id:
                return True
        return False

    # 이 세션의 훅 기록에서 key 의 마지막 값
    def _last_value(self, tab_id: str, session_id: str, key: str):
        path = self.store_dir / f'{tab_id}.jsonl'
        if not path.exists():
            return None
        value = None
        for line in path.open(encoding='utf-8'):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get('session_id') == session_id and row.get(key) is not None:
                value = row[key]
        return value

    # 이 세션의 번호. 같은 claude 세션이면 그 번호, resume 이나 compact 인데 새 세션 ID 면 이 탭의 마지막 번호를 잇는다
    # 그 밖(새 탭, /clear)은 프로젝트에서 새 번호를 받는다. 받지 못하면 None(TurnBuilder 가 /clear 를 세어 매긴다)
    def _session(self, cwd: str | None, tab_id: str, session_id: str, source: str | None) -> int | None:
        if not cwd:
            return None
        try:
            journal = ProjectJournal(ProjectKey.of(cwd))
            n = journal.session_of(session_id)
            if n is None and source in ('resume', 'compact'):
                n = self._last_session(tab_id)
                if n is not None:
                    journal.attach(n, session_id, source)
            if n is None:
                n = journal.open_session(session_id, tab_id, source)
            return n
        except Exception:
            logger.exception("세션 번호 받기 실패")
            return None

    # 이 탭이 마지막으로 받은 세션 번호
    def _last_session(self, tab_id: str) -> int | None:
        path = self.store_dir / f'{tab_id}.jsonl'
        if not path.exists():
            return None
        value = None
        for line in path.open(encoding='utf-8'):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get('event') == 'session_start' and isinstance(row.get('session'), int):
                value = row['session']
        return value

    def _records_last(self, cwd: str | None) -> str | None:
        if not self.records or not cwd:
            return None
        try:
            return self.records.last_mark(ProjectKey.of(cwd))
        except Exception:
            logger.exception("기록 목록 읽기 실패")
            return None

    # 이 세션이 마지막으로 받은 뒤 다른 탭에서 생긴 기록의 변경 고지와, 이제 받은 끝
    # 받은 끝이 기록되지 않은 세션(이 기능 전에 뜬 세션)은 지금 끝부터 센다. 지난 기록을 한꺼번에 쏟지 않게
    # 예전에는 끝을 DB 의 기록 번호(정수)로 적었다. 그런 세션도 지금 끝부터 센다
    def _notice(self, cwd: str | None, tab_id: str, session_id: str) -> tuple[str, str | None]:
        last = self._records_last(cwd)
        if last is None:
            return '', None
        seen = self._last_value(tab_id, session_id, 'records_seen')
        if not isinstance(seen, str):
            return '', last
        try:
            return self.records.notice(ProjectKey.of(cwd), seen, exclude_tab=tab_id), last
        except Exception:
            logger.exception("변경 고지 만들기 실패")
            return '', seen

    def _rows(self, transcript_path: str | None) -> int | None:
        if not transcript_path:
            return None
        if not Path(transcript_path).exists():
            return 0
        try:
            return TranscriptReader(transcript_path).row_count()
        except Exception:
            logger.exception("기록 파일 읽기 실패")
            return None

    def _text(self, hook_input: dict, reader: TranscriptReader | None) -> tuple[str, str]:
        # 2.1.x 의 Stop 훅은 마지막 응답을 직접 준다. 없는 버전만 기록 파일에서 읽는다
        if hook_input.get('last_assistant_message'):
            return hook_input['last_assistant_message'], 'hook'
        if reader:
            return reader.last_turn_text(), 'transcript'
        return '', 'none'

    # 세션을 시작할 때 넣는 글: 규약, 프로젝트의 결정 기록과 용어, 디렉터 폴더면 디렉터의 목표, 기억, 치프 목록
    def _context(self, cwd: str | None) -> str:
        return '\n\n'.join(p for p in (self._protocol(), self._briefing(cwd), self._director(cwd)) if p)

    # 디렉터의 목표, 기억, 치프 목록. 경험은 넣지 않는다(디렉터가 도구로 찾는다). 읽지 못해도 규약 주입은 막지 않는다
    def _director(self, cwd: str | None) -> str:
        if not self.director or not cwd or ProjectKey.of(cwd) != ProjectKey.of(str(self.director.folder)):
            return ''
        try:
            return self.director.briefing()
        except Exception:
            logger.exception("디렉터 기록 읽기 실패")
            return ''

    # 이 프로젝트의 유효한 결정 기록과 용어. 읽지 못해도 규약 주입은 막지 않는다
    def _briefing(self, cwd: str | None) -> str:
        if not self.records or not cwd:
            return ''
        try:
            return self.records.briefing(ProjectKey.of(cwd))
        except Exception:
            logger.exception("기록 목록 읽기 실패")
            return ''

    def _protocol(self) -> str:
        if self.protocol_path and self.protocol_path.exists():
            return self.protocol_path.read_text(encoding='utf-8')
        return ''

    def _append(self, tab_id: str, record: dict) -> None:
        self.store_dir.mkdir(parents=True, exist_ok=True)
        with (self.store_dir / f'{tab_id}.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps(record, ensure_ascii=False) + '\n')
