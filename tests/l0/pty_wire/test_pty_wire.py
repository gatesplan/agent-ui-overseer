import pytest

from project_manager.l0.pty_wire import PtyWire


def test_message_round_trip_keeps_korean_and_one_line():
    line = PtyWire.encode({'op': 'input', 'id': 't', 'data': '가\n나'})
    assert line.endswith(b'\n') and line.count(b'\n') == 1
    assert PtyWire.decode(line) == {'op': 'input', 'id': 't', 'data': '가\n나'}
    with pytest.raises(ValueError):
        PtyWire.decode(b'[1]\n')


def test_info_file_round_trip_and_broken_file_reads_none(tmp_path):
    assert PtyWire.read_info(tmp_path) is None
    info = PtyWire.write_info(tmp_path, 1234, 'tok')
    assert PtyWire.read_info(tmp_path) == info and info['version'] == PtyWire.VERSION
    PtyWire.info_path(tmp_path).write_text('{"port": "x"}', encoding='utf-8')
    assert PtyWire.read_info(tmp_path) is None
