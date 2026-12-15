# Logging utility: daily rotation, records API access and exceptions
import logging
import os
from logging.handlers import TimedRotatingFileHandler

import config


_logger_initialized = False


def setup_logger() -> logging.Logger:
    """Initialize the global logger with daily log file rotation

    Returns:
        logging.Logger global logger instance
    """
    global _logger_initialized
    logger = logging.getLogger("emview")
    if _logger_initialized:
        return logger

    os.makedirs(config.LOG_DIR, exist_ok=True)
    log_file = os.path.join(config.LOG_DIR, "emview.log")

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = TimedRotatingFileHandler(
        log_file, when="midnight", backupCount=30, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    file_handler.setLevel(logging.INFO)

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    console.setLevel(logging.INFO)

    logger.handlers = [file_handler, console]
    logger.setLevel(logging.INFO)
    logger.propagate = False

    _logger_initialized = True
    return logger


def get_logger(name: str = "emview") -> logging.Logger:
    """Get a named child logger

    Args:
        name: child logger name; the module name is recommended

    Returns:
        logging.Logger child logger instance
    """
    setup_logger()
    return logging.getLogger(name if name.startswith("emview") else f"emview.{name}")
