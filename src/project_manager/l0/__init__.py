import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .capture_log import CaptureLog as CaptureLog
    from .conda_envs import CondaEnvs as CondaEnvs
    from .director_record import DirectorRecord as DirectorRecord
    from .headless_log import HeadlessLog as HeadlessLog
    from .install_layout import InstallLayout as InstallLayout
    from .item import Item as Item
    from .launch_env import LaunchEnv as LaunchEnv
    from .model_catalog import ModelCatalog as ModelCatalog
    from .module_map import ModuleMap as ModuleMap
    from .nn_diagrams import NnDiagrams as NnDiagrams
    from .panel_store import PanelStore as PanelStore
    from .permission_gate import PermissionGate as PermissionGate
    from .pipe_process import PipeProcess as PipeProcess
    from .plan_usage import PlanUsage as PlanUsage
    from .project_finder import ProjectFinder as ProjectFinder
    from .project_journal import ProjectJournal as ProjectJournal
    from .project_key import ProjectKey as ProjectKey
    from .project_spec import ProjectSpec as ProjectSpec
    from .pty_wire import PtyWire as PtyWire
    from .record_store import RecordStore as RecordStore
    from .tab_activity import TabActivity as TabActivity
    from .transcript_reader import TranscriptReader as TranscriptReader
    from .turn_builder import TurnBuilder as TurnBuilder
    from .work_ledger import WorkLedger as WorkLedger

# 층 표면. 이름 -> 모듈 경로. 지연 로드. lnt doc 이 생성한다
_EXPORTS = {
    "CaptureLog": "capture_log",
    "CondaEnvs": "conda_envs",
    "DirectorRecord": "director_record",
    "HeadlessLog": "headless_log",
    "InstallLayout": "install_layout",
    "Item": "item",
    "LaunchEnv": "launch_env",
    "ModelCatalog": "model_catalog",
    "ModuleMap": "module_map",
    "NnDiagrams": "nn_diagrams",
    "PanelStore": "panel_store",
    "PermissionGate": "permission_gate",
    "PipeProcess": "pipe_process",
    "PlanUsage": "plan_usage",
    "ProjectFinder": "project_finder",
    "ProjectJournal": "project_journal",
    "ProjectKey": "project_key",
    "ProjectSpec": "project_spec",
    "PtyWire": "pty_wire",
    "RecordStore": "record_store",
    "TabActivity": "tab_activity",
    "TranscriptReader": "transcript_reader",
    "TurnBuilder": "turn_builder",
    "WorkLedger": "work_ledger",
}
__all__ = list(_EXPORTS)


def __getattr__(name: str):
    if name in _EXPORTS:
        mod = importlib.import_module(f".{_EXPORTS[name]}", __name__)
        return getattr(mod, name)
    raise AttributeError(name)
