import re
from pathlib import Path

from project_manager.l0.card_action import CardAction


def test_label_of_known_and_unknown_action():
    assert CardAction.label('reject') == '기각'
    assert CardAction.label('새 처리') == '새 처리'


# 화면은 파이썬을 읽지 못해 이름표를 따로 둔다. 둘이 어긋나면 여기서 드러난다
def test_labels_match_the_screen():
    js = (Path(__file__).parents[3] / 'web' / 'app.js').read_text(encoding='utf-8')
    screen = dict(re.findall(r"(\w+): '([^']*)'", re.search(r'^const LABEL = \{(.*)\};', js, re.M).group(1)))
    assert screen and screen == {k: v for k, v in CardAction.LABELS.items() if k in screen}
