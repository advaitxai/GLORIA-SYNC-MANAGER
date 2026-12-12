# Gloria Sync (simple, light mode)

Copies files from the folders you choose into the Google Drive folder you choose.
It does not rename, sort or move anything inside Drive. n8n does the sorting.

- Auto sync every 5 minutes, plus a "Sync now" button.
- Unchanged files are skipped (size and modified time are remembered).
- Failed files are retried on the next run.
- Light mode only.

## Run from source
    pip install -r requirements.txt
    python run_gloria_sync.py

## Build an installer
Windows (on Windows): `pyinstaller --noconfirm --windowed --name GloriaSync run_gloria_sync.py`
macOS (on a Mac): `pyinstaller --noconfirm --windowed --name GloriaSync run_gloria_sync.py`
Installers are not built in this folder yet. They will come from GitHub Actions after the code is pushed.
