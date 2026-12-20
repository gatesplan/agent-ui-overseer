# 신경망 도면 기록기. torch 가 있는 파이썬에서만 돈다(패널 환경에는 torch 가 없어 건너뛴다)
import json
import sys
from pathlib import Path

import pytest

torch = pytest.importorskip('torch')
from torch import nn  # noqa: E402
from torch.nn import functional as F  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from nn_record import record, trace  # noqa: E402


class Causal(nn.Module):
    def __init__(self):
        super().__init__()
        self.conv = nn.Conv1d(4, 8, 3, dilation=2)

    def forward(self, x):
        return self.conv(F.pad(x, (4, 0)))


class Small(nn.Module):
    def __init__(self):
        super().__init__()
        self.a, self.b, self.c = nn.Linear(6, 4), nn.Linear(3, 4), nn.Linear(8, 2)

    def forward(self, x, y):
        return self.c(torch.cat([torch.relu(self.a(x)), self.b(y)], -1))


def types(d):
    return [n['type'] for n in d['nodes']]


def test_layers_dims_and_concat_pieces():
    d = trace(Small(), torch.randn(2, 6), torch.randn(2, 3))
    assert types(d).count('linear') == 3 and 'act' in types(d)
    last = next(n for n in d['nodes'] if n.get('din') == 8)
    # 이어 붙인 자리는 블록이 아니라 유닛 조각 둘로 남는다
    assert sorted((e['d0'], e['d1']) for e in d['edges'] if e['d'] == last['id']) == [(0, 4), (4, 8)]
    assert d['params'] == 6 * 4 + 4 + 3 * 4 + 4 + 8 * 2 + 2


def test_front_padding_becomes_causal_conv():
    d = trace(nn.Sequential(Causal(), nn.ReLU()), torch.randn(2, 4, 20))
    conv = next(n for n in d['nodes'] if n['type'] == 'causal')
    cells = {c[0]: str(c[1]) for c in conv['cells']}
    assert cells['kernel'] == '3' and cells['dilation'] == '2'


def test_single_layer_and_file(tmp_path):
    path = record(nn.Linear(3, 2), torch.randn(5, 3), name='층 하나', root=tmp_path)
    assert path.parent == tmp_path / 'nnview'
    d = json.loads(path.read_text(encoding='utf-8'))
    assert d['name'] == '층 하나' and 'linear' in types(d)
