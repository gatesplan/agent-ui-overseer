import json
import os

from project_manager.l0.nn_diagrams import NnDiagrams

NET = {'v': 1, 'name': '망', 'root': '', 'groups': {'': {'cls': 'Net'}}, 'nodes': [], 'edges': []}


def write(tmp_path, name, data):
    folder = tmp_path / 'nnview'
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return folder / name


def test_missing_or_empty_folder_is_none(tmp_path):
    assert NnDiagrams(tmp_path).read() == {'status': 'none'}
    assert NnDiagrams(tmp_path).signature() is None
    (tmp_path / 'nnview').mkdir()
    assert NnDiagrams(tmp_path).read() == {'status': 'none'}


def test_reads_every_diagram_in_name_order(tmp_path):
    write(tmp_path, 'b.json', {**NET, 'name': '나'})
    write(tmp_path, 'a.json', NET)
    write(tmp_path, 'memo.txt', '도면이 아니다')
    got = NnDiagrams(tmp_path).read()
    assert got['status'] == 'ok'
    assert [(d['file'], d['diagram']['name']) for d in got['diagrams']] == [('a.json', '망'), ('b.json', '나')]


# 하나가 깨져도 나머지는 보인다. 깨진 것은 까닭을 단다
def test_broken_diagram_carries_reason_and_keeps_others(tmp_path):
    write(tmp_path, 'bad.json', '{"name": ')
    write(tmp_path, 'good.json', NET)
    write(tmp_path, 'old.json', {**NET, 'v': 0})
    write(tmp_path, 'other.json', {'hello': 1})
    by = {d['file']: d for d in NnDiagrams(tmp_path).read()['diagrams']}
    assert 'diagram' in by['good.json']
    assert all(by[f]['error'].startswith(f) for f in ('bad.json', 'old.json', 'other.json'))


def test_signature_changes_when_file_changes_or_goes(tmp_path):
    path = write(tmp_path, 'a.json', NET)
    nn = NnDiagrams(tmp_path)
    first = nn.signature()
    assert nn.signature() == first
    os.utime(path, ns=(1, 1))
    second = nn.signature()
    assert second != first
    path.unlink()
    assert nn.signature() == ()
