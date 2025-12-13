"""
Logging Utilities for NukeComfy

Provides centralized logging with:
- Console output with timestamps
- Optional file logging
- Log level filtering
- Nuke Script Editor integration
"""

import os
import sys
import logging
from datetime import datetime
from typing import Optional
from functools import wraps


class NukeComfyLogger:
    """Centralized logger for NukeComfy plugin"""

    _instance = None
    _initialized = False

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if NukeComfyLogger._initialized:
            return
        NukeComfyLogger._initialized = True

        self._logger = logging.getLogger('NukeComfy')
        self._logger.setLevel(logging.DEBUG)
        self._debug_mode = False
        self._file_handler: Optional[logging.FileHandler] = None

        # Console handler
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_format = logging.Formatter(
            '[ComfyUI] %(levelname)s: %(message)s'
        )
        console_handler.setFormatter(console_format)
        self._logger.addHandler(console_handler)
        self._console_handler = console_handler

    def set_debug_mode(self, enabled: bool):
        """Enable or disable debug mode"""
        self._debug_mode = enabled
        if enabled:
            self._console_handler.setLevel(logging.DEBUG)
        else:
            self._console_handler.setLevel(logging.INFO)

    def set_log_file(self, log_path: str):
        """Set up file logging"""
        if self._file_handler:
            self._logger.removeHandler(self._file_handler)
            self._file_handler.close()

        try:
            os.makedirs(os.path.dirname(log_path), exist_ok=True)
            self._file_handler = logging.FileHandler(log_path, encoding='utf-8')
            self._file_handler.setLevel(logging.DEBUG)
            file_format = logging.Formatter(
                '%(asctime)s [%(levelname)s] %(name)s: %(message)s',
                datefmt='%Y-%m-%d %H:%M:%S'
            )
            self._file_handler.setFormatter(file_format)
            self._logger.addHandler(self._file_handler)
        except Exception as e:
            self._logger.error(f"Failed to set up file logging: {e}")

    def debug(self, message: str):
        """Log debug message"""
        self._logger.debug(message)

    def info(self, message: str):
        """Log info message"""
        self._logger.info(message)

    def warning(self, message: str):
        """Log warning message"""
        self._logger.warning(message)

    def error(self, message: str):
        """Log error message"""
        self._logger.error(message)

    def critical(self, message: str):
        """Log critical message"""
        self._logger.critical(message)

    def exception(self, message: str):
        """Log exception with traceback"""
        self._logger.exception(message)


# Global logger instance
_logger: Optional[NukeComfyLogger] = None


def get_logger() -> NukeComfyLogger:
    """Get the global NukeComfy logger"""
    global _logger
    if _logger is None:
        _logger = NukeComfyLogger()
    return _logger


def log_debug(message: str):
    """Log debug message"""
    get_logger().debug(message)


def log_info(message: str):
    """Log info message"""
    get_logger().info(message)


def log_warning(message: str):
    """Log warning message"""
    get_logger().warning(message)


def log_error(message: str):
    """Log error message"""
    get_logger().error(message)


def log_exception(message: str):
    """Log exception with traceback"""
    get_logger().exception(message)


def log_call(func):
    """Decorator to log function calls (debug mode only)"""
    @wraps(func)
    def wrapper(*args, **kwargs):
        logger = get_logger()
        if logger._debug_mode:
            func_name = f"{func.__module__}.{func.__name__}"
            logger.debug(f"Calling {func_name}")
        try:
            result = func(*args, **kwargs)
            return result
        except Exception as e:
            logger.exception(f"Error in {func.__name__}: {e}")
            raise
    return wrapper


def log_timing(func):
    """Decorator to log function execution time"""
    @wraps(func)
    def wrapper(*args, **kwargs):
        start = datetime.now()
        try:
            result = func(*args, **kwargs)
            return result
        finally:
            elapsed = (datetime.now() - start).total_seconds()
            get_logger().debug(f"{func.__name__} took {elapsed:.3f}s")
    return wrapper


def setup_logging_from_settings():
    """Configure logging based on settings"""
    try:
        from NukeComfy.ui.settings_dialog import SettingsDialog
        settings = SettingsDialog.load_settings()

        logger = get_logger()
        logger.set_debug_mode(settings.get('debug_mode', False))

        # Set up file logging in temp directory if specified
        temp_dir = settings.get('temp_directory', '')
        if temp_dir and os.path.isdir(temp_dir):
            log_file = os.path.join(temp_dir, 'nukecomfy.log')
            logger.set_log_file(log_file)

    except Exception as e:
        print(f"[ComfyUI] Error setting up logging: {e}")
