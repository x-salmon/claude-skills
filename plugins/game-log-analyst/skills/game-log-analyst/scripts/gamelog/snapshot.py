"""Copy logs safely before anything reads them.

A running game keeps its log open and keeps appending. Reading the live file directly gives a moving target, and
some tools (Explorer, Get-ChildItem) even report it as 0 bytes. So: stat the file, copy exactly the bytes that
existed at that moment (minus a trailing partial line while the file is still being written), and record the
pre-copy mtime. That mtime is the time of the newest copied line, which is what the clock anchor needs. The source
is only ever opened read-only, with a share-delete open on Windows when plain open() is refused.
"""
import hashlib
import json
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import List

from gamelog.model import FoundLog
from gamelog.output import write_atomic

CHUNK = 4 * 1024 * 1024
MAX_PARTIAL = 16 * 1024 * 1024   # a "line" longer than this is flushed as is (keeps a newline-less file linear)
# A copy is logs/<plain file name>: no separators, no ':' (alternate data streams), no trailing dot or space.
COPY_RE = re.compile(r"logs/[A-Za-z0-9][A-Za-z0-9._ -]{0,126}[A-Za-z0-9_-]")
UNSAFE_CHARS_RE = re.compile(r"[^A-Za-z0-9._ -]")
WINDOWS_DEVICES = {"con", "prn", "aux", "nul", *("com%d" % i for i in range(10)), *("lpt%d" % i for i in range(10))}
ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION = 32, 33
MANIFEST = "manifest.json"
LOGS_SUBDIR = "logs"


class LockedLogError(OSError):
    """The log is locked so that no process may read it."""


def open_shared(path: Path):
    """Open read-only while another process has it open for writing (and maybe for delete/rename)."""
    try:
        return open(str(path), "rb")
    except PermissionError as first:
        if os.name != "nt":
            raise LockedLogError("%s: %s" % (path, first.strerror)) from first
        return _open_share_delete(path)


def _open_share_delete(path: Path):
    """Python's open() shares read+write but not delete; a writer holding DELETE access needs all three."""
    import ctypes
    import msvcrt
    from ctypes import wintypes

    generic_read = 0x80000000
    share_all = 0x1 | 0x2 | 0x4  # FILE_SHARE_READ | WRITE | DELETE
    open_existing, attr_normal = 3, 0x80
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create = k32.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL
    handle = create(str(path), generic_read, share_all, None, open_existing, attr_normal, None)
    if handle is None or handle == ctypes.c_void_p(-1).value:
        err = ctypes.get_last_error()
        if err in (ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION):
            raise LockedLogError(
                "%s is locked against reading (Windows error %d). Close the game, or try again once it has "
                "released the file; nothing was copied." % (path, err))
        raise ctypes.WinError(err)
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    except OSError:
        k32.CloseHandle(handle)
        raise
    try:
        return os.fdopen(fd, "rb")
    except OSError:
        os.close(fd)
        raise


