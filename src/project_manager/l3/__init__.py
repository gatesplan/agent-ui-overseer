import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .account_watcher import AccountWatcher as AccountWatcher
    from .director_tab import DirectorTab as DirectorTab
    from .hook_installer import HookInstaller as HookInstaller
    from .tab_manager import TabManager as TabManager
    from .work_dispatcher import WorkDispatcher as WorkDispatcher

# 층 표면. 이름 -> 모듈 경로. 지연 로드. lnt doc 이 생성한다
_EXPORTS = {
    "AccountWatcher": "account_watcher",
    "DirectorTab": "director_tab",
    "HookInstaller": "hook_installer",
    "TabManager": "tab_manager",
    "WorkDispatcher": "work_dispatcher",
}
__all__ = list(_EXPORTS)


def __getattr__(name: str):
    if name in _EXPORTS:
        mod = importlib.import_module(f".{_EXPORTS[name]}", __name__)
        return getattr(mod, name)
    raise AttributeError(name)
