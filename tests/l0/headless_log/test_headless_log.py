import json

from project_manager.l0.headless_log import HeadlessLog


def line(row):
    return json.dumps(row, ensure_ascii=False) + '\n'


INIT = {'type': 'system', 'subtype': 'init', 'model': 'claude-haiku', 'session_id': 's'}
ECHO = {'type': 'user', 'isReplay': True, 'message': {'role': 'user', 'content': '[치프 지시: T-1 · J-1]\n고친다'}}
DONE = {'type': 'result', 'subtype': 'success', 'result': '끝남', 'is_error': False, 'duration_ms': 1200}


# 새로 붙은 줄만 읽고, 쓰는 중인 마지막 줄과 JSON 이 아닌 줄은 넘긴다. 시작 자리 앞은 지난 실행이라 읽지 않는다
def test_poll_reads_only_complete_new_lines(tmp_path):
    path = tmp_path / 'a.jsonl'
    path.write_text(line(DONE), encoding='utf-8')
    log = HeadlessLog(path, path.stat().st_size)
    with path.open('a', encoding='utf-8') as f:
        f.write(line(INIT) + 'not json\n' + line(ECHO) + '{"type": "assi')
    assert [e['type'] for e in log.poll()] == ['system', 'user']
    with path.open('a', encoding='utf-8') as f:
        f.write('stant", "message": {"content": []}}\n' + line(DONE))
    assert [e['type'] for e in log.poll()] == ['assistant', 'result']
    assert log.poll() == []
