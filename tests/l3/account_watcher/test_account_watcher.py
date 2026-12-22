import asyncio
import dataclasses

from project_manager.l2.agent_kinds import AgentKinds
from project_manager.l3.account_watcher import AccountWatcher

ROW = {'kind': 'weekly_all', 'label': '주간 전체', 'percent': 76.0, 'resets_at': None, 'severity': 'warning'}
MODEL = {'value': 'fable', 'resolvedModel': 'claude-fable-5-2', 'displayName': 'Fable 5.2', 'description': ''}


# 정해 둔 결과를 차례로 내는 가짜 계정 조회(사용량, 모델 목록). 부른 횟수를 센다
class FakePlan:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = 0

    def usage(self, env=None):
        self.calls += 1
        return self.results.pop(0)

    models = usage


def watcher_with(plan):
    kinds = AgentKinds()
    kind = kinds.get()
    # 다른 종류는 빼서 시험이 진짜 CLI 를 띄우지 않게 한다
    kinds._kinds = {kind.name: dataclasses.replace(kind, account=plan)}
    sent = []

    async def announce(message):
        sent.append(message)

    return AccountWatcher(kinds, announce), sent


# 받기 전에 온 요청은 그 받기로 채운다. 받는 중에 온 요청은 끝난 뒤 한 번만 더 받는다
# 실패하면 지난 막대를 남기고 실패만 표시한다
def test_usage_requests_coalesce_and_failure_keeps_last_rows():
    plan = FakePlan({'status': 'ok', 'limits': [ROW], 'at': 't1', 'message': ''},
                    {'status': 'error', 'limits': [], 'at': 't2', 'message': '시간 초과'})
    watcher, sent = watcher_with(plan)

    async def scenario():
        watcher.check_usage()
        watcher.check_usage()
        # 받기 작업이 CLI 를 띄우고 기다리는 중
        await asyncio.sleep(0)
        watcher.check_usage()
        await watcher.check_usage()

    asyncio.run(scenario())
    assert plan.calls == 2
    assert [m['type'] for m in sent] == ['usage', 'usage']
    assert watcher.usage['claude'] == {'status': 'error', 'limits': [ROW], 'at': 't1', 'message': '시간 초과'}


# 모델 목록은 받는 대로 알린다. 받지 못하면 지난 목록을 남기고 실패만 표시한다
def test_models_fetch_announces_and_failure_keeps_last_list():
    catalog = FakePlan({'status': 'ok', 'models': [MODEL], 'at': 't1', 'message': ''},
                       {'status': 'error', 'models': [], 'at': 't2', 'message': '시간 초과'})
    watcher, sent = watcher_with(catalog)

    async def scenario():
        watcher.check_models()
        # 받는 중에 온 요청은 더 띄우지 않는다
        await watcher.check_models()
        await watcher.check_models()

    asyncio.run(scenario())
    assert catalog.calls == 2
    assert [m['type'] for m in sent] == ['models', 'models']
    assert watcher.models['claude'] == {'status': 'error', 'models': [MODEL], 'at': 't1', 'message': '시간 초과'}


# 메뉴를 열 때마다 다시 받는다. 받은 때만 다르면 알리지 않고, 목록이 바뀌면 알린다
def test_models_refresh_announces_only_changes():
    newer = {**MODEL, 'displayName': 'Fable 5.3'}
    catalog = FakePlan({'status': 'ok', 'models': [MODEL], 'at': 't1', 'message': ''},
                       {'status': 'ok', 'models': [MODEL], 'at': 't2', 'message': ''},
                       {'status': 'ok', 'models': [newer], 'at': 't3', 'message': ''})
    watcher, sent = watcher_with(catalog)

    async def scenario():
        for _ in range(3):
            await watcher.check_models()

    asyncio.run(scenario())
    assert catalog.calls == 3
    assert len(sent) == 2
    assert watcher.models['claude']['models'] == [newer]


# 고른 값을 CLI 가 받는지. 목록이나 받는 단계를 모르면 가리지 않는다
def test_refusal_and_fit_follow_the_listed_efforts():
    watcher, _ = watcher_with(FakePlan())
    assert watcher.refusal('opus', 'max') is None
    assert watcher.fit({'model': 'opus', 'effort': 'max'}) == {'model': 'opus', 'effort': 'max'}

    watcher.models['claude'] = {'status': 'ok', 'models': [{'value': 'opus', 'efforts': ['low', 'high']}, {'value': 'old'}]}
    watcher.models['agy'] = {'status': 'ok', 'models': [{'value': 'gemini'}]}
    assert watcher.refusal('opus', 'high') is None and watcher.refusal('old', 'max') is None
    assert '받지 않는다' in watcher.refusal('opus', 'max')
    assert '목록에 없는' in watcher.refusal('gemini') and watcher.refusal('gemini', agent='agy') is None
    assert watcher.fit({'model': 'opus', 'effort': 'max'}) == {'model': 'opus', 'effort': ''}
    assert watcher.fit({'model': 'opus', 'effort': 'low'}) == {'model': 'opus', 'effort': 'low'}
