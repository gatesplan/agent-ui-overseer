import json
from datetime import datetime, timezone
from pathlib import Path

from loguru import logger

from ...l0.director_record import DirectorRecord
from ...l0.project_journal import ProjectJournal
from ...l0.project_key import ProjectKey
from ...l0.hook_dialect import HookDialect, HookEvent
from ...l0.record_store import RecordStore
from ...l0.transcript import Transcript
from ...l1.item_splitter import ItemSplitter


# 패널이 띄운 세션의 훅 진입점. 세션 시작, 입력, 턴 끝, 터미널에서 사용자를 기다린다는 알림을 탭별 JSONL 에 쌓는다
# SessionStart 에는 사안 규약을 돌려줘 세션 컨텍스트에 넣는다. 권한 확인은 터미널에서 답하고, 화면은 알림으로 알린다
# 훅 입력과 출력은 그 CLI 의 훅 규칙(hooks)으로, 대화 기록은 그 CLI 의 기록 읽기(transcript)로 다룬다
class CaptureHook:
    # records: 프로젝트 결정 아카이브. 있으면 SessionStart 에 그 프로젝트의 유효한 기록 목록을 함께 넣는다
    # director: 디렉터 기록. 있으면 디렉터 폴더에서 띄운 세션의 SessionStart 에 디렉터의 목표, 기억, 치프 목록을 함께 넣는다
    # agent: 훅을 건 에이전트 종류 이름. 세션 시작 기록에 남겨 이어서 띄울 때 같은 CLI 의 대화인지 가린다
    def __init__(self, store_dir: str | Path, hooks: HookDialect, transcript: Transcript, protocol_path: str | Path | None = None,
                 records: RecordStore | None = None, director: DirectorRecord | None = None, agent: str | None = None):
        self.agent = agent
        self.store_dir = Path(store_dir)
        self.hooks = hooks
        self.transcript = transcript
        self.protocol_path = Path(protocol_path) if protocol_path else None
        self.records = records
        self.director = director
        self.splitter = ItemSplitter()

    # project: 탭의 프로젝트 폴더(패널이 OVERSEER_PROJECT 로 넘긴다). 없으면 훅 입력의 cwd
    def run(self, hook_input: dict, tab_id: str, project: str | None = None) -> str:
        event = self.hooks.read(hook_input)
        session_id = event.session_id
        logger.info(f"hook 시작: event={event.name}, tab={tab_id}, session={session_id}")
        base = {'at': datetime.now(timezone.utc).isoformat(), 'session_id': session_id}
        cwd = project or event.cwd

        if event.kind == 'start':
            source = event.source
            # session: 프로젝트에서 받은 세션 번호. 사안 ID 의 앞자리가 된다
            # records_seen: 이 세션이 받은 기록 목록의 끝. 이후 생긴 기록은 다음 입력 때 변경 고지로 알린다
            self._append(tab_id, {**base, 'event': 'session_start', 'source': source, 'cwd': event.cwd, 'agent': self.agent,
                                  'session': self._session(cwd, tab_id, session_id, source),
                                  'transcript_rows': self._rows(event.transcript),
                                  'records_seen': self._records_last(cwd)})
            return self._reply(event, self._context(cwd))
        if event.kind == 'prompt':
            if not self._started(tab_id, session_id):
                # 시작 훅이 실패해 규약을 못 받은 세션. 이번 입력에 규약과 기록 목록을 넣고 시작 기록을 남긴다
                seen = self._records_last(cwd)
                self._append(tab_id, {**base, 'event': 'session_start', 'source': 'recovered', 'cwd': event.cwd, 'agent': self.agent,
                                      'session': self._session(cwd, tab_id, session_id, 'recovered'), 'records_seen': seen})
                self._append(tab_id, {**base, 'event': 'prompt', 'prompt': event.prompt, 'records_seen': seen})
                logger.info(f"세션 시작 기록이 없어 규약을 입력과 함께 넣는다: tab={tab_id}, session={session_id}")
                return self._reply(event, self._context(cwd))
            notice, seen = self._notice(cwd, tab_id, session_id)
            self._append(tab_id, {**base, 'event': 'prompt', 'prompt': event.prompt, 'records_seen': seen})
            return self._reply(event, notice)
        if event.kind == 'stop':
            # 대화 기록은 훅 한 번에 한 번만 읽는다. 수백 MB 까지 자란다
            reader, since = self._reader(event), self._since(tab_id, session_id)
            ended, _ = self._scan(reader, since)
            self._recover(tab_id, base, ended)
            text, source = self._text(event, reader, since)
            self._append(tab_id, {**base, 'event': 'turn', **self._turn(text, source, reader, since)})
            return self._reply(event, '')
        if event.kind == 'failure':
            # API 오류(한도 초과, 로그인 만료 등)로 끝난 턴. 턴 끝 훅은 불리지 않는다. 오류 문구를 응답으로 남긴다
            reader, since = self._reader(event), self._since(tab_id, session_id)
            ended, open_turn = self._scan(reader, since)
            text = event.text or event.error_details or f"API 오류: {event.error or 'unknown'}"
            # 오류 턴의 끝 표시가 이미 붙었으면 그 턴은 끝난 턴 목록의 마지막이다
            record = self._record(text, 'stop_failure', ended.pop()) if ended and not open_turn \
                else self._turn(text, 'stop_failure', reader, since)
            self._recover(tab_id, base, ended)
            self._append(tab_id, {**base, 'event': 'turn', 'error': event.error, **record})
            return self._reply(event, '')
        if event.kind == 'notice':
            kind = event.notice
            if kind == 'idle_prompt':
                # 입력을 기다린다. 앞에서 훅이 남기지 못한 턴이 있으면 지금 되살린다. 화면은 이 알림에서 남은 입력을 지운다
                ended, _ = self._scan(self._reader(event), self._since(tab_id, session_id))
                self._recover(tab_id, base, ended)
            # 권한 확인 등 터미널에서 사용자 응답을 기다린다는 알림. 화면이 탭에 띄운다
            self._append(tab_id, {**base, 'event': 'notification', 'message': event.message, 'kind': kind})
            return self._reply(event, '')
        logger.debug(f"처리하지 않는 이벤트: {event.name}")
        return self._reply(event, '')

    # 세션 맥락에 넣을 글을 그 CLI 의 훅 출력으로. 넣을 글이 없을 때 무엇을 내보낼지도 그 CLI 의 훅 규칙이 정한다
    def _reply(self, event: HookEvent, text: str) -> str:
        return self.hooks.reply(event, text)

    # 지금 끝난 턴의 기록. 입력, 토큰 사용량, 고친 파일은 기록 파일에서 읽는다. 실패해도 응답 기록은 남긴다
    def _turn(self, text: str, source: str, reader: Transcript | None, since: int | None) -> dict:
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
    def _scan(self, reader: Transcript | None, since: int | None) -> tuple[list[dict], bool]:
        if not reader or since is None:
            return [], True
        try:
            return reader.ended_turns(since), reader.open_turn(since)
        except Exception:
            logger.exception("기록 파일 읽기 실패")
            return [], True

    def _reader(self, event: HookEvent) -> Transcript | None:
        return self.transcript.open(event.transcript) if event.transcript else None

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
        try:
            reader = self.transcript.open(transcript_path)
            return reader.row_count() if reader else 0
        except Exception:
            logger.exception("기록 파일 읽기 실패")
            return None

    # 훅이 응답 글을 주면 그것을, 주지 않으면(예전 판, 응답 글이 없는 CLI) 기록 파일에서 읽는다
    def _text(self, event: HookEvent, reader: Transcript | None, since: int | None) -> tuple[str, str]:
        if event.text:
            return event.text, 'hook'
        if reader:
            return reader.last_turn_text(since), 'transcript'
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
