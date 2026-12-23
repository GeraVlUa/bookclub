"""Optional file logging: mirror requests, warnings and tracebacks into one plain file.

stdout (docker logs) stays the primary output; this is for local debugging where tailing
a file is easier. The file is opened only when LOG_FILE is configured, and a file that
cannot be opened is reported as a warning instead of stopping the server.
"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
MAX_BYTES = 10 * 1024 * 1024
BACKUP_COUNT = 5

_handler: RotatingFileHandler | None = None
_attached: tuple[logging.Logger, ...] = ()


def _target_loggers() -> list[logging.Logger]:
    root = logging.getLogger()
    loggers = [root]
    uvicorn = logging.getLogger("uvicorn")
    # Uvicorn's own logging config sets propagate=False, so its logger needs the handler too.
    # In tests uvicorn was never configured and records still propagate to root; attaching to
    # both there would write every uvicorn line twice.
    if not uvicorn.propagate:
        loggers.append(uvicorn)
    return loggers


def configure_file_logging(path: Path | None) -> Path | None:
    """Attach a rotating file handler for `path`, replacing any previous one.

    Passing None (or an empty path setting) turns file logging off. Returns the opened path,
    or None when file logging is off or the file could not be opened.
    """
    global _handler, _attached
    if _handler is not None:
        for logger in _attached:
            logger.removeHandler(_handler)
        _handler.close()
        _handler = None
        _attached = ()
    if path is None:
        return None
    path = path.expanduser()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
        )
    except OSError as exc:
        logging.getLogger(__name__).warning(
            "Could not open log file %s (%s); logging to stdout only", path, exc
        )
        return None
    handler.setLevel(logging.INFO)
    handler.setFormatter(logging.Formatter(LOG_FORMAT, DATE_FORMAT))
    targets = _target_loggers()
    for logger in targets:
        logger.addHandler(handler)
    _handler = handler
    _attached = tuple(targets)
    return path
