import json

from project_manager.l1.claude_code import ClaudeTranscript


def _write(path, rows):
    path.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in rows) + '\n', encoding='utf-8')


def test_last_turn_text_skips_tool_results_and_old_turns(tmp_path):
    path = tmp_path / 't.jsonl'
    _write(path, [
        {'type': 'user', 'message': {'content': '첫 질문'}},
        {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '이전 턴'}]}},
        {'type': 'user', 'message': {'content': '두 번째 질문'}},
        {'type': 'assistant', 'message': {'content': [{'type': 'thinking', 'thinking': '...'}]}},
        {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '확인합니다.'}]}},
        {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Read'}]}},
        {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'content': 'x'}]}},
        {'type': 'user', 'isMeta': True, 'message': {'content': '주입된 메타'}},
        {'type': 'assistant', 'isSidechain': True, 'message': {'content': [{'type': 'text', 'text': '서브에이전트'}]}},
        {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '### [보고] 끝'}]}},
    ])
    assert ClaudeTranscript(path).last_turn_text() == '확인합니다.\n\n### [보고] 끝'


def test_truncated_last_line_is_ignored(tmp_path):
    path = tmp_path / 't.jsonl'
    _write(path, [
        {'type': 'user', 'message': {'content': '질문'}},
        {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '답'}]}},
    ])
    with path.open('a', encoding='utf-8') as f:
        f.write('{"type": "assist')
    assert ClaudeTranscript(path).last_turn_text() == '답'


def test_turn_prompts_after_last_turn_end_with_interrupt_merged(tmp_path):
    path = tmp_path / 't.jsonl'
    _write(path, [
        {'type': 'user', 'message': {'content': '이전 턴 입력'}},
        {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '이전 응답'}]}},
        {'type': 'system', 'subtype': 'turn_duration'},
        {'type': 'user', 'message': {'content': '상태 확인'}},
        {'type': 'user', 'message': {'content': [{'type': 'text', 'text': '[Request interrupted by user]'}]}},
        {'type': 'user', 'message': {'content': '계속해봐'}},
        {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'content': 'x'}]}},
        {'type': 'user', 'isMeta': True, 'message': {'content': '주입된 메타'}},
        {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '응답'}]}},
    ])
    assert ClaudeTranscript(path).turn_prompts() == ['상태 확인', '계속해봐']


def test_prompt_absorbed_mid_turn_counts_as_turn_prompt(tmp_path):
    # 작업 중에 넣은 입력은 queued_command 첨부로 남는다. 턴 입력에 넣고, 응답 텍스트는 흡수 앞뒤를 모두 잇는다
    path = tmp_path / 't.jsonl'
    _write(path, [
        {'type': 'user', 'message': {'content': '변경사항 확인'}},
        {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '확인합니다.'}]}},
        {'type': 'queue-operation', 'operation': 'enqueue', 'content': '유료 API 부르나?'},
        {'type': 'attachment', 'attachment': {'type': 'queued_command', 'prompt': '유료 API 부르나?', 'commandMode': 'prompt'}},
        {'type': 'attachment', 'attachment': {'type': 'queued_command', 'prompt': '/effort', 'commandMode': 'bash'}},
        {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '부르지 않았습니다.'}]}},
    ])
    reader = ClaudeTranscript(path)
    assert reader.turn_prompts() == ['변경사항 확인', '유료 API 부르나?']
    assert reader.last_turn_text() == '확인합니다.\n\n부르지 않았습니다.'


def test_system_prompt_is_not_turn_prompt(tmp_path):
    # 작업 알림은 user 줄로 남아 새 응답을 부르지만 사용자 입력이 아니다. 응답 텍스트의 경계로는 쓴다
    path = tmp_path / 't.jsonl'
    _write(path, [
        {'type': 'user', 'origin': {'kind': 'human'}, 'promptSource': 'typed', 'message': {'content': '실측해 봐'}},
        {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '끝났습니다.'}]}},
        {'type': 'system', 'subtype': 'turn_duration'},
        {'type': 'user', 'origin': {'kind': 'task-notification', 'producer': 'session-task'}, 'promptSource': 'system',
         'message': {'content': '<task-notification>감시 만료</task-notification>'}},
        {'type': 'attachment', 'attachment': {'type': 'queued_command', 'prompt': '<task-notification>x</task-notification>',
                                              'commandMode': 'task-notification'}},
        {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '다시 걸지 않습니다.'}]}},
    ])
    reader = ClaudeTranscript(path)
    assert reader.turn_prompts() == []
    assert reader.last_turn_text() == '다시 걸지 않습니다.'


