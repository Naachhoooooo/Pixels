#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Persistent scan-result cache for the Pixels metadata engine.

Stores per-file ExifTool results keyed by a content fingerprint
(path + st_size + st_mtime_ns) so that unchanged files are skipped
on re-runs without hitting ExifTool again.

Cache location : pixels/cache/anomaly/scan_manifest.json
Sibling to     : pixels/cache/anomaly/     (Anomaly thumbnail cache)
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

# BLAKE3 is ~3x faster than SHA-256 on large payloads and produces better
# avalanche characteristics. For short metadata strings the speed difference
# is negligible, but it's the right choice if we ever extend fingerprinting
# to cover actual file content. Falls back to SHA-256 if the package is absent.
try:
    import blake3 as _blake3_mod
    def _digest(data: bytes) -> str:
        return _blake3_mod.blake3(data).hexdigest()
    _HASH_ALGO = "blake3"
except ImportError:
    def _digest(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()
    _HASH_ALGO = "sha256"

CACHE_VERSION = 1

_ENGINE_DIR = Path(__file__).parent           # pixels/engine/
ANOMALY_CACHE_DIR = _ENGINE_DIR.parent / "cache" / "anomaly"
MANIFEST_PATH = ANOMALY_CACHE_DIR / "scan_manifest.json"

log = logging.getLogger("scanner")


def file_fingerprint(path: Path) -> str:
    """
    Stable identity for a file based on OS metadata — no content read required.

    Combines st_size + st_mtime_ns with the normalised path.
    Size is included alongside mtime to catch the RClone edge-case where the
    remote source mtime is preserved during download of a new file version.

    Uses BLAKE3 when available (faster, better diffusion), falls back to SHA-256.
    Truncated to 16 hex chars (64-bit) — collision probability is negligible
    for any realistic library size (~1 in 10^19 per pair).
    """
    try:
        st = path.stat()
        raw = "{}|{}|{}".format(str(path).lower(), st.st_size, st.st_mtime_ns)
    except OSError:
        # File disappeared between discovery and fingerprint — treat as uncached
        raw = "{}|missing".format(str(path).lower())
    return _digest(raw.encode("utf-8"))[:16]


class ScanCache:
    """
    In-memory cache backed by a JSON manifest on disk.

    Lifecycle:
        cache = ScanCache()
        cache.load()                   # once at startup
        result = cache.get(path)       # None = miss, needs ExifTool
        cache.put(path, result_dict)   # store after ExifTool run
        cache.save()                   # persist at end of scan
    """

    def __init__(self, manifest_path: Path = MANIFEST_PATH):
        self._path = manifest_path
        # fingerprint -> FileResult dict (same shape as FileResult.to_dict())
        self._entries: dict[str, dict[str, Any]] = {}
        # secondary index for move/rename detection: (st_size, st_mtime_ns) -> list of candidate fps
        self._stat_index: dict[tuple[int, int], list[str]] = {}
        self._dirty = False
        self._hits = 0
        self._moves = 0
        self._misses = 0

    def _index_stat(self, sz: int, mt: int, fp: str) -> None:
        key = (sz, mt)
        bucket = self._stat_index.setdefault(key, [])
        if fp not in bucket:
            bucket.append(fp)

    # ── Persistence ----------------------------------------------

    def load(self) -> None:
        """Load manifest from disk. Silent no-op if missing or corrupted."""
        if not self._path.exists():
            return
        try:
            blob = json.loads(self._path.read_text(encoding="utf-8"))
            if blob.get("version") == CACHE_VERSION:
                self._entries = blob.get("entries", {})
                for fp, entry in self._entries.items():
                    sz = entry.get("_sz")
                    mt = entry.get("_mt")
                    if sz is not None and mt is not None:
                        self._index_stat(sz, mt, fp)
                log.info(
                    "  Scan cache loaded: %s entries from %s",
                    "{:,}".format(len(self._entries)),
                    self._path.name,
                )
                # Fast backfill for entries without _sz and _mt
                if len(self._stat_index) < len(self._entries) // 2:
                    for fp, entry in list(self._entries.items()):
                        if "_sz" in entry and "_mt" in entry:
                            self._index_stat(entry["_sz"], entry["_mt"], fp)
                        else:
                            fpath = entry.get("filepath")
                            if fpath:
                                try:
                                    st = Path(fpath).stat()
                                    entry["_sz"] = st.st_size
                                    entry["_mt"] = st.st_mtime_ns
                                    self._index_stat(st.st_size, st.st_mtime_ns, fp)
                                    self._dirty = True
                                except OSError:
                                    pass
            else:
                log.warning(
                    "  Scan cache version mismatch (got %s, want %s) — discarding",
                    blob.get("version"),
                    CACHE_VERSION,
                )
        except Exception as exc:
            log.warning("  Failed to load scan cache: %s — starting fresh", exc)
            self._entries = {}

    def save(self) -> None:
        """Persist to disk atomically. Only writes if entries were added or updated."""
        if not self._dirty:
            return
        tmp_path: Path | None = None
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(self._path.parent),
                prefix=f".{self._path.stem}_",
                suffix=".tmp",
                delete=False,
            ) as tf:
                tmp_path = Path(tf.name)
                json.dump(
                    {"version": CACHE_VERSION, "entries": self._entries},
                    tf,
                    ensure_ascii=False,
                    indent=2,
                )
                tf.flush()
                os.fsync(tf.fileno())
            os.replace(tmp_path, self._path)
            log.info(
                "  Scan cache saved: %s entries → %s",
                "{:,}".format(len(self._entries)),
                self._path,
            )
        except Exception as exc:
            log.warning("  Failed to save scan cache: %s", exc)
        finally:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except Exception:
                    pass

    # ── Access ------------------------------------------------───

    def get(self, path: Path) -> dict[str, Any] | None:
        """Return cached FileResult dict, or None on a cache miss.

        Tier 1: Direct lookup by path + size + mtime fingerprint.
        Tier 2: Content fallback by (size, mtime_ns) for moved or renamed files.
        """
        try:
            st = path.stat()
            st_size = st.st_size
            st_mtime_ns = st.st_mtime_ns
        except OSError:
            self._misses += 1
            return None

        # Tier 1: Direct path fingerprint
        raw = "{}|{}|{}".format(str(path).lower(), st_size, st_mtime_ns)
        fp = _digest(raw.encode("utf-8"))[:16]
        result = self._entries.get(fp)
        if result is not None:
            self._hits += 1
            if "_sz" not in result:
                result["_sz"] = st_size
                result["_mt"] = st_mtime_ns
                self._stat_index[(st_size, st_mtime_ns)] = fp
                self._dirty = True
            # Return clean dict matching FileResult fields (without internal keys)
            return {k: v for k, v in result.items() if not k.startswith("_")}

        # Tier 2: Moved or Renamed file fallback
        for cached_fp in self._stat_index.get((st_size, st_mtime_ns), []):
            if cached_fp not in self._entries:
                continue
            cached_data = self._entries[cached_fp]
            if cached_data.get("extension", "").lower() == path.suffix.lower():
                # Adapt cached metadata to the new location
                new_entry = dict(cached_data)
                new_entry["filepath"] = str(path)
                new_entry["filename"] = path.name
                new_entry["folder"] = str(path.parent)
                new_entry["extension"] = path.suffix.lower()
                new_entry["_sz"] = st_size
                new_entry["_mt"] = st_mtime_ns

                self._entries[fp] = new_entry
                self._index_stat(st_size, st_mtime_ns, fp)
                self._dirty = True
                self._hits += 1
                self._moves += 1
                return {k: v for k, v in new_entry.items() if not k.startswith("_")}

        self._misses += 1
        return None

    def put(self, path: Path, result_dict: dict[str, Any]) -> None:
        """Store a FileResult dict for the given path."""
        entry = dict(result_dict)
        try:
            st = path.stat()
            entry["_sz"] = st.st_size
            entry["_mt"] = st.st_mtime_ns
            raw = "{}|{}|{}".format(str(path).lower(), st.st_size, st.st_mtime_ns)
            fp = _digest(raw.encode("utf-8"))[:16]
            self._index_stat(st.st_size, st.st_mtime_ns, fp)
        except OSError:
            fp = file_fingerprint(path)

        self._entries[fp] = entry
        self._dirty = True

    # ── Stats ------------------------------------------------────

    @property
    def hit_rate(self) -> float:
        total = self._hits + self._misses
        return self._hits / total if total else 0.0

    def log_stats(self) -> None:
        total = self._hits + self._misses
        moves_info = f", including {self._moves} moved/renamed" if self._moves else ""
        log.info(
            "  Cache stats: %d hits%s / %d misses / %d total  (%.0f%% reuse)",
            self._hits,
            moves_info,
            self._misses,
            total,
            self.hit_rate * 100,
        )

    # ── Maintenance ----------------------------------------------

    def evict_missing(self, known_paths: set[Path]) -> int:
        """
        Remove stale entries whose source files no longer exist in the library.
        Call occasionally (e.g. every N runs) to prevent unbounded manifest growth.
        Returns number of entries evicted.
        """
        known_fps = {file_fingerprint(p) for p in known_paths}
        stale = {k for k in self._entries if k not in known_fps}
        if not stale:
            return 0
        for k in stale:
            del self._entries[k]
        # Prune evicted fingerprints from _stat_index
        for stat_key in list(self._stat_index.keys()):
            kept = [fp for fp in self._stat_index[stat_key] if fp not in stale and fp in self._entries]
            if kept:
                self._stat_index[stat_key] = kept
            else:
                del self._stat_index[stat_key]
        self._dirty = True
        return len(stale)
