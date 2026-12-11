import hashlib
import os
import subprocess
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

import sys

WINDOWS = os.name == "nt"
MAC = sys.platform == "darwin"
LAUNCH_AGENT = "com.gloria.syncmanager"
INTERVALS = (1, 5, 15, 30, 60)
MEMBERS = ("Owner",) + tuple(f"Member{i}" for i in range(1, 6))


def command(args):
    try:
        return subprocess.run(
            [str(arg) for arg in args], capture_output=True, text=True,
            errors="replace", timeout=1800, check=False,
            creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0,
        )
    except subprocess.TimeoutExpired as error:
        raise OSError(f"{args[0]} timed out.") from error


def system_program(name):
    return Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / name


def mac_drive_roots():
    """Google Drive for desktop on macOS mounts under ~/Library/CloudStorage (current) or /Volumes (older)."""
    roots = []
    for base, pattern in ((Path.home() / "Library" / "CloudStorage", "GoogleDrive*"), (Path("/Volumes"), "GoogleDrive*")):
        try:
            roots.extend(sorted(base.glob(pattern)))
        except OSError:
            continue
    found = []
    for mount in roots:
        candidates = [mount / "Shared drives" / "Gloria_Brain", mount / "Gloria_Brain"]
        try:
            candidates += [child / "Gloria_Brain" for child in mount.iterdir()]
        except OSError:
            pass
        for path in candidates:
            try:
                if path.is_dir() and path not in found:
                    found.append(path)
            except OSError:
                continue
    return found


def open_path(path):
    """Open a folder in Explorer or Finder."""
    if WINDOWS:
        os.startfile(path)
    elif MAC:
        subprocess.run(["open", str(path)], check=False)
    else:
        subprocess.run(["xdg-open", str(path)], check=False)


def shared_drives():
    if MAC:
        return mac_drive_roots()
    if not WINDOWS:
        return []
    import ctypes
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    drives = []
    for index in range(26):
        if not mask & (1 << index):
            continue
        mount = Path(f"{chr(65 + index)}:\\")
        # DRIVE_REMOTE=4, DRIVE_FIXED=3; Drive for desktop mounts as a fixed or network-style volume.
        if ctypes.windll.kernel32.GetDriveTypeW(str(mount)) not in (3, 4):
            continue
        found = [mount / "Shared drives" / "Gloria_Brain", mount / "Gloria_Brain"]
        try:
            # Localised or renamed "Shared drives" folders: look one level down.
            for child in mount.iterdir():
                found.append(child / "Gloria_Brain")
        except OSError:
            pass
        for path in found:
            try:
                if path.is_dir() and path not in drives:
                    drives.append(path)
            except OSError:
                continue
    return drives


def detect_member_folder(member):
    """The single Gloria_Brain/<member> folder that Drive for desktop exposes, or None."""
    matches = [root / member for root in shared_drives() if (root / member).is_dir()]
    return matches[0] if len(matches) == 1 else None


def member_suffix(path, member):
    parts = path.parts[1:]
    for index, part in enumerate(parts[:-1]):
        if part.casefold() == "gloria_brain" and parts[index + 1].casefold() == member.casefold():
            return parts[index + 2:]
    raise ValueError(f"Select Gloria_Brain → {member} or a folder inside it.")


def target_for_member(path, old_member, new_member):
    """Retarget a saved member folder while preserving any subfolder suffix."""
    parts = list(Path(path).parts)
    for index, part in enumerate(parts[:-1]):
        if (part.casefold() == "gloria_brain" and
                parts[index + 1].casefold() == old_member.casefold()):
            parts[index + 1] = new_member
            return str(Path(*parts))
    raise ValueError(f"Destination must be inside Gloria_Brain → {old_member}.")


def destination_for(saved, member):
    path = Path(saved)
    suffix = member_suffix(path, member)
    if path.is_dir():
        return path
    matches = [root / member / Path(*suffix) for root in shared_drives()]
    matches = [candidate for candidate in matches if candidate.is_dir()]
    if len(matches) == 1:
        return matches[0]
    raise OSError("Destination unavailable or ambiguous. Check Drive for desktop or edit the connection.")