def is_link(path: Path) -> bool:
    """A symlink, or on Windows any reparse point (junctions included)."""
    try:
        st = os.lstat(str(path))
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    return bool(getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def _refuse_linked_output(out_dir: Path) -> None:
    for p in (out_dir, out_dir / LOGS_SUBDIR):
        if is_link(p):
            raise ValueError("%s is a link or junction; refusing to write log copies through it. Use a plain "
                             "folder." % p)


def safe_name(name: str) -> str:
    """A source file name made safe to use as the copy's name."""
    cleaned = UNSAFE_CHARS_RE.sub("_", name).strip(" .")
    cleaned = cleaned.lstrip("._-") or "log"
    if len(cleaned) < 2:
        cleaned += "_log"
    if not re.search(r"[A-Za-z0-9_-]$", cleaned):
        cleaned += "_"
    if cleaned.split(".")[0].lower() in WINDOWS_DEVICES:
        cleaned = "_" + cleaned
    return cleaned[:128]


def copy_log(found: FoundLog, dest: Path) -> dict:
    """Copy the bytes that existed when the log was opened. A trailing partial line is dropped only if the file
    was still growing; a finished log (a crash report with no final newline) is kept whole."""
    if os.path.normcase(str(dest.resolve())) == os.path.normcase(str(found.path.resolve())):
        raise ValueError("refusing to copy %s onto itself: choose an --out outside the log folder" % found.path)
    digest = hashlib.sha256()
    tmp = dest.with_name(dest.name + ".part")
    if tmp.exists():
        tmp.unlink()
    try:
        with open_shared(found.path) as src, open(str(tmp), "xb") as out:
            st = os.fstat(src.fileno())
            size, mtime_ns = st.st_size, st.st_mtime_ns
            copied, tail = 0, b""
            while copied < size:
                block = src.read(min(CHUNK, size - copied))
                if not block:
                    break  # the file shrank (rotated) while copying: keep what was read
                copied += len(block)
                data = tail + block
                cut = data.rfind(b"\n") + 1
                if cut == 0 and len(data) > MAX_PARTIAL:
                    cut = len(data)
                out.write(data[:cut])
                digest.update(data[:cut])
                tail = data[cut:]
            after = os.fstat(src.fileno())
            live = after.st_size != size or after.st_mtime_ns != mtime_ns
            dropped = len(tail)
            if tail and not live:
                out.write(tail)
                digest.update(tail)
                dropped = 0
        os.replace(str(tmp), str(dest))
    finally:
        if tmp.exists():
            tmp.unlink()
    return {
        "profile": found.profile,
        "role": found.role,
        "source": str(found.path),
        "copy": "%s/%s" % (LOGS_SUBDIR, dest.name),
        "bytes": copied - dropped,
        "partial_line_bytes_dropped": dropped,
        "source_mtime_ms": mtime_ns // 1_000_000,
        "source_mtime": datetime.fromtimestamp(mtime_ns / 1e9, tz=timezone.utc).astimezone()
        .isoformat(timespec="milliseconds"),
        "live": live,
        "sha256": digest.hexdigest(),
    }


def snapshot(logs: List[FoundLog], out_dir: Path, requested_profile: str) -> dict:
    """Copy every log into out_dir/logs/ and write out_dir/manifest.json."""
    if not logs:
        raise FileNotFoundError("no logs to copy; pass --file or --log-dir, or run `locate` to find them")
    out_dir = Path(out_dir)
    _refuse_linked_output(out_dir)
    (out_dir / LOGS_SUBDIR).mkdir(parents=True, exist_ok=True)
    _refuse_linked_output(out_dir)
    used, entries, errors = set(), [], []
    for i, log in enumerate(logs):
        name = safe_name(log.path.name)
        if name.lower() in used:
            name = "%d-%s" % (i, name)
        used.add(name.lower())
        dest = out_dir / LOGS_SUBDIR / name
        if is_link(dest):
            errors.append({"source": str(log.path), "error": "%s is a link; not overwriting it" % dest})
            continue
        try:
            entries.append(copy_log(log, dest))
        except OSError as e:
            errors.append({"source": str(log.path), "error": str(e)})
    if not entries:
        raise OSError("no log could be copied (%s)" % "; ".join("%s: %s" % (e["source"], e["error"])
                                                                for e in errors))
    manifest = {"requested_profile": requested_profile,
                "created": datetime.now().astimezone().isoformat(timespec="seconds"),
                "logs": entries, "errors": errors}
    write_atomic(out_dir / MANIFEST, json.dumps(manifest, indent=2))
    return manifest


def _valid_copy_name(copy) -> bool:
    if not (isinstance(copy, str) and COPY_RE.fullmatch(copy)):
        return False
    return Path(copy).name.split(".")[0].lower() not in WINDOWS_DEVICES


def load_manifest(snapshot_dir) -> dict:
    """Read and check a snapshot's manifest (it may have been edited, or come from somewhere else)."""
    path = Path(snapshot_dir) / MANIFEST
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise FileNotFoundError("%s not found: run `gla.py snapshot` first" % path) from None
    except (ValueError, UnicodeDecodeError) as e:
        raise ValueError("%s is not valid JSON (%s)" % (path, e)) from None
    if not isinstance(manifest, dict) or not isinstance(manifest.get("logs"), list):
        raise ValueError("%s has no 'logs' list" % path)
    names = set()
    for entry in manifest["logs"]:
        mtime = entry.get("source_mtime_ms") if isinstance(entry, dict) else None
        ok = (isinstance(entry, dict) and isinstance(entry.get("role"), str)
              and isinstance(entry.get("profile"), str) and _valid_copy_name(entry.get("copy"))
              and isinstance(mtime, int) and not isinstance(mtime, bool))
        if not ok:
            raise ValueError("%s: bad log entry %s (copy must be logs/<plain file name>)" % (path, str(entry)[:120]))
        if entry["copy"].lower() in names:
            raise ValueError("%s: %s is listed twice" % (path, entry["copy"]))
        names.add(entry["copy"].lower())
    return manifest
