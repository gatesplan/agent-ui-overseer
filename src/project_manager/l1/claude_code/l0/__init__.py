import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .claude_account import ClaudeAccount as ClaudeAccount
    from .claude_headless import ClaudeHeadless as ClaudeHeadless
    from .claude_hooks import ClaudeHooks as ClaudeHooks
    from .claude_launch import ClaudeLaunch as ClaudeLaunch
    from .claude_setup import ClaudeSetup as ClaudeSetup
    from .claude_transcript import ClaudeTranscript as ClaudeTranscript

# 층 표면. 이름 -> 모듈 경로. 지연 로드. lnt doc 이 생성한다
_EXPORTS = {
    "ClaudeAccount": "claude_account",
    "ClaudeHeadless": "claude_headless",
    "ClaudeHooks": "claude_hooks",
    "ClaudeLaunch": "claude_launch",
    "ClaudeSetup": "claude_setup",
    "ClaudeTranscript": "claude_transcript",
}
__all__ = list(_EXPORTS)


def __getattr__(name: str):
    if name in _EXPORTS:
        mod = importlib.import_module(f".{_EXPORTS[name]}", __name__)
        return getattr(mod, name)
    raise AttributeError(name)
