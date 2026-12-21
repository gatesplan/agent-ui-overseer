import asyncio
import re
import shlex
from collections.abc import Callable
from pathlib import Path

from loguru import logger

from ...l0.agent_launch import AgentLaunch
from ...l0.director_record import DirectorRecord
from ...l0.hook_dialect import HookDialect
from ...l0.panel_store import PanelStore
from ...l0.record_store import RecordStore
from ...l0.work_ledger import WorkLedger
from ...l1.pty_link import PtyLink
from ...l2.agent_tab import AgentTab

# 디렉터 도구 MCP 서버 이름. 도구는 mcp__director__experience_add 처럼 보인다
DIRECTOR_MCP = 'director'
# 쉬는 동안 넣는 정리 지시. 경험 내용은 넣지 않고 몇 건인지와 번호만 알린다. 디렉터가 도구로 읽는다
REVIEW_PROMPT = (
    '쉬는 시간 정리: 지난 정리 뒤로 경험이 {count}건 늘었다({ids}). experience_view 로 읽은 뒤 다음을 한다.\n'
    '- 작업의 성격과 결과를 돌아본다\n'
    '- 사용자가 추구하는 가치를 파악한다. 반응은 reactions 로 이 사용자의 평소 반응과 견준다\n'
    '- 배울 것이 있을 때만 기억을 고친다. 배울 것이 없으면 고치지 않는다\n'
    '- 지금까지 한 작업과 견줘 새 치프가 필요한지 판단하고, 필요하면 chief_create 로 조직한다\n'
    '한 일은 [보고] 하나로 쓴다. 고친 것이 없으면 그렇다고 쓴다'
)
# 맥락을 비우기 전에 올린 카드의 원문을 답장 끝에 붙일 때 앞에 두는 줄
OLD_CARDS_HEAD = '[지난 맥락의 카드] 맥락을 비우기 전에 올린 카드라 원문을 붙인다'