def test_scheduled_wakeup_is_system_prompt_not_turn_prompt(tmp_path):
    # 예약 깨우기(/loop wakeup)는 isMeta, promptSource=system 인 user 줄로 남는다. 입력 훅은 불리니 시스템 입력으로 따로 알린다
    path = tmp_path / 't.jsonl'
    end = {'type': 'system', 'subtype': 'turn_duration'}
    rows = [
        {'type': 'user', 'origin': {'kind': 'human'}, 'promptSource': 'typed', 'message': {'content': '원인 찾아 줘'}},
        {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '찾는 중입니다.'}]}},
        end,
        {'type': 'system', 'subtype': 'scheduled_task_fire', 'prompt': 'fuzz 결과 확인'},
        {'type': 'user', 'isMeta': True, 'promptSource': 'system', 'wakeupSource': 'loop_wakeup', 'turnOrigin': 'scheduled',
         'message': {'content': 'fuzz 결과 확인'}},
        {'type': 'user', 'promptSource': 'system', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 't', 'content': 'ok'}]}},
        {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '찾았습니다.'}]}},
    ]
    # Stop 훅 때: 깨우기 턴의 끝 표시는 아직 없다
    _write(path, rows)
    reader = ClaudeTranscript(path)
    assert reader.turn_prompts() == []
    assert reader.turn_system_prompts() == ['fuzz 결과 확인']
    # 끝난 턴으로 다시 보면 사람이 친 입력은 시스템 입력이 아니다
    _write(path, rows + [end])
    ended = ClaudeTranscript(path).ended_turns(0)
    assert [(t['prompts'], t['system_prompts'], t['text']) for t in ended] == [
        (['원인 찾아 줘'], [], '찾는 중입니다.'), ([], ['fuzz 결과 확인'], '찾았습니다.')]


def test_turn_prompts_without_turn_end_marker(tmp_path):
    # 턴 끝 표시가 없는 버전: 첫 턴이면 처음부터, 이전 응답이 있으면 경계를 몰라 None
    path = tmp_path / 't.jsonl'
    _write(path, [{'type': 'user', 'message': {'content': '첫 입력'}}])
    assert ClaudeTranscript(path).turn_prompts() == ['첫 입력']
    _write(path, [
        {'type': 'user', 'message': {'content': '첫 입력'}},
        {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '응답'}]}},
        {'type': 'user', 'message': {'content': '둘째 입력'}},
    ])
    assert ClaudeTranscript(path).turn_prompts() is None


def test_turn_usage_counts_each_call_once_after_last_turn_end(tmp_path):
    path = tmp_path / 't.jsonl'
    usage = lambda i, o: {'input_tokens': i, 'cache_read_input_tokens': 100, 'cache_creation_input_tokens': 10, 'output_tokens': o}
    _write(path, [
        {'type': 'user', 'message': {'content': '이전'}},
        {'type': 'assistant', 'message': {'id': 'm0', 'model': 'x', 'usage': usage(9, 9), 'content': [{'type': 'text', 'text': '이전 응답'}]}},
        {'type': 'system', 'subtype': 'turn_duration'},
        {'type': 'user', 'message': {'content': '이번'}},
        # 한 응답이 두 줄로 기록된다. 같은 메시지 ID 는 한 번만
        {'type': 'assistant', 'message': {'id': 'm1', 'model': 'claude-opus', 'usage': usage(1, 5), 'content': [{'type': 'thinking', 'thinking': ''}]}},
        {'type': 'assistant', 'message': {'id': 'm1', 'model': 'claude-opus', 'usage': usage(1, 5), 'content': [{'type': 'tool_use', 'name': 'Bash'}]}},
        {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'content': 'x'}]}},
        {'type': 'assistant', 'isSidechain': True, 'message': {'id': 's1', 'usage': usage(50, 50), 'content': []}},
        {'type': 'assistant', 'message': {'id': 'm2', 'model': 'claude-opus', 'usage': usage(2, 7), 'content': [{'type': 'text', 'text': '끝'}]}},
    ])
    assert ClaudeTranscript(path).turn_usage() == {
        'model': 'claude-opus', 'calls': 2, 'tools': 1,
        'input_tokens': 3, 'cache_creation_input_tokens': 20, 'cache_read_input_tokens': 200, 'output_tokens': 12,
    }


