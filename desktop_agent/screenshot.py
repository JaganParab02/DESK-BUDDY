"""
screenshot.py — Screenshot Capture Module

Captures the primary monitor using MSS and saves a PNG
into a 'screenshots/' folder with a timestamp-based filename.

Filename format: screenshot_YYYY_MM_DD_HH_MM_SS.png
"""

import os
import logging
from datetime import datetime

from mss import MSS
from mss.tools import to_png

# Configure module-level logger
logger = logging.getLogger(__name__)

# Directory where screenshots will be stored (relative to project root)
SCREENSHOT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots")


def _ensure_screenshot_dir() -> None:
    """Create the screenshots directory if it does not already exist."""
    if not os.path.exists(SCREENSHOT_DIR):
        os.makedirs(SCREENSHOT_DIR)
        logger.info("Created screenshots directory")


def _generate_filename() -> str:
    """
    Generate a timestamped filename for the screenshot.

    Returns
    -------
    str
        Filename like 'screenshot_2025_01_01_12_30_45.png'
    """
    timestamp = datetime.now().strftime("%Y_%m_%d_%H_%M_%S")
    return f"screenshot_{timestamp}.png"


def take_screenshot() -> dict:
    """
    Capture a full-screen screenshot and save it to disk.

    Returns
    -------
    dict
        {
            "status": "success" | "error",
            "message": "<description>",
            "file_path": "<absolute path to saved screenshot>"  # on success
        }
    """
    try:
        _ensure_screenshot_dir()

        filename = _generate_filename()
        file_path = os.path.join(SCREENSHOT_DIR, filename)

        with MSS() as capture:
            screenshot = capture.grab(capture.primary_monitor)
            to_png(screenshot.rgb, screenshot.size, output=file_path)

        success_msg = f"Screenshot saved as {filename}"
        logger.info("Screenshot saved")

        return {
            "status": "success",
            "message": success_msg,
            "file_path": file_path,
        }

    except Exception:
        error_msg = "Failed to take screenshot"
        logger.error(error_msg)
        return {"status": "error", "message": error_msg}
