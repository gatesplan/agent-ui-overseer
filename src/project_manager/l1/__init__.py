import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .archive_query import ArchiveQuery as ArchiveQuery
    from .hook_installer import HookInstaller as HookInstaller
    from .item_splitter import ItemSplitter as ItemSplitter
    from .map_watcher import MapWatcher as MapWatcher
    from .pty_link import PtyLink as PtyLink, PtyPipe as PtyPipe, PtyTerminal as PtyTerminal
    from .pty_session import PtySession as PtySession
    from .reaction_stats import ReactionStats as ReactionStats
    from .work_view import WorkView as WorkView

# 층 표면. 이름 -> 모듈 경로. 지연 로드. lnt doc 이 생성한다
_EXPORTS = {
    "ArchiveQuery": "archive_query",
    "HookInstaller": "hook_installer",
    "ItemSplitter": "item_splitter",
    "MapWatcher": "map_watcher",
    "PtyLink": "pty_link",
    "PtyPipe": "pty_link",
    "PtySession": "pty_session",
    "PtyTerminal": "pty_link",
    "ReactionStats": "reaction_stats",
    "WorkView": "work_view",
}
__all__ = list(_EXPORTS)


def __getattr__(name: str):
    if name in _EXPORTS:
        mod = importlib.import_module(f".{_EXPORTS[name]}", __name__)
        return getattr(mod, name)
    raise AttributeError(name)
