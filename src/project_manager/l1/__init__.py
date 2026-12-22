import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .antigravity_cli import AgyAccount as AgyAccount, AgyHeadless as AgyHeadless, AgyHooks as AgyHooks, AgyLaunch as AgyLaunch, AgySetup as AgySetup, AgyTranscript as AgyTranscript
    from .archive_query import ArchiveQuery as ArchiveQuery
    from .child_env import ChildEnv as ChildEnv
    from .claude_code import ClaudeAccount as ClaudeAccount, ClaudeHeadless as ClaudeHeadless, ClaudeHooks as ClaudeHooks, ClaudeLaunch as ClaudeLaunch, ClaudeSetup as ClaudeSetup, ClaudeTranscript as ClaudeTranscript
    from .item_decisions import ItemDecisions as ItemDecisions
    from .item_splitter import ItemSplitter as ItemSplitter
    from .map_watcher import MapWatcher as MapWatcher
    from .pty_link import PtyLink as PtyLink, PtyPipe as PtyPipe, PtyTerminal as PtyTerminal
    from .pty_session import PtySession as PtySession
    from .reaction_stats import ReactionStats as ReactionStats
    from .turn_builder import TurnBuilder as TurnBuilder
    from .work_view import WorkView as WorkView

# 층 표면. 이름 -> 모듈 경로. 지연 로드. lnt doc 이 생성한다
_EXPORTS = {
    "AgyAccount": "antigravity_cli",
    "AgyHeadless": "antigravity_cli",
    "AgyHooks": "antigravity_cli",
    "AgyLaunch": "antigravity_cli",
    "AgySetup": "antigravity_cli",
    "AgyTranscript": "antigravity_cli",
    "ArchiveQuery": "archive_query",
    "ChildEnv": "child_env",
    "ClaudeAccount": "claude_code",
    "ClaudeHeadless": "claude_code",
    "ClaudeHooks": "claude_code",
    "ClaudeLaunch": "claude_code",
    "ClaudeSetup": "claude_code",
    "ClaudeTranscript": "claude_code",
    "ItemDecisions": "item_decisions",
    "ItemSplitter": "item_splitter",
    "MapWatcher": "map_watcher",
    "PtyLink": "pty_link",
    "PtyPipe": "pty_link",
    "PtySession": "pty_session",
    "PtyTerminal": "pty_link",
    "ReactionStats": "reaction_stats",
    "TurnBuilder": "turn_builder",
    "WorkView": "work_view",
}
__all__ = list(_EXPORTS)


def __getattr__(name: str):
    if name in _EXPORTS:
        mod = importlib.import_module(f".{_EXPORTS[name]}", __name__)
        return getattr(mod, name)
    raise AttributeError(name)
