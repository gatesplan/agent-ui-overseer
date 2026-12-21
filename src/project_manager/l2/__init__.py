import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .agent_kinds import AgentKind as AgentKind, AgentKinds as AgentKinds
    from .agent_tab import AgentTab as AgentTab
    from .capture_hook import CaptureHook as CaptureHook
    from .chief_mcp import ChiefMcp as ChiefMcp
    from .director_mcp import DirectorMcp as DirectorMcp
    from .headless_agent import HeadlessAgent as HeadlessAgent
    from .overseer_mcp import OverseerMcp as OverseerMcp
    from .pty_host import PtyHost as PtyHost

# 층 표면. 이름 -> 모듈 경로. 지연 로드. lnt doc 이 생성한다
_EXPORTS = {
    "AgentKind": "agent_kinds",
    "AgentKinds": "agent_kinds",
    "AgentTab": "agent_tab",
    "CaptureHook": "capture_hook",
    "ChiefMcp": "chief_mcp",
    "DirectorMcp": "director_mcp",
    "HeadlessAgent": "headless_agent",
    "OverseerMcp": "overseer_mcp",
    "PtyHost": "pty_host",
}
__all__ = list(_EXPORTS)


def __getattr__(name: str):
    if name in _EXPORTS:
        mod = importlib.import_module(f".{_EXPORTS[name]}", __name__)
        return getattr(mod, name)
    raise AttributeError(name)
