import sys
import threading
import time

from project_manager.l0.pipe_process import PipeProcess

# 받은 줄을 대문자로 되돌려 쓰고, 입력이 닫히면 끝난다
ECHO = "import sys\nfor l in sys.stdin:\n    print(l.strip().upper(), flush=True)\nprint('bye', file=sys.stderr)\n"


def wait(cond, timeout=15.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


# 입력은 통로로, 출력과 오류 출력은 파일로. 입력을 닫으면 스스로 끝나고 끝남을 알린다
def test_writes_lines_and_ends_when_input_closes(tmp_path):
    log, err = tmp_path / 'o.jsonl', tmp_path / 'o.err'
    log.write_text('old\n', encoding='utf-8')
    p = PipeProcess([sys.executable, '-c', ECHO], str(tmp_path), None, log, err)
    ended = threading.Event()
    p.on_exit = ended.set
    p.start()
    assert p.alive and p.pid
    p.write('hello')
    p.write('world\n')
    assert wait(lambda: 'WORLD' in log.read_text(encoding='utf-8'))
    assert log.read_text(encoding='utf-8') == 'old\nHELLO\nWORLD\n'
    p.terminate()
    assert ended.wait(10) and not p.alive
    assert 'bye' in err.read_text(encoding='utf-8')
    try:
        p.write('late')
        raise AssertionError('끝난 프로세스에 넣었다')
    except RuntimeError:
        pass


# 입력을 닫아도 끝나지 않으면 기다린 뒤 트리째 끝낸다
def test_kill_when_it_does_not_end(tmp_path, monkeypatch):
    import project_manager.l0.pipe_process.pipe_process as mod
    monkeypatch.setattr(mod, 'CLOSE_GRACE', 0.5)
    p = PipeProcess([sys.executable, '-c', 'import time\nwhile True: time.sleep(1)'], str(tmp_path), None,
                    tmp_path / 'o', tmp_path / 'e')
    ended = threading.Event()
    p.on_exit = ended.set
    p.start()
    p.terminate()
    assert ended.wait(15) and not p.alive
