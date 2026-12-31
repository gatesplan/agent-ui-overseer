import json

from project_manager.l1.antigravity_cli import AgyTranscript


def user(text):
    return {'source': 'USER_EXPLICIT', 'type': 'USER_INPUT', 'content': f'<USER_REQUEST>\n{text}\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\n.\n</ADDITIONAL_METADATA>'}


def reply(text=None, calls=None, **tokens):
    row = {'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'model': 'gemini-helium-low', 'input_tokens': 10, 'cache_read_tokens': 5,
           'output_tokens': 2, **tokens}
    if text:
        row['content'] = text
    if calls:
        row['tool_calls'] = calls
    return row


SYSTEM = {'source': 'SYSTEM_SDK', 'type': 'SYSTEM_MESSAGE', 'content': '훅이 넣은 규약'}
WRITE = [{'name': 'write_file', 'args': {'Path': 'C:/p/a.txt', 'Content': 'hi'}}]


def write(path, rows):
    path.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')


# 세션 시작 훅이 남긴 줄 수(1)는 첫 입력 뒤를 가리킨다. 턴 경계는 입력 단계로 정한다
def test_first_turn_reads_from_its_input_even_when_since_is_past_it(tmp_path):
    path = tmp_path / 'transcript_full.jsonl'
    write(path, [user('2+3?'), SYSTEM, reply(calls=WRITE), {'type': 'GENERIC', 'content': 'Created file.'}, reply('5')])
    t = AgyTranscript().open(path)
    assert t.row_count() == 5
    assert t.last_turn_text() == '5'
    # 감싼 표시와 덧붙임을 벗긴 사용자의 글
    assert t.turn_prompts(1) == ['2+3?']
    assert t.turn_system_prompts(1) == []
    assert t.turn_files(1) == ['C:/p/a.txt']
    assert t.turn_usage(1) == {'model': 'gemini-helium-low', 'calls': 2, 'tools': 1, 'input_tokens': 20,
                               'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 10, 'output_tokens': 4}
    assert t.ended_turns(1) == [] and t.open_turn(1)


# 훅이 남기지 못한 턴: 지난 기록 뒤에서 끝났고 마지막 턴이 아닌 것
def test_ended_turns_are_the_missed_ones_before_the_last(tmp_path):
    path = tmp_path / 'transcript_full.jsonl'
    write(path, [user('하나'), reply('1'), user('둘'), reply('2'), user('셋'), reply('3')])
    t = AgyTranscript().open(path)
    assert [(x['text'], x['prompts']) for x in t.ended_turns(2)] == [('2', ['둘'])]
    assert t.ended_turns(2)[0]['transcript_rows'] == 4
    assert t.ended_turns(4) == []
    assert t.last_turn_text() == '3'


# 백그라운드 작업이 끝나 스스로 깨어난 턴: 새 입력 단계 없이 응답이 이어진다. 앞서 남긴 응답은 되풀이하지 않는다
def test_woken_turn_reads_only_after_since(tmp_path):
    path = tmp_path / 'transcript_full.jsonl'
    rows = [user('시험 돌려'), reply('돌리는 중', calls=WRITE), SYSTEM, reply('통과')]
    write(path, rows)
    t = AgyTranscript().open(path)
    assert (t.last_turn_text(2), t.turn_prompts(2), t.turn_system_prompts(2)) == ('통과', [], ['시험 돌려'])
    assert t.turn_files(2) == [] and t.turn_usage(2)['calls'] == 1
    # 깨어난 턴의 끝 훅이 빠진 채 다음 입력이 왔으면 남기지 않은 부분만 되살린다
    write(path, [*rows, user('다음'), reply('응')])
    ended = AgyTranscript().open(path).ended_turns(2)
    assert [(x['text'], x['prompts'], x['system_prompts']) for x in ended] == [('통과', [], ['시험 돌려'])]
    # 응답 없이 시스템 메시지만 붙었으면 되살릴 턴이 없다
    write(path, [*rows[:3], user('다음'), reply('응')])
    assert AgyTranscript().open(path).ended_turns(2) == []


# 응답 도중에 넣은 입력은 진행 중인 턴에 흡수된다. 따로 끝난 턴으로 되살리지 않는다
def test_input_during_a_response_stays_in_the_same_turn(tmp_path):
    path = tmp_path / 'transcript_full.jsonl'
    rows = [user('검사해 줘'), reply('살펴본다', calls=WRITE), user('이것도 봐'), reply(calls=WRITE), user('그리고'), reply('다 봤다')]
    write(path, rows)
    t = AgyTranscript().open(path)
    assert t.ended_turns(0) == []
    assert t.turn_prompts(0) == ['검사해 줘', '이것도 봐', '그리고']
    assert t.last_turn_text(0) == '살펴본다\n\n다 봤다' and t.turn_usage(0)['calls'] == 3
    # 깨어난 턴 도중에 넣은 입력: 앞서 받은 글만 시스템 입력으로, 새로 넣은 글은 입력으로 준다
    write(path, [user('시험 돌려'), reply('돌리는 중'), SYSTEM, reply(calls=WRITE), user('어때?'), reply('통과')])
    t = AgyTranscript().open(path)
    assert (t.ended_turns(2), t.turn_prompts(2), t.turn_system_prompts(2), t.last_turn_text(2)) == ([], ['어때?'], ['시험 돌려'], '통과')


def test_open_accepts_path_without_jsonl_and_missing_file(tmp_path):
    path = tmp_path / 'transcript_full.jsonl'
    write(path, [user('x'), reply('y')])
    assert AgyTranscript().open(tmp_path / 'transcript_full').row_count() == 2
    assert AgyTranscript().open(tmp_path / 'none.jsonl') is None
    empty = tmp_path / 'empty.jsonl'
    write(empty, [])
    t = AgyTranscript().open(empty)
    assert (t.turn_prompts(), t.turn_usage(), t.last_turn_text(), t.open_turn()) == (None, None, '', False)
