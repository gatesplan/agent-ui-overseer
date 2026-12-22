import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .account_probe import AccountProbe as AccountProbe
    from .agent_launch import AgentLaunch as AgentLaunch
    from .agent_setup import AgentSetup as AgentSetup
    from .capture_log import CaptureLog as CaptureLog
    from .card_action import CardAction as CardAction
    from .conda_envs import CondaEnvs as CondaEnvs
    from .director_record import DirectorRecord as DirectorRecord
    from .headless_dialect import HeadlessDialect as HeadlessDialect
    from .headless_log import HeadlessLog as HeadlessLog
    from .hook_dialect import HookDialect as HookDialect, HookEvent as HookEvent
    from .install_layout import InstallLayout as InstallLayout
    from .item import Item as Item
    from .launch_env import LaunchEnv as LaunchEnv
    from .module_map import ModuleMap as ModuleMap
    from .nn_diagrams import NnDiagrams as NnDiagrams
    from .panel_store import PanelStore as PanelStore
    from .pipe_process import PipeProcess as PipeProcess
    from .project_finder import ProjectFinder as ProjectFinder
    from .project_journal import ProjectJournal as ProjectJournal
    from .project_key import ProjectKey as ProjectKey
    from .project_spec import ProjectSpec as ProjectSpec
    from .pty_wire import PtyWire as PtyWire
    from .record_store import RecordStore as RecordStore
    from .tab_activity import TabActivity as TabActivity
    from .transcript import Transcript as Transcript
    from .work_ledger import SessionKey as SessionKey, WorkLedger as WorkLedger

# 층 표면. 이름 -> 모듈 경로. 지연 로드. lnt doc 이 생성한다
_EXPORTS = {
    "AccountProbe": "account_probe",
    "AgentLaunch": "agent_launch",
    "AgentSetup": "agent_setup",
    "CaptureLog": "capture_log",
    "CardAction": "card_action",
    "CondaEnvs": "conda_envs",
    "DirectorRecord": "director_record",
    "HeadlessDialect": "headless_dialect",
    "HeadlessLog": "headless_log",
    "HookDialect": "hook_dialect",
    "HookEvent": "hook_dialect",
    "InstallLayout": "install_layout",
    "Item": "item",
    "LaunchEnv": "launch_env",
    "ModuleMap": "module_map",
    "NnDiagrams": "nn_diagrams",
    "PanelStore": "panel_store",
    "PipeProcess": "pipe_process",
    "ProjectFinder": "project_finder",
    "ProjectJournal": "project_journal",
    "ProjectKey": "project_key",
    "ProjectSpec": "project_spec",
    "PtyWire": "pty_wire",
    "RecordStore": "record_store",
    "SessionKey": "work_ledger",
    "TabActivity": "tab_activity",
    "Transcript": "transcript",
    "WorkLedger": "work_ledger",
}
__all__ = list(_EXPORTS)


def __getattr__(name: str):
    if name in _EXPORTS:
        mod = importlib.import_module(f".{_EXPORTS[name]}", __name__)
        return getattr(mod, name)
    raise AttributeError(name)
