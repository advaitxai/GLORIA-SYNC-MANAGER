# Gloria Sync Manager 0.2: upgrade spec

Requested by the owner on 2026-12-11. This version builds on 0.1.1, keeps its architecture and changes only what is listed here.

## Owner requests
1. Every action is a visible button. Nothing is hidden in a "More" menu: Add Folder, Start Sync, Pause, Sync Now, Edit, Remove, Open Source, Open Destination, History, Settings.
2. Sync History has its own screen, not a text popup. It shows:
   - totals: files copied, data copied, errors, and the last successful copy
   - a file-by-file list (time, file, size, destination, status) with search and an All / Copied / Already present / Errors filter
   - a list of runs
3. Sync is visible while it happens: a live feed of files as they are copied, the current file name, and new entries that fade in.
4. The progress bar counts bytes, not files. It shows all three: files (n / N), bytes (MB / MB) and percent, plus speed and time left.
5. Animations: a pulse when a button is clicked, a fade when switching screens, a fade-in for new feed rows, and numbers that count up.
6. The installer: Inno Setup wizards cannot animate, so the animation lives in the app. The installer shows version 0.2.0 and opens the app when it finishes.

## Reliability fixes found in review
7. Fix: every run re-hashed every source file AND read every destination file back through Google Drive for desktop, even when nothing had changed. On a streamed Drive this can download files again every 5 minutes. Now an unchanged file (same index entry, size, mtime and destination size) is skipped without being read. A full SHA-256 re-check runs once every 24 hours per connection.
8. Fix: every run created and deleted a `.gloria-probe-` folder in the Shared Drive, so Drive changed every 5 minutes for each member and the n8n "changes" trigger fired for nothing. The write probe now runs only when a run has files to copy.
9. Progress total = bytes still to copy (files that need work), not the whole source.

## Not changed
- One-way copy, no deletes, version-suffixed conflicts, default exclusions, Task Scheduler model, no network calls.

## Still unverified (needs a Windows pilot)
- Real Drive for desktop behaviour, drive-letter changes, restart, cloud upload.
- Source folders redirected to OneDrive: Files On-Demand items are reparse points and are skipped as unsafe. Check the preview count on a OneDrive-backed Desktop.
- The n8n indexer should ignore `.gloria-copy-*` and `.gloria-probe-*` folders.

## macOS (added 2026-12-11)
10. The same app runs on a Mac. It finds `Gloria_Brain` under `~/Library/CloudStorage/GoogleDrive-*/Shared drives/` (or `/Volumes/GoogleDrive*`), schedules background runs with a per-user LaunchAgent (`com.gloria.syncmanager`) instead of Task Scheduler, keeps settings in `~/Library/Application Support/Gloria Sync Manager`, and copies with the same verified chunked copy (no Robocopy). Publishing uses `renamex_np(RENAME_EXCL)`, so an existing file is never replaced.
11. Build: `./build-macos.sh` on a Mac, or the "Build Gloria for macOS" GitHub workflow, makes `GloriaSyncManager-macOS-arm64.dmg`. It is ad-hoc signed, not notarised (owner's choice: warnings are acceptable). First open: System Settings → Privacy & Security → Open Anyway.
12. Unverified on a real Mac: Google Drive File Provider behaviour with `renamex_np`, the macOS privacy prompt for Desktop/Documents when the background agent runs, and Intel Macs (the workflow builds Apple Silicon only).
13. Mac uninstall: Pause all connections (this removes the LaunchAgent), quit, then drag the app to the Trash.
