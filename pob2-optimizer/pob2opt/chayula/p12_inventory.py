from __future__ import annotations

import hashlib
import re
from pathlib import Path

_HEX = re.compile(r"[0-9a-fA-F]{64}")
_CHUNK = 1 << 20
_TRIES = 3
_FIXED = ("PathOfExileSteam.exe", "PathOfExile_x64Steam.exe", "Bundles2/_.index.bin")
_OPTIONAL = {"PathOfExile_x64Steam.exe"}


def _clean_name(name) -> str:
    """Normalize a bundle name relative to Bundles2, rejecting escapes."""
    if not isinstance(name, str) or not name or "\0" in name:
        raise ValueError("invalid bundle name")
    parts = name.replace("\\", "/").split("/")
    if (name.replace("\\", "/").startswith("/") or not parts
            or any(p in ("", ".", "..") or ":" in p for p in parts)):
        raise ValueError(f"bundle name escapes Bundles2: {name!r}")
    return "/".join(parts)


def _hash_stable(path: Path, rel: str) -> tuple[int, str]:
    """Hash once in chunks; retry if the file changes while being read."""
    buf = bytearray(_CHUNK)
    view = memoryview(buf)
    for _ in range(_TRIES):
        before = path.stat()
        h = hashlib.sha256()
        total = 0
        with path.open("rb", buffering=0) as f:
            while True:
                n = f.readinto(buf)
                if not n:
                    break
                h.update(view[:n])
                total += n
        after = path.stat()
        if ((before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns)
                and total == after.st_size):
            return total, h.hexdigest()
    raise RuntimeError(f"file unstable while hashing: {rel}")


def inventory(root, bundle_hashes) -> list[dict]:
    root_real = Path(root).resolve(strict=True)
    if not root_real.is_dir():
        raise NotADirectoryError("root is not a directory")

    wanted: dict[str, str | None] = {}  # rel path -> expected digest or None
    for rel in _FIXED:
        wanted[rel] = None
    for name, digest in dict(bundle_hashes).items():
        rel = "Bundles2/" + _clean_name(name)
        if not isinstance(digest, str) or not _HEX.fullmatch(digest):
            raise ValueError(f"invalid digest for {rel}")
        digest = digest.lower()
        if wanted.get(rel) not in (None, digest):
            raise ValueError(f"conflicting digests for {rel}")
        wanted[rel] = digest

    out = []
    for rel in sorted(wanted):
        candidate = root_real / rel
        if not candidate.exists() and rel in _OPTIONAL:
            continue
        try:
            real = candidate.resolve(strict=True)
        except FileNotFoundError:
            raise FileNotFoundError(f"missing: {rel}") from None
        if not real.is_relative_to(root_real):
            raise ValueError(f"path escapes root: {rel}")
        if not real.is_file():
            raise ValueError(f"not a regular file: {rel}")
        size, digest = _hash_stable(real, rel)
        expected = wanted[rel]
        if expected is not None and expected != digest:
            raise RuntimeError(f"stale digest for {rel}")
        out.append({"path": rel, "size": size, "sha256": digest})
    return out