@contextmanager
def job_lock(directory):
    with (directory / "run.lock").open("a+b") as handle:
        handle.seek(0)
        try:
            if WINDOWS:
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True


@contextmanager
def source_read_lock(path):
    if not WINDOWS:
        yield
        return
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT
    handle = create(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield
    finally:
        close(handle)


def launch_agent_plist(executable, interval):
    from xml.sax.saxutils import escape as xml
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>{LAUNCH_AGENT}</string>
  <key>ProgramArguments</key><array><string>{xml(str(executable))}</string><string>--background</string></array>
  <key>StartInterval</key><integer>{interval * 60}</integer>
  <key>RunAtLoad</key><true/>
  <key>ProcessType</key><string>Background</string>
  <key>LowPriorityIO</key><true/>
</dict></plist>
"""


def schedule_mac(executable, interval):
    agents = Path.home() / "Library" / "LaunchAgents"
    plist = agents / f"{LAUNCH_AGENT}.plist"
    domain = f"gui/{os.getuid()}"
    command(["/bin/launchctl", "bootout", f"{domain}/{LAUNCH_AGENT}"])
    if interval is None:
        if plist.exists():
            plist.unlink()
        return None
    agents.mkdir(parents=True, exist_ok=True)
    plist.write_text(launch_agent_plist(executable, interval), encoding="utf-8")
    result = command(["/bin/launchctl", "bootstrap", domain, plist])
    if result.returncode:
        raise OSError(result.stderr or result.stdout or "launchctl bootstrap failed")
    return (datetime.now().astimezone() + timedelta(minutes=interval)).replace(microsecond=0).isoformat()


def schedule(executable, interval):
    if interval is not None and interval not in INTERVALS:
        raise ValueError("Unsupported scheduling interval.")
    if MAC:
        return schedule_mac(executable, interval)
    if not WINDOWS:
        raise OSError("Background scheduling is available on Windows and macOS.")
    if interval is not None and interval not in INTERVALS:
        raise ValueError("Unsupported scheduling interval.")
    result = command([system_program("whoami.exe"), "/user", "/fo", "csv", "/nh"])
    import csv
    if result.returncode:
        raise OSError(result.stderr or result.stdout)
    _, sid = next(csv.reader(result.stdout.strip().splitlines()))
    task = "Gloria Sync Manager " + hashlib.sha256(sid.encode()).hexdigest()[:12]
    scheduler = system_program("schtasks.exe")
    if interval is None:
        if command([scheduler, "/Query", "/TN", task]).returncode == 0:
            result = command([scheduler, "/Delete", "/TN", task, "/F"])
            if result.returncode:
                raise OSError(result.stderr or result.stdout)
        return

    boundary = (datetime.now().astimezone() + timedelta(minutes=interval)).replace(microsecond=0).isoformat()
    xml = f'''<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
<Triggers>
  <LogonTrigger><UserId>{escape(sid)}</UserId></LogonTrigger>
  <TimeTrigger><Repetition><Interval>PT{interval}M</Interval></Repetition>
  <StartBoundary>{boundary}</StartBoundary></TimeTrigger>
</Triggers>
<Principals><Principal id="Gloria"><UserId>{escape(sid)}</UserId>
<LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
<Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
<StartWhenAvailable>true</StartWhenAvailable><ExecutionTimeLimit>PT0S</ExecutionTimeLimit></Settings>
<Actions Context="Gloria"><Exec><Command>{escape(str(executable))}</Command>
<Arguments>--background</Arguments></Exec></Actions>
</Task>'''
    with tempfile.TemporaryDirectory() as directory:
        task_file = Path(directory) / "task.xml"
        task_file.write_text(xml, encoding="utf-16")
        result = command([scheduler, "/Create", "/TN", task, "/XML", task_file, "/F"])
    if result.returncode:
        raise OSError(result.stderr or result.stdout)
    return boundary
