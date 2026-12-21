import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .agy_account import AgyAccount as AgyAccount
    from .agy_headless import AgyHeadless as AgyHeadless
    from .agy_hooks import AgyHooks as AgyHooks
    from .agy_launch import AgyLaunch as AgyLaunch
    from .agy_setup import AgySetup as AgySetup
    from .agy_transcript import AgyTranscript as AgyTranscript

# 층 표면. 이름 -> 모듈 경로. 지연 로드. lnt doc 이 생성한다
_EXPORTS = {
    "AgyAccount": "agy_account",
    "AgyHeadless": "agy_headless",
    "AgyHooks": "agy_hooks",
    "AgyLaunch": "agy_launch",
    "AgySetup": "agy_setup",
    "AgyTranscript": "agy_transcript",
}
__all__ = list(_EXPORTS)


def __getattr__(name: str):
    if name in _EXPORTS:
        mod = importlib.import_module(f".{_EXPORTS[name]}", __name__)
        return getattr(mod, name)
    raise AttributeError(name)
