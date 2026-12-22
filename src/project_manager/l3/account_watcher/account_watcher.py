import asyncio
import os
from collections.abc import Awaitable, Callable

from loguru import logger

from ...l1.child_env import ChildEnv
from ...l2.agent_kinds import AgentKinds


# CLI 계정마다 사용량과 고를 수 있는 모델 목록을 최신으로 지킨다. 바뀌면 announce 로 알린다
# 고른 모델과 에포트를 그 CLI 가 받는지도 이 목록으로 가린다
class AccountWatcher:
    # announce: 화면에 보낼 알림 {type: usage | models, ...} 을 받는 함수
    def __init__(self, kinds: AgentKinds, announce: Callable[[dict], Awaitable[None]]):
        self.kinds = kinds
        self.announce = announce
        # 탭 아래 사용량 막대. 계정 단위라 에이전트 종류마다 하나: {종류 이름: AccountProbe.usage 결과}
        self.usage: dict[str, dict] = {}
        # 커맨드 패널 머리줄의 모델 교체 목록. 에이전트 종류마다 하나: {종류 이름: AccountProbe.models 결과}
        self.models: dict[str, dict] = {}
        self._usage_task: asyncio.Task | None = None
        # 사용량을 다시 받을 에이전트 종류. 받는 중에 생긴 것은 그 받기가 끝난 뒤 한 번 더 받는다
        self._usage_due: set[str] = set()
        self._models_task: asyncio.Task | None = None

    # 사용량을 다시 받는다. agents: 받을 에이전트 종류(응답이 끝난 탭의 종류). None 이면 모든 종류
    # 받는 중이면 끝난 뒤 한 번 더 받는다. 여러 탭의 응답이 겹쳐도 종류마다 CLI 를 하나만 띄운다. 받는 작업을 돌려준다
    def check_usage(self, agents: set[str] | None = None) -> asyncio.Task:
        self._usage_due |= agents if agents is not None else {kind.name for kind in self.kinds.all()}
        if not self._usage_task or self._usage_task.done():
            self._usage_task = asyncio.create_task(self._fetch_usage())
        return self._usage_task

    # 모델 목록을 다시 받는다. 받는 중이면 그대로 둔다. 받는 작업을 돌려준다
    def check_models(self) -> asyncio.Task:
        if not self._models_task or self._models_task.done():
            self._models_task = asyncio.create_task(self._fetch_models())
        return self._models_task

    def cancel(self) -> None:
        for task in (self._usage_task, self._models_task):
            if task:
                task.cancel()

    # 고른 모델이나 에포트를 받지 않는 까닭. 받으면 None. 목록을 아직 받지 못했으면 가리지 않는다. agent 가 없으면 기본 종류
    def refusal(self, model: str, effort: str | None = None, agent: str | None = None) -> str | None:
        listed = self._listed(agent)
        if listed and not any(m['value'] == model for m in listed):
            return f'CLI 가 알려 준 모델 목록에 없는 값이다: {model}'
        if effort and not self._takes(model, effort, agent):
            return f'{model} 은(는) 에포트 {effort} 를 받지 않는다'
        return None

    # 띄울 설정 {model, effort} 에서 고른 모델이 받지 않는 에포트를 뺀다. 기본 종류로 띄우는 디렉터와 치프가 쓴다
    def fit(self, settings: dict) -> dict:
        return settings if self._takes(settings['model'], settings['effort']) else {**settings, 'effort': ''}

    # 그 모델이 받는 에포트인가. 모델이나 받는 단계를 모르면 받는 것으로 본다
    def _takes(self, model: str, effort: str, agent: str | None = None) -> bool:
        entry = next((m for m in self._listed(agent) if m['value'] == model), None)
        levels = entry.get('efforts') if entry else None
        return not isinstance(levels, list) or effort in levels

    def _listed(self, agent: str | None) -> list[dict]:
        return (self.models.get(agent or self.kinds.get().name) or {}).get('models') or []

    # 받지 못하면 지난 값을 남기고 실패만 표시한다. 막대가 사라지지 않게
    async def _fetch_usage(self) -> None:
        while self._usage_due:
            due, self._usage_due = self._usage_due, set()
            for kind in [k for k in self.kinds.all() if k.name in due]:
                try:
                    result = await asyncio.to_thread(kind.account.usage, ChildEnv.build(dict(os.environ), kind.launch))
                except Exception as e:
                    logger.exception("사용량 받기 실패")
                    result = {'status': 'error', 'limits': [], 'message': str(e)}
                last = self.usage.get(kind.name)
                if result['status'] != 'ok':
                    logger.info(f"사용량 받기 실패: {kind.name} {result['status']} {result.get('message')}")
                    if last and last.get('limits'):
                        result = {**last, 'status': result['status'], 'message': result.get('message', '')}
                self.usage[kind.name] = result
            await self.announce({'type': 'usage', 'usage': self.usage})

    # 받지 못하면 지난 목록을 남기고 실패만 표시한다. 종류마다 받는 대로, 받은 때(at) 말고 달라진 것이 있을 때만 알린다
    async def _fetch_models(self) -> None:
        for kind in self.kinds.all():
            try:
                result = await asyncio.to_thread(kind.account.models, ChildEnv.build(dict(os.environ), kind.launch))
            except Exception as e:
                logger.exception("모델 목록 받기 실패")
                result = {'status': 'error', 'models': [], 'message': str(e)}
            last = self.models.get(kind.name)
            if result['status'] != 'ok':
                logger.info(f"모델 목록 받기 실패: {kind.name} {result['status']} {result.get('message')}")
                if last and last.get('models'):
                    result = {**last, 'status': result['status'], 'message': result.get('message', '')}
            self.models[kind.name] = result
            if {**result, 'at': None} != {**(last or {}), 'at': None}:
                await self.announce({'type': 'models', 'models': self.models})
