import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .l0.agy_account import AgyAccount as AgyAccount
    from .l0.agy_headless import AgyHeadless as AgyHeadless
    from .l0.agy_hooks import AgyHooks as AgyHooks
    from .l0.agy_launch import AgyLaunch as AgyLaunch
    from .l0.agy_setup import AgySetup as AgySetup
    from .l0.agy_transcript import AgyTranscript as AgyTranscript

# 모듈 표면: 안쪽 맨 위 층. 이름 -> 모듈 경로. 지연 로드. lnt doc 이 생성한다
_EXPORTS = {
    "AgyAccount": "l0.agy_account",
    "AgyHeadless": "l0.agy_headless",
    "AgyHooks": "l0.agy_hooks",
    "AgyLaunch": "l0.agy_launch",
    "AgySetup": "l0.agy_setup",
    "AgyTranscript": "l0.agy_transcript",
}
__all__ = list(_EXPORTS)


def __getattr__(name: str):
    if name in _EXPORTS:
        mod = importlib.import_module(f".{_EXPORTS[name]}", __name__)
        return getattr(mod, name)
    raise AttributeError(name)
