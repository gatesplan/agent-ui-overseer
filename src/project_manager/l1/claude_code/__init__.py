import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .l0.claude_account import ClaudeAccount as ClaudeAccount
    from .l0.claude_headless import ClaudeHeadless as ClaudeHeadless
    from .l0.claude_hooks import ClaudeHooks as ClaudeHooks
    from .l0.claude_launch import ClaudeLaunch as ClaudeLaunch
    from .l0.claude_setup import ClaudeSetup as ClaudeSetup
    from .l0.claude_transcript import ClaudeTranscript as ClaudeTranscript

# 모듈 표면: 안쪽 맨 위 층. 이름 -> 모듈 경로. 지연 로드. lnt doc 이 생성한다
_EXPORTS = {
    "ClaudeAccount": "l0.claude_account",
    "ClaudeHeadless": "l0.claude_headless",
    "ClaudeHooks": "l0.claude_hooks",
    "ClaudeLaunch": "l0.claude_launch",
    "ClaudeSetup": "l0.claude_setup",
    "ClaudeTranscript": "l0.claude_transcript",
}
__all__ = list(_EXPORTS)


def __getattr__(name: str):
    if name in _EXPORTS:
        mod = importlib.import_module(f".{_EXPORTS[name]}", __name__)
        return getattr(mod, name)
    raise AttributeError(name)
