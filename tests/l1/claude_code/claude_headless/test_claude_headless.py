import json

from project_manager.l1.claude_code import ClaudeHeadless

INIT = {'type': 'system', 'subtype': 'init', 'model': 'claude-haiku', 'session_id': 's'}
ECHO = {'type': 'user', 'isReplay': True, 'message': {'role': 'user', 'content': '[치프 지시: T-1 · J-1]\n고친다'}}
SAY = {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '보겠다'},
                                                    {'type': 'tool_use', 'name': 'Bash', 'input': {'command': 'ls'}}]}}
FAIL = {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'is_error': True, 'content': [{'type': 'text', 'text': '없다'}]}]}}
DONE = {'type': 'result', 'subtype': 'success', 'result': '끝남', 'is_error': False, 'duration_ms': 1200}


# 넣는 줄은 user 메시지 하나. 되돌아온 줄로 턴이 시작된 것을 알고, result 줄로 턴 끝과 실패를 안다
def test_input_line_echo_and_result():
    h = ClaudeHeadless()
    assert json.loads(h.input_line('고친다')) == {'type': 'user', 'message': {'role': 'user', 'content': '고친다'}}
    assert h.is_input(ECHO) and not h.is_input(FAIL)
    assert h.result(SAY) is None
    assert h.result(DONE) == {'text': '끝남', 'error': False, 'reason': 'success'}
    assert h.result({'type': 'result', 'subtype': 'error_max_turns', 'is_error': False})['error'] is True


# 화면에 보일 진행 줄: 시작, 받은 글, 답, 도구, 도구 오류, 턴 끝
def test_entries():
    rows = ClaudeHeadless().entries([INIT, ECHO, SAY, FAIL, DONE])
    assert [r['kind'] for r in rows] == ['start', 'input', 'text', 'tool', 'tool_error', 'result']
    assert rows[1]['text'].startswith('[치프 지시: T-1')
    assert rows[3] == {'kind': 'tool', 'name': 'Bash', 'text': 'ls'}
    assert rows[4]['text'] == '없다'
    assert rows[5]['text'] == '끝남' and rows[5]['ms'] == 1200 and rows[5]['error'] is False
