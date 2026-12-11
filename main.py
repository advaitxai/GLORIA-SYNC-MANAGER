import argparse
import logging
from logging.handlers import RotatingFileHandler

from gloria.engine import run
from gloria.store import Store


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--background", action="store_true")
    mode.add_argument("--remove-schedule", action="store_true")
    args = parser.parse_args()
    store = Store()
    log_name = "background.log" if args.background else "application.log"
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[RotatingFileHandler(store.root / log_name, maxBytes=1_000_000, backupCount=3, encoding="utf-8")],
    )
    if args.remove_schedule:
        from gloria.platform import schedule
        schedule(None, None)
        return 0
    if args.background:
        try:
            run(store)
        except Exception:
            logging.exception("Background run failed.")
            return 1
        return 0
    from PySide6.QtWidgets import QApplication
    from gloria.ui import MainWindow
    app = QApplication([])
    app.setApplicationName("Gloria Sync Manager")
    window = MainWindow(store)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
