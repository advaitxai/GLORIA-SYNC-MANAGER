# Gloria Sync Manager

A one-way desktop copy application for Gloria Enterprise, for Windows and macOS. It uses the signed-in Google Drive for desktop mount and supports per-user Windows background scheduling.

- [Employee setup and daily use](docs/Employee-Guide.md)
- [Administrator setup, Windows build and acceptance checklist](docs/Administrator-Guide.md)

## Source layout

| Module | Responsibility |
| --- | --- |
| `main.py` | GUI and silent background entry points, rotating logs |
| `gloria/ui.py` | Independent native pickers, preview, settings, dashboard, tray and history |
| `gloria/engine.py` | Filtering, metadata, hashes, classification, staged copy, conflict-safe publication |
| `gloria/platform.py` | Drive discovery, account-bound scheduling and source/job locks |
| `gloria/store.py` | Per-user SQLite configuration, history and metadata index |
| `tests/` | Engine, scheduler configuration and Qt workflow tests |

Run source tests with `python -m pip install -r requirements.txt` and `python -m unittest discover -s tests -v`. Run the desktop source with `python main.py`. When testing from source, use **Sync Now**. Task Scheduler registration is enabled in the packaged Windows executable.

Standard mode checks source content against the file at the corresponding relative destination path and stages changes using Robocopy. Smart mode can also skip identical content elsewhere in the same connection using the metadata index. Both preserve conflicting files and use new names for new content. Hidden and reparse-point items inside sources are skipped. Default exclusions apply even if custom patterns are empty. The app checks eligible source files again on later runs so changes can be detected even if timestamps were reused.

## Future processing

`extract_metadata` and `relative_destination` are replaceable extraction and deterministic classification boundaries. The SQLite `files` table records finalized copies and their SHA-256 values. A future authorized worker can read this index or consume events from `record` after successful local publication. Keep semantic processing asynchronous so failures in OCR, document extraction, image understanding, Gemini or OpenAI do not block copying. Use SHA-256 for idempotent extraction and embeddings; use connection and assigned-member context when enforcing RAG access. Preserve this version's original filenames and use separate metadata for future proposed names, clients and projects. Semantic fields can classify Resources, Projects, Client Details, Marketing, Finance, Operations and Internal Knowledge. This version makes no network API calls.

## Builds

- Windows: `./build-windows.ps1` or the *Build Gloria for Windows* workflow → `GloriaSyncManager-Setup.exe`.
- macOS: `./build-macos.sh` or the *Build Gloria for macOS* workflow → `GloriaSyncManager-macOS-arm64.dmg`.
- What changed in 0.2: see [docs/UPGRADE-SPEC-0.2.md](docs/UPGRADE-SPEC-0.2.md).
