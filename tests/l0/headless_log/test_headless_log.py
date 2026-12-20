import json

from project_manager.l0.headless_log import HeadlessLog


def line(row):
    return json.dumps(row, ensure_ascii=False) + '\n'


INIT = {'type': 'system', 'subtype': 'init', 'model': 'claude-haiku', 'session_id': 's'}
ECHO = {'type': 'user', 'isReplay': True, 'message': {'role': 'user', 'content': '[치프 지시: T-1 · J-1]\n고친다'}}
SAY = {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '보겠다'},
                                                    {'type': 'tool_use', 'name': 'Bash', 'input': {'command': 'ls'}}]}}
FAIL = {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'is_error': True, 'content': [{'type': 'text', 'text': '없다'}]}]}}
DONE = {'type': 'result', 'subtype': 'success', 'result': '끝남', 'is_error': False, 'duration_ms': 1200}


# 새로 붙은 줄만 읽고, 쓰는 중인 마지막 줄과 JSON 이 아닌 줄은 넘긴다. 시작 자리 앞은 지난 실행이라 읽지 않는다
def test_poll_reads_only_complete_new_lines(tmp_path):
    path = tmp_path / 'a.jsonl'
    path.write_text(line(DONE), encoding='utf-8')
    log = HeadlessLog(path, path.stat().st_size)
    with path.open('a', encoding='utf-8') as f:
        f.write(line(INIT) + 'not json\n' + line(ECHO) + '{"type": "assi')
    assert [e['type'] for e in log.poll()] == ['system', 'user']
    assert log.inputs == 1 and log.results == 0
    with path.open('a', encoding='utf-8') as f:
        f.write('stant", "message": {"content": []}}\n' + line(DONE))
    assert [e['type'] for e in log.poll()] == ['assistant', 'result']
    assert log.results == 1 and log.poll() == []


# 화면에 보일 진행 줄: 시작, 받은 글, 답, 도구, 도구 오류, 턴 끝
def test_entries():
    rows = HeadlessLog.entries([INIT, ECHO, SAY, FAIL, DONE])
    assert [r['kind'] for r in rows] == ['start', 'input', 'text', 'tool', 'tool_error', 'result']
    assert rows[1]['text'].startswith('[치프 지시: T-1')
    assert rows[3] == {'kind': 'tool', 'name': 'Bash', 'text': 'ls'}
    assert rows[4]['text'] == '없다'
    assert rows[5]['text'] == '끝남' and rows[5]['ms'] == 1200 and rows[5]['error'] is False
