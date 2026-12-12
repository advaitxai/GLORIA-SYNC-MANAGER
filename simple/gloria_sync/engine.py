"""Simple one-way sync: copies files from source folders to a destination (Google Drive folder).

Rules:
- Nothing is renamed, sorted or moved inside the destination by this program.
- A file is copied when it is new or its size or modified time changed.
- Files already copied are remembered in a small state file, so unchanged files are skipped.
- Failed copies are retried on the next run.
"""
import json
import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

STATE_NAME = "sync_state.json"


@dataclass
class Result:
    copied: int = 0
    skipped: int = 0
    failed: list = field(default_factory=list)
    started: float = field(default_factory=time.time)
    finished: float = 0.0


def load_state(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(path: Path, state: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _signature(p: Path) -> str:
    st = p.stat()
    return f"{st.st_size}:{int(st.st_mtime)}"


def iter_files(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        # Skip hidden and system folders.
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            if name.startswith(".") or name == STATE_NAME:
                continue
            yield Path(dirpath) / name


def sync_once(sources, destination: Path, state_path: Path, progress=None) -> Result:
    """Copy changed files from each source folder into destination/<source name>/...

    sources: list of folder paths. progress(done, total, name) is optional.
    """
    result = Result()
    destination.mkdir(parents=True, exist_ok=True)
    state = load_state(state_path)

    jobs = []
    for src in sources:
        src = Path(src)
        if not src.is_dir():
            result.failed.append(f"{src} (folder not found)")
            continue
        for f in iter_files(src):
            jobs.append((src, f))

    total = len(jobs)
    for i, (src, f) in enumerate(jobs, 1):
        rel = f.relative_to(src)
        key = str(src / rel)
        try:
            sig = _signature(f)
        except OSError as e:
            result.failed.append(f"{f} ({e})")
            continue
        if state.get(key) == sig:
            result.skipped += 1
            if progress:
                progress(i, total, f.name)
            continue
        target = destination / src.name / rel
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)
            state[key] = sig
            result.copied += 1
        except OSError as e:
            result.failed.append(f"{f.name} ({e})")
        if progress:
            progress(i, total, f.name)

    save_state(state_path, state)
    result.finished = time.time()
    return result
