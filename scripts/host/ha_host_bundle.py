# Copyright (C) 2026 alex-mextner
"""Import only adjacent host modules without adding an ambient search path."""

from __future__ import annotations

import importlib
import importlib.abc
import importlib.util
import os
import stat
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from importlib.machinery import ModuleSpec

PREFIXES = ("ha_host_", "ha_kodi_", "ha_youtube_")
WRITABLE_BY_OTHERS = 0o022
# These standalone core modules intentionally load each other by explicit file
# specs. Validate their whole direct closure before the first spec can execute.
FIREPLACE_SPECS = (
    "ha_host_ambient_media",
    "ha_kodi_fireplace",
    "ha_kodi_fireplace_rotation",
    "ha_kodi_fireplace_events",
    "ha_kodi_fireplace_policy",
    "ha_kodi_fireplace_readiness",
    "ha_kodi_youtube_manifest",
)


def _source(root: Path, name: str) -> Path:
    """Reject absent, redirected, or writable sibling code before importing it."""
    if not name.isidentifier() or not name.startswith(PREFIXES):
        message = "untrusted_bundle_name"
        raise ImportError(message)
    source = root / (name + ".py")
    try:
        metadata = source.lstat()
    except OSError as error:
        message = "trusted_bundle_missing"
        raise ModuleNotFoundError(message) from error
    if (
        not stat.S_ISREG(metadata.st_mode)
        or metadata.st_uid not in {0, os.getuid()}
        or metadata.st_mode & WRITABLE_BY_OTHERS
        or source.resolve().parent != root
    ):
        message = "untrusted_bundle_source"
        raise ImportError(message)
    return source


def _validate_cached(root: Path) -> None:
    """Do not reuse a module previously supplied by another directory."""
    for name, module in tuple(sys.modules.items()):
        if not name.startswith(PREFIXES) or "." in name:
            continue
        source = _source(root, name)
        origin = getattr(module, "__file__", None)
        if not origin or Path(origin).resolve() != source:
            message = "untrusted_bundle_cached_module"
            raise ImportError(message)


class _SiblingFinder(importlib.abc.MetaPathFinder):
    """Resolve the bounded host namespace only while a bundle is imported."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def find_spec(
        self, fullname: str, path: Any = None, target: Any = None
    ) -> ModuleSpec | None:
        del path, target
        if "." in fullname or not fullname.startswith(PREFIXES):
            return None
        return importlib.util.spec_from_file_location(
            fullname, _source(self.root, fullname)
        )


def load(entry: str, names: tuple[str, ...]) -> None:
    """Load the explicit eager closure; restore all import search state afterward."""
    root = Path(__file__).resolve().parent
    if Path(entry).resolve().parent != root:
        message = "bundle_entry_mismatch"
        raise ImportError(message)
    _validate_cached(root)
    if "ha_host_fireplace" in names:
        for name in FIREPLACE_SPECS:
            _source(root, name)
    finder = _SiblingFinder(root)
    original = set(sys.modules)
    sys.meta_path.insert(0, finder)
    try:
        for name in names:
            _source(root, name)
            importlib.import_module(name)
        _validate_cached(root)
    except BaseException:
        for name in set(sys.modules) - original:
            if name.startswith(PREFIXES):
                sys.modules.pop(name, None)
        raise
    finally:
        sys.meta_path.remove(finder)
