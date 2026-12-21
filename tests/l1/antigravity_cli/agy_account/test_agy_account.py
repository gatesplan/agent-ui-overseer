from project_manager.l1.antigravity_cli import AgyAccount

# 2026-12-21 `agy usage --json` 의 command.data.groups
GROUPS = [
    {'name': 'Gemini Models', 'buckets': [
        {'id': 'gemini-weekly', 'window': 'weekly', 'remaining_fraction': 0.8, 'reset_time': '2026-12-28T03:12:09Z'},
        {'id': 'gemini-5h', 'window': '5h', 'remaining_fraction': 0.05, 'reset_time': '2026-12-21T08:12:09Z'}]},
    {'name': 'Claude and GPT models', 'buckets': [
        {'id': '3p-weekly', 'window': 'weekly', 'remaining_fraction': 1},
        {'id': '3p-5h', 'window': '5h'}]},
]


def test_limits_turn_remaining_into_used_rows():
    rows = AgyAccount.limits(GROUPS)
    assert [(r['kind'], r['label'], round(r['percent']), r['severity']) for r in rows] == [
        ('weekly_all', '주간 Gemini', 20, 'normal'), ('session', '5시간 Gemini', 95, 'critical'),
        ('weekly_scoped', '주간 Claude·GPT', 0, 'normal')]
    assert rows[0]['resets_at'] == '2026-12-28T03:12:09Z' and rows[2]['resets_at'] is None
    assert AgyAccount.limits(None) == []


def test_model_rows_read_value_tab_name_lines():
    out = 'Fetching available models...\ngemini-4-neon-high\tGemini Neon (High)\nclaude-opus-5-5-low\tClaude Opus 5.5 (Low)\n\n'
    rows = AgyAccount.model_rows(out)
    assert [r['value'] for r in rows] == ['gemini-4-neon-high', 'claude-opus-5-5-low']
    assert rows[0] == {'value': 'gemini-4-neon-high', 'resolvedModel': 'gemini-4-neon-high', 'displayName': 'Gemini Neon (High)',
                       'description': '', 'efforts': []}


def test_missing_command_is_reported():
    account = AgyAccount(['no-such-agy-command'])
    assert account.usage()['status'] == 'missing'
    assert account.models()['status'] == 'missing'
