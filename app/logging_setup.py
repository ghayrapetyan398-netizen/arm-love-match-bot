from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

FMT = "%(asctime)s %(levelname)s [%(name)s] %(message)s"


def setup_logging(log_dir: Path, level: str = "INFO", name: str = "bot") -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())
    for h in list(root.handlers):
        root.removeHandler(h)
    fmt = logging.Formatter(FMT)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    root.addHandler(sh)
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        fh = RotatingFileHandler(log_dir / f"{name}.log", maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8")
        fh.setFormatter(fmt)
        root.addHandler(fh)
        eh = RotatingFileHandler(log_dir / f"{name}_errors.log", maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8")
        eh.setLevel(logging.WARNING)
        eh.setFormatter(fmt)
        root.addHandler(eh)
    except OSError as e:  # pragma: no cover
        root.warning("File logging disabled: %s", e)
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
