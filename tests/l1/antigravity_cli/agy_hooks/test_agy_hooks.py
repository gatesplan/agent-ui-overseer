import json

from project_manager.l1.antigravity_cli import AgyHooks

BASE = {'conversationId': 'c1', 'cwd': 'C:/p', 'transcriptPath': 'C:/t/transcript_full.jsonl', 'lastUserInput': '해 줘'}


def test_events_map_to_panel_kinds():
    hooks = AgyHooks()
    start = hooks.read({**BASE, 'hookEventName': 'SessionStart'})
    assert (start.kind, start.session_id, start.transcript, start.source) == ('start', 'c1', 'C:/t/transcript_full.jsonl', None)
    first = hooks.read({**BASE, 'hookEventName': 'PreInvocation', 'invocationNum': 0})
    assert (first.kind, first.prompt) == ('prompt', '해 줘')
    # 0 이 빠진 입력도 턴의 첫 호출이다
    assert hooks.read({**BASE, 'hookEventName': 'PreInvocation'}).kind == 'prompt'
    assert hooks.read({**BASE, 'hookEventName': 'PreInvocation', 'invocationNum': 2}).kind == ''
    stop = hooks.read({**BASE, 'hookEventName': 'Stop', 'error': '', 'terminationReason': 'NO_TOOL_CALL'})
    assert (stop.kind, stop.text) == ('stop', '')
    failed = hooks.read({**BASE, 'hookEventName': 'Stop', 'error': 'quota exceeded', 'terminationReason': 'ERROR'})
    assert (failed.kind, failed.error, failed.error_details) == ('failure', 'ERROR', 'quota exceeded')
    assert hooks.read({**BASE, 'hookEventName': 'PostToolUse'}).kind == ''


def test_reply_injects_system_message_and_otherwise_empty_json():
    hooks = AgyHooks()
    start = hooks.read({**BASE, 'hookEventName': 'SessionStart'})
    assert json.loads(hooks.reply(start, '## 규약')) == {'injectSteps': [{'systemMessage': {'systemMessage': '## 규약'}}]}
    assert hooks.reply(start, '') == '{}'
    assert hooks.reply(hooks.read({**BASE, 'hookEventName': 'Stop'}), '무시') == '{}'
    assert not hooks.starts_on_launch()


def test_typed_keeps_non_empty_inputs():
    hooks = AgyHooks()
    assert hooks.typed(['두 줄\n입력 ', '  ']) == ['두 줄\n입력']
    assert hooks.unwrap('그냥 글 ') == '그냥 글'


# 2026-12-21 agy 1.6.1 이 권한 확인 동안 붙인 창 제목과, 답한 뒤의 창 제목
def test_terminal_wait_reads_needs_you_title():
    hooks = AgyHooks()
    assert hooks.terminal_wait('⚑ 1 needs you · Antigravity CLI · PowerShell Get-Date Command') == 'PowerShell Get-Date Command'
    assert hooks.terminal_wait('⚑ 2 needs you · Antigravity CLI') == '터미널에서 답을 기다린다'
    assert hooks.terminal_wait('Antigravity CLI · PowerShell Get-Date Command') is None
    assert hooks.terminal_wait('') is None
