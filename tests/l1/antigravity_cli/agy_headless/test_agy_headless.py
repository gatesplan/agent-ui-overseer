import json

from project_manager.l1.antigravity_cli import AgyHeadless

# 2026-12-21 agy 1.6.1 의 stream-json 출력을 줄인 것
ROWS = [
    {'event': 'init', 'conversation_id': 'c1', 'init': {'model': 'gemini-helium-low', 'cwd': 'C:/p'}},
    {'event': 'step_update', 'step_update': {'conversation_id': 'c1', 'step_index': 0, 'state': 'DONE', 'step_type': 'user_input'}},
    {'event': 'step_update', 'step_update': {'step_index': 2, 'state': 'DONE', 'step_type': 'tool', 'tool_name': 'run_command',
                                             'tool_info': {'name': 'run_command', 'parameters': {'CommandLine': 'git status'}}}},
    {'event': 'step_update', 'step_update': {'step_index': 3, 'state': 'ACTIVE', 'step_type': 'agent_response', 'text_delta': '깨끗'}},
    {'event': 'step_update', 'step_update': {'step_index': 3, 'state': 'DONE', 'step_type': 'agent_response', 'text_delta': '하다\n'}},
    {'event': 'result', 'result': {'conversation_id': 'c1', 'status': 'SUCCESS', 'response': '깨끗하다\n', 'duration_seconds': 9.35}},
]


def test_input_and_result_lines():
    d = AgyHeadless()
    assert json.loads(d.input_line('해 줘')) == {'event': 'user', 'message': {'content': '해 줘'}}
    assert [d.is_input(r) for r in ROWS] == [False, True, False, False, False, False]
    assert d.result(ROWS[-1]) == {'text': '깨끗하다\n', 'error': False, 'reason': 'SUCCESS'}
    assert d.result({'event': 'result', 'result': {'status': 'ERROR'}})['error']
    assert d.result(ROWS[0]) is None


def test_entries_join_text_deltas_per_step():
    out = AgyHeadless().entries(ROWS)
    assert [e['kind'] for e in out] == ['start', 'input', 'tool', 'text', 'result']
    assert out[0]['session_id'] == 'c1'
    assert out[2]['text'] == 'git status'
    assert out[3]['text'] == '깨끗하다'
    assert out[4]['ms'] == 9350
