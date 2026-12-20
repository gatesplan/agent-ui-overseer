import asyncio
import os
import threading
import time

import pytest

pytest.importorskip('winpty')

from project_manager.l0.pty_wire import PtyWire
from project_manager.l1.pty_link import PtyLink
from project_manager.l2.pty_host import PtyHost


def wait(cond, timeout=15.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def host(tmp_path):
    h = PtyHost(tmp_path)
    loop = asyncio.new_event_loop()
    started = threading.Event()

    def run():
        asyncio.set_event_loop(loop)
        loop.run_until_complete(h.start())
        started.set()
        loop.run_forever()

    threading.Thread(target=run, daemon=True).start()
    assert started.wait(10)
    yield h
    loop.call_soon_threadsafe(h.stop)
    loop.call_soon_threadsafe(loop.stop)


def shell(link, sid='t1'):
    return link.spawn(sid, ['cmd.exe', '/q', '/k'], os.getcwd(), dict(os.environ), 30, 100, meta={'start_seq': 4})


# 서버가 연결을 끊어도 세션은 보관 프로세스에 남고, 다음 연결이 다시 붙으면 최근 출력과 맡긴 상태를 돌려받는다
def test_session_survives_server_disconnect_and_reattaches(host, tmp_path):
    seen = []
    link = PtyLink(tmp_path)
    term = shell(link)
    term.listeners.append(seen.append)
    term.submit('echo first-marker', paste=False)
    assert wait(lambda: 'first-marker' in term.history().split('echo first-marker', 1)[-1])
    term.set_meta(ack_seq=7)
    link.close()
    assert not term.alive

    again = PtyLink(tmp_path)
    back = again.attach('t1')
    assert back is not None and back.alive
    assert 'first-marker' in back.history()
    assert back.meta == {'start_seq': 4, 'ack_seq': 7}
    assert (back.rows, back.cols) == (30, 100)
    # 다시 붙은 뒤의 출력도 흐른다
    back.submit('echo second-marker', paste=False)
    assert wait(lambda: 'second-marker' in back.history().split('echo second-marker', 1)[-1])
    assert seen, '끊기 전 출력은 처음 붙은 쪽이 받았다'

    back.terminate()
    assert wait(lambda: not back.alive)
    assert again.attach('t1') is None
    again.close()


# 떠 있는 세션과 같은 ID 로는 띄우지 않는다. 없는 세션에는 다시 붙지 않는다
def test_spawn_refuses_live_id_and_attach_misses_unknown(host, tmp_path):
    link = PtyLink(tmp_path)
    term = shell(link, 'dup')
    with pytest.raises(RuntimeError, match='이미 떠 있는'):
        shell(link, 'dup')
    assert link.attach('nobody') is None
    term.terminate()
    assert wait(lambda: not term.alive)
    # 끝난 뒤에는 같은 ID 로 다시 띄울 수 있다
    fresh = shell(link, 'dup')
    assert fresh.alive
    fresh.terminate()
    link.close()


# 토큰이 맞지 않으면 받지 않고, 같은 기록 폴더에 보관 프로세스가 떠 있으면 하나 더 띄우지 않는다
def test_wrong_token_is_refused_and_second_host_stands_down(host, tmp_path):
    info = PtyWire.read_info(tmp_path)
    assert info['pid'] == os.getpid() and info['version'] == PtyWire.VERSION
    bad = PtyLink(tmp_path)
    assert bad._open({**info, 'token': 'x'}) is False
    # 같은 프로세스 번호는 자기 자신으로 보므로 다른 프로세스인 척한다
    PtyWire.info_path(tmp_path).write_text(PtyWire.encode({**info, 'pid': -1}).decode(), encoding='utf-8')
    assert PtyHost.running_elsewhere(tmp_path) is True
    assert asyncio.run(PtyHost(tmp_path).start()) is False


# 보관 프로세스가 없고 띄울 명령도 없으면 붙지 못한다고 알린다
def test_link_without_host_or_launch_fails(tmp_path):
    with pytest.raises(RuntimeError, match='보관 프로세스가 없다'):
        PtyLink(tmp_path).connect()
