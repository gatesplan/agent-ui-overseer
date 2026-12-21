import json

from project_manager.l1.claude_code import ClaudeSetup


HOOK = ['C:/py/python.exe', 'C:/x/scripts/capture_hook.py']


def _installer(settings, version):
    installer = ClaudeSetup(settings=settings)
    installer._version = version
    return installer


def test_write_hooks_keeps_others_and_registers_once(tmp_path):
    settings = tmp_path / 'settings.json'
    other = {'hooks': [{'type': 'command', 'command': 'lnt hook session-start'}]}
    settings.write_text(json.dumps({'model': 'x', 'hooks': {'SessionStart': [other]}}), encoding='utf-8')
    installer = _installer(settings, (2, 1, 325))
    installer.write_hooks(HOOK, remove=False)
    installer.write_hooks(HOOK, remove=False)
    data = json.loads(settings.read_text(encoding='utf-8'))
    assert data['model'] == 'x'
    start = data['hooks']['SessionStart']
    assert start[0] == other and len(start) == 2
    assert start[1]['hooks'][0]['command'] == '"C:/py/python.exe" "C:/x/scripts/capture_hook.py"'
    assert 'PermissionRequest' not in data['hooks']
    assert data['hooks']['Stop'][0]['hooks'][0]['timeout'] == 30
    assert 'capture_hook.py' in data['hooks']['StopFailure'][0]['hooks'][0]['command']
    assert (tmp_path / 'settings.json.bak-overseer').exists()

    installer.write_hooks(HOOK, remove=True)
    data = json.loads(settings.read_text(encoding='utf-8'))
    assert data['hooks'] == {'SessionStart': [other]}


def test_stop_failure_only_on_versions_that_know_it(tmp_path):
    # 2.1.78 전 판은 모르는 훅 이름이 있으면 설정 파일 전체를 무시한다. 예전에 건 우리 StopFailure 는 지운다
    settings = tmp_path / 'settings.json'
    _installer(settings, (2, 1, 325)).write_hooks(HOOK, remove=False)
    for version in ((2, 1, 50), ()):
        _installer(settings, version).write_hooks(HOOK, remove=False)
        hooks = json.loads(settings.read_text(encoding='utf-8'))['hooks']
        assert 'StopFailure' not in hooks and 'Stop' in hooks


def test_retired_permission_hook_is_removed_but_others_kept(tmp_path):
    # 예전에 건 권한 요청 훅은 다시 등록할 때 우리 것만 지운다. 권한 확인은 터미널에서 답한다
    settings = tmp_path / 'settings.json'
    other = {'hooks': [{'type': 'command', 'command': 'my-guard'}]}
    ours = {'hooks': [{'type': 'command', 'command': '"py" "C:/x/scripts/capture_hook.py"', 'timeout': 1800}]}
    settings.write_text(json.dumps({'hooks': {'PermissionRequest': [other, ours]}}), encoding='utf-8')
    _installer(settings, (2, 1, 325)).write_hooks(HOOK, remove=False)
    hooks = json.loads(settings.read_text(encoding='utf-8'))['hooks']
    assert hooks['PermissionRequest'] == [other]
