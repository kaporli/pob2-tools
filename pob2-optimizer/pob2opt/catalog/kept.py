"""Client captures kept on this machine, so that a scorer with every snapshot does not read the client for minutes each time.

A kept capture is used only when the installed client is the one it was read from (Steam build, size and time of the bundle index) and its
SHA-256 is one the caller pins. Anything else is read from the client again. `fresh=True` reads everything from the client. A folder that cannot be
read or written, or a file another process holds, only means that the capture is not kept (`Reader.unkept`).
The files hold client data: they stay under the user's local application data and never enter the repository.
"""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path

from ..chayula.client import installation
from ..domain.identity import content_hash

INDEX = "Bundles2/_.index.bin"


def folder():
    """Where captures are kept: POB2_SNAPSHOTS, else the local application data (or the cache folder) of the user."""
    if os.environ.get("POB2_SNAPSHOTS"):
        return Path(os.environ["POB2_SNAPSHOTS"])
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / "pob2-snapshots" if base else Path.home() / ".cache" / "pob2-snapshots"


def direct(capture, *args, **kw):
    """Read the client (the reader `from_client` uses by default)."""
    return capture(*args, **kw)


def encode(x):
    """JSON data that `decode` gives back with the tuples and the keys that are no text."""
    if isinstance(x, dict):
        if all(type(k) is str and not k.startswith("__") for k in x):
            return {k: encode(v) for k, v in x.items()}
        return {"__dict": [[encode(k), encode(v)] for k, v in x.items()]}
    if isinstance(x, tuple):
        return {"__tuple": [encode(v) for v in x]}
    return [encode(v) for v in x] if isinstance(x, list) else x


def decode(x):
    if isinstance(x, dict):
        if "__dict" in x:
            return {decode(k): decode(v) for k, v in x["__dict"]}
        return tuple(decode(v) for v in x["__tuple"]) if "__tuple" in x else {k: decode(v) for k, v in x.items()}
    return [decode(v) for v in x] if isinstance(x, list) else x


class Reader:
    """`reader(capture, install, tools, ...)` is `capture(install, tools, ...)`, from the kept copy when that one has a pinned hash."""

    def __init__(self, install, pins, root=None, fresh=False):
        install = Path(install)
        index = (install / INDEX).stat()
        self.pins, self.fresh = frozenset(pins), fresh
        self.root = Path(root or folder()) / f"{installation(install)}-{index.st_size}-{index.st_mtime_ns}"
        self.kept, self.read, self.unkept = [], [], []  # the captures taken from the kept copies, from the client, and those no file could be written for

    def _pinned(self, snap):
        """One snapshot of a pinned hash, or a set of them (`deployables.captures`)."""
        return isinstance(snap, dict) and (content_hash(snap) in self.pins or bool(snap) and all(
            isinstance(v, dict) and content_hash(v) in self.pins for v in snap.values()))

    def __call__(self, capture, install, tools, *args, **kw):
        name = f"{capture.__module__.rsplit('.', 1)[-1]}.{capture.__name__}"
        path = self.root / f"{name}-{content_hash([[str(a) for a in args], {k: str(v) for k, v in kw.items()}])[:16]}.json"
        if not self.fresh:
            try:
                snap = decode(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError, TypeError):
                snap = None
            if self._pinned(snap):
                self.kept.append(name)
                return snap
        snap = capture(install, tools, *args, **kw)
        self.read.append(name)
        if self._pinned(snap):
            try:
                text = json.dumps(encode(snap), ensure_ascii=False)
                same = decode(json.loads(text)) == snap
            except (TypeError, ValueError):
                same = False
            if same:  # a capture the file would change is not kept
                try:
                    keep(path, text)
                except OSError:
                    self.unkept.append(name)
        return snap


def keep(path, text):
    """Write a file whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(f".{os.getpid()}.part")
    try:
        part.write_text(text, encoding="utf-8")
        part.replace(path)
    except OSError:
        with contextlib.suppress(OSError):
            part.unlink(missing_ok=True)
        raise
