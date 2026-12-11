# Gloria Sync Manager administrator guide

## Prepare a pilot

1. Use an x64 Windows PC with Drive for desktop signed into a Gloria Workspace account. Assign the employee the correct existing destination folder: Owner, or one of the five member folders Member1 through Member5.
2. In Workspace, confirm that the pilot user can create folders and can create, rename, and remove a disposable file in their own member folder through File Explorer. Check that they cannot browse or write to the other member folders under the organization's intended policy. Gloria's folder picker follows Workspace authorization. Selecting a member in Gloria does not grant access.
3. Google documents that Drive for desktop generally requires Content manager or Manager to create or edit Shared Drive files. Verify how your Workspace's limited-access and sharing settings interact with the rights needed for each member folder. Keep the member's access as narrow as the Workspace configuration permits.
4. For a pilot, use a separate test source and destination to avoid parallel writes by existing Robocopy jobs. Coordinate with the administrator before moving an existing job's folders to Gloria.
5. Distribute the Setup executable after the pilot tests pass. The installer is per Windows user, with a Start menu shortcut and no Python prerequisite. The portable one-file executable is also available from the Windows build. Keep it at a stable path if using automatic scheduling. This build configuration produces unsigned binaries unless the organization signs them separately.

[Shared Drive access levels](https://support.google.com/a/users/answer/12380484)

## Build and installation verification

Use x64 Windows, Python 3.12, and Inno Setup 6 on a build machine. Run `./build-windows.ps1` in PowerShell. It runs automated tests, bundles Python, PySide6 and Pillow into `dist/GloriaSyncManager.exe`, smoke tests that executable's background entry point, and builds `dist/GloriaSyncManager-Setup.exe`. The included GitHub Actions workflow can run the same build on a Windows runner once placed in a repository. PyInstaller requires a Windows build host for this executable.

[PyInstaller manual](https://pyinstaller.org/en/stable/)

## Windows and Drive acceptance checklist

Use disposable files, an ordinary Windows employee account, and a test member destination.

| Workflow | Acceptance check |
| --- | --- |
| Setup and uninstall | Run Setup, launch from Start, and start a test connection. Uninstall and verify the per-user Gloria task is gone, and the source and copied files remain. |
| Pickers and detection | Browse independently to a local folder and the actual Drive destination. Confirm the shown drive letter. Repeat on a PC where Drive uses a different letter. |
| Standard mode | Copy nested files and confirm relative paths and timestamps. Delete a test source file and verify the destination remains. Recreate it with different bytes and check both versions. |
| Smart mode and preview | Preview multiple sources, test exclusions, sort a PDF and a JPEG, test date settings, duplicate content, and two distinct files with the same name. |
| Background and restart | Set one minute, close Gloria, and add a new test file. Confirm it appears. Restart Windows and log in as the same account. Check that the next new test file copies and history records the result. |
| Drive recovery and offline | Exit Drive for desktop and run Gloria. Confirm it reports an unavailable destination. Reopen Drive and verify the next copy succeeds. Disable internet with Drive mounted to observe how the client handles the write. Independently confirm eventual upload through Drive on the web. |
| Access and file locks | Test a read-only destination and hold a source file open with an exclusive writer. Check errors, release the lock, and confirm the next copy succeeds. |
| Large file and interrupted copy | Copy a representative large file. Disconnect the test drive during the copy, check the original remains intact, reconnect, and compare final SHA-256 before accepting the result. |

## Background and support

Gloria registers one interactive per-user Task Scheduler task with a sign-in trigger and an indefinite interval. The Windows account must be signed in and Drive for desktop must expose the member folder. The dashboard shows an estimated next time based on task registration. Windows power, login and scheduling policy can affect the actual start.

Configuration, the SQLite metadata index, and rotating logs live in `%LOCALAPPDATA%\Gloria Sync Manager`. Uninstall keeps this directory. Logs can include company paths and filenames, so share them only through approved channels. The index records each connection's source, destination, version hash, timestamps, size and available image metadata. A hard stop can leave a folder with a `.gloria-copy-` prefix in the destination. After confirming no copy job is running, an administrator can inspect and remove that staging folder. The next run can retry the source without using the incomplete file.

## Validation status for this delivery

The automated suite passes on Linux with Qt's offscreen mode (29 tests at the current revision). It exercises the desktop browse-to-preview-to-save flow with simulated picker choices, plus Smart mode, dates, duplicates, conflicts, multiple connections, filters, pause, permissions, interrupted copies, destination relocation, run locking, byte-based progress, and a 64 MiB file. The Linux suite substitutes the Robocopy step and tests task XML with a scheduler double. Windows CI has smoke-tested packaging and installation, upgrade with two open instances, and uninstall. This does not validate a real employee PC or live Google Drive upload.

The acceptance checklist still needs to be completed on Gloria's employee PCs: native folder picker behavior, live drive-letter detection, real Task Scheduler registration and restart recovery, Drive offline/reconnect behavior, and actual cloud upload. Apply it before rollout to all five members and the Owner account.
