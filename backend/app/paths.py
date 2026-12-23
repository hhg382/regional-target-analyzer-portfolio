from __future__ import annotations

import sys
from pathlib import Path


def get_source_root() -> Path:
    return Path(__file__).resolve().parents[2]


def get_resource_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS).resolve()
    return get_source_root()


def get_executable_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return get_source_root()


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_path(*parts: str) -> Path:
    return get_resource_root().joinpath(*parts)


SOURCE_ROOT = get_source_root()
RESOURCE_ROOT = get_resource_root()
EXECUTABLE_ROOT = get_executable_root()