# 디렉터 세션 탭. 디렉터 설정의 모델과 에포트로, 권한 확인 없이 띄우고 디렉터 도구를 붙인다
# 설정이 바뀌면 떠 있는 세션이 쉴 때 서버가 새 설정으로 이어서 다시 띄운다(AgentTab.stale)
# 쉴 때 경험을 정리하게 하고 맥락을 비운다(rest). 맥락을 비워도 앞 카드에 답할 수 있게 원문을 붙여 보낸다(send)
# 치프의 보고는 디렉터가 쉬고 사용자도 손대지 않을 때 새 입력으로 넣는다(take_mail)
class DirectorTab(AgentTab):
    # 작업도 사용자 입력도 없이 이만큼(초) 지나면 쉬는 것으로 본다
    REST_SECONDS = 300
    # 치프 보고를 넣기 전에 이만큼(초) 조용해야 한다. 사용자가 막 보낸 답장이나 쓰는 중인 처리와 겹치지 않게
    MAIL_QUIET = 3.0

    # settings: 지금 띄울 설정 {model, effort}. model 'default' 와 effort '' 는 고르지 않은 것이라 넘기지 않는다
    # director_mcp: 디렉터 도구 MCP 서버 실행 명령 {command, args}
    # record: 디렉터 기록. 정리할 경험을 찾고 어디까지 정리 지시를 넣었는지 적는다. 없으면 정리 지시를 넣지 않는다
    def __init__(self, tab_id: str, cwd: str, claude_args: str, store: PanelStore, captures_dir: Path,
                 settings: Callable[[], dict], records: RecordStore | None = None, mcp: dict | None = None,
                 director_mcp: dict | None = None, link: PtyLink | None = None, record: DirectorRecord | None = None,
                 work: WorkLedger | None = None, *, agent: str, launch: AgentLaunch, hooks: HookDialect):
        super().__init__(tab_id, cwd, claude_args, store, captures_dir, records, mcp, link, agent=agent, launch=launch, hooks=hooks)
        self.settings = settings
        self.director_mcp = director_mcp
        self.record = record
        # 치프에게 맡긴 작업 기록. 보고를 기다리는 동안은 쉬지 않고, 온 보고를 새 입력으로 넣는다
        self.work = work
        # 정리 지시를 넣을 때의 응답 수. 그보다 응답이 늘어 쉬면 정리 턴이 끝난 것이라 맥락을 비운다. 넣은 정리 턴이 없으면 None
        self._reviewing: int | None = None

    def _want(self) -> dict:
        return self.settings()

    # 설정의 모델과 에포트에 더해 권한 확인 없이 띄운다. 쉬는 동안 사람이 보지 않을 때도 일을 이어 가야 한다
    # 탭을 만들 때 남긴 인자에 이미 있으면 다시 붙이지 않는다
    def _launch_args(self) -> list[str]:
        args, skip = super()._launch_args(), self.cli.skip_permissions()
        return args if skip in shlex.split(self.claude_args) else args + [skip]

    def _mcp_servers(self) -> dict[str, dict]:
        servers = super()._mcp_servers()
        if self.director_mcp:
            servers[DIRECTOR_MCP] = {'type': 'stdio', 'command': self.director_mcp['command'],
                                     'args': list(self.director_mcp.get('args', [])), 'env': {'OVERSEER_DATA': str(self.data_dir)}}
        return servers

    # 디렉터의 기억은 디렉터 기록이 맡는다. CLI 자신의 기억은 끈다
    def launch_env(self, environ: dict[str, str]) -> dict[str, str]:
        return {**super().launch_env(environ), **self.cli.memory_off_env()}

    def state(self, draft: bool = True) -> dict:
        return {**super().state(draft), 'director': True}

    # 쉬는 시간: 작업도 사용자 입력도 없이 REST_SECONDS 가 지나면 정리하고 맥락을 비운다. 한 일 'review' | 'clear', 없으면 None
    # 지난 정리 뒤로 남긴 경험이 있으면 정리 지시를 먼저 넣고, 그 턴이 끝나 쉬면 바로 비운다. 없으면 바로 비운다
    # 넣은 경험 번호까지 정리한 것으로 적는다. 정리하다 새 경험을 남기면 다음 쉬는 시간에 다시 넣는다
    # 치프에게 맡긴 일의 보고를 기다리거나 아직 넣지 않은 보고가 있는 동안은 쉬는 것이 아니다
    async def rest(self) -> str | None:
        quiet = self.quiet()
        if not self.record or quiet is None:
            return None
        waiting = bool(self.work) and await asyncio.to_thread(self.work.director_waiting)
        # 정리 턴이 끝났으면 비운다. 응답이 오지 않은 채 쉬는 시간이 다시 지나도 더 기다리지 않고 비운다
        # 정리하는 동안 맡긴 일이 생겼으면 비우지 않고 정리만 끝낸다. 그래야 온 보고를 넣는다
        if self._reviewing is not None:
            if self.answers <= self._reviewing and quiet < self.REST_SECONDS:
                return None
            self._reviewing = None
            return None if waiting else await self._clear_context()
        if waiting or quiet < self.REST_SECONDS:
            return None
        fresh = self.record.unreviewed()
        if not fresh:
            return await self._clear_context()
        ids = [x['id'] for x in fresh]
        answers = self.answers
        await self.send(REVIEW_PROMPT.format(count=len(ids), ids=', '.join(ids)), [])
        self._reviewing = answers
        self.record.mark_reviewed(ids[-1])
        logger.info(f"쉬는 시간 정리 지시: tab={self.id}, experiences={ids}")
        return 'review'

    # 치프의 보고와 서버 알림을 새 입력으로 넣는다. 넣었으면 넣은 글 수
    # 디렉터가 쉬고(턴 사이, 확인 창 없음) MAIL_QUIET 동안 조용할 때만 넣는다
    async def take_mail(self) -> int:
        if not self.work:
            return 0
        quiet = self.quiet()
        if quiet is None or quiet < self.MAIL_QUIET:
            return 0
        mails = await asyncio.to_thread(self.work.pending, WorkLedger.DIRECTOR)
        if not mails:
            return 0
        await self.send(WorkLedger.letters(mails), [])
        await asyncio.to_thread(self.work.mark_delivered, [m['id'] for m in mails])
        logger.info(f"디렉터에게 치프 보고를 넣었다: tab={self.id}, mails={[m['id'] for m in mails]}")
        return len(mails)

    # 맥락을 비운다. 사용자가 누르는 /clear 와 달리 처리하지 않은 카드를 보류로 넘기지 않는다. 지금 맥락에 턴이 없으면 비우지 않는다
    async def _clear_context(self) -> str | None:
        built = self._build()
        if not any(t['session'] == built['session'] for t in built['turns']):
            return None
        self.touch()
        logger.info(f"쉬는 시간 클리어: tab={self.id}, session={built['session']}")
        await asyncio.to_thread(self.pty.submit, '/clear', False)
        return 'clear'

    # 답장이 가리키는 카드 가운데 맥락을 비우기 전(앞 세션)에 올린 것은 지금 맥락에 없다. 그 원문을 답장 끝에 붙인다
    async def send(self, message: str, decisions: list[tuple[str, str, str]],
                   comments: dict[str, list[dict]] | None = None) -> None:
        await super().send(message + self._old_cards(message, decisions), decisions, comments)

    def _old_cards(self, message: str, decisions: list[tuple[str, str, str]]) -> str:
        built = self._build()
        items = {i['id']: (t['session'], i) for t in built['turns'] for i in t['items']}
        cards = []
        for item_id, _, _ in decisions:
            session, item = items.get(item_id, (built['session'], None))
            if item and session < built['session'] and re.search(rf'#{re.escape(item_id)}(?!\d)', message):
                tag = f"[{item['tag']}]" if item.get('tag') else ''
                cards.append(f"#{item_id} [{item['kind']}]{tag} {item['title']}\n{item.get('body') or ''}".rstrip())
        return f'\n\n{OLD_CARDS_HEAD}\n\n' + '\n\n'.join(cards) if cards else ''