def test_turn_files_lists_edited_paths_once_after_last_turn_end(tmp_path):
    path = tmp_path / 't.jsonl'
    edit = lambda name, **kw: {'type': 'tool_use', 'name': name, 'input': kw}
    _write(path, [
        {'type': 'user', 'message': {'content': '이전'}},
        {'type': 'assistant', 'message': {'content': [edit('Edit', file_path='C:/p/old.py')]}},
        {'type': 'system', 'subtype': 'turn_duration'},
        {'type': 'user', 'message': {'content': '이번'}},
        {'type': 'assistant', 'message': {'content': [edit('Read', file_path='C:/p/read.py'), edit('Edit', file_path='C:/p/a.py')]}},
        {'type': 'assistant', 'message': {'content': [edit('Write', file_path='C:/p/b.py'), edit('MultiEdit', file_path='C:/p/a.py')]}},
        # 서브에이전트가 고친 것도 넣는다
        {'type': 'assistant', 'isSidechain': True, 'message': {'content': [edit('NotebookEdit', notebook_path='C:/p/n.ipynb')]}},
        {'type': 'assistant', 'message': {'content': [edit('Bash', command='echo > C:/p/c.py')]}},
    ])
    assert ClaudeTranscript(path).turn_files() == ['C:/p/a.py', 'C:/p/b.py', 'C:/p/n.ipynb']


def _turn_rows(prompt, text, mid):
    return [
        {'type': 'user', 'message': {'content': prompt}},
        {'type': 'assistant', 'message': {'id': f'{mid}a', 'content': [{'type': 'tool_use', 'name': 'Edit', 'input': {'file_path': f'C:/p/{mid}.py'}}]}},
        {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'content': 'x'}]}},
        {'type': 'assistant', 'message': {'id': f'{mid}b', 'content': [{'type': 'text', 'text': text}]}},
    ]


def test_ended_turns_finds_turns_the_hook_missed(tmp_path):
    # 훅이 A 를 남긴 뒤(since), B 는 Stop 훅이 시간 초과로 빠지고, 지금 C 가 끝나 Stop 훅이 불렸다
    path = tmp_path / 't.jsonl'
    end = {'type': 'system', 'subtype': 'turn_duration'}
    summary = {'type': 'system', 'subtype': 'stop_hook_summary'}
    rows = _turn_rows('A', '### [보고] A', 'a')
    since = len(rows)
    rows += [summary, end]
    rows += _turn_rows('B', '중간 글', 'b') + [{'type': 'assistant', 'message': {'id': 'bc', 'content': [{'type': 'text', 'text': '### [보고] B'}]}},
                                               {'type': 'attachment', 'attachment': {'type': 'hook_cancelled', 'hookEvent': 'Stop'}}, summary, end]
    b_end = len(rows) - 1
    rows += _turn_rows('C', '### [보고] C', 'c')
    _write(path, rows)
    reader = ClaudeTranscript(path)
    ended = reader.ended_turns(since)
    assert [(t['prompts'], t['text'], t['files'], t['transcript_rows']) for t in ended] == [(['B'], '### [보고] B', ['C:/p/b.py'], b_end)]
    assert ended[0]['usage']['tools'] == 1
    # 지금 턴(C)은 끝 표시가 아직 없다
    assert reader.open_turn(since)
    assert reader.turn_prompts(since) == ['C']
    # 되살린 턴의 끝에서 다시 보면 빠진 턴이 없다
    assert reader.ended_turns(b_end) == []


def test_ended_turns_keeps_api_error_turn_but_not_error_tail(tmp_path):
    # API 오류로 끝난 턴은 입력과 오류 문구만 있다. 입력이 없는 오류 문구만의 구간(오류 턴 기록 뒤)은 턴이 아니다
    path = tmp_path / 't.jsonl'
    end = {'type': 'system', 'subtype': 'turn_duration'}
    error = {'type': 'assistant', 'isApiErrorMessage': True, 'message': {'content': [{'type': 'text', 'text': "You've hit your limit"}]}}
    _write(path, [{'type': 'user', 'message': {'content': '해 줘'}}, error, end, error, end])
    reader = ClaudeTranscript(path)
    assert [(t['prompts'], t['text'], t['transcript_rows']) for t in reader.ended_turns(0)] == [(['해 줘'], "You've hit your limit", 2)]
    assert reader.ended_turns(3) == []
    assert not reader.open_turn(0)


def test_open_reads_only_an_existing_file(tmp_path):
    path = tmp_path / 't.jsonl'
    assert ClaudeTranscript().open(path) is None
    path.write_text('{"type": "user"}\n', encoding='utf-8')
    assert ClaudeTranscript().open(str(path)).row_count() == 1
