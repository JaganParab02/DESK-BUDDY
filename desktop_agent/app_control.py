"""
app_control.py — Application Control Module

Opens desktop applications using the subprocess module.
Each supported application is mapped to its Windows executable path or command.
Returns a JSON-style dictionary with the operation result.
"""

import subprocess
import logging

# Configure module-level logger
logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────
# Application registry: maps friendly names to
# their Windows executable paths / commands.
# ──────────────────────────────────────────────
APP_REGISTRY = {
    "chrome": {
        "path": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "display_name": "Google Chrome",
    },
    "vscode": {
        "path": "code",  # VS Code adds itself to PATH during installation
        "display_name": "Visual Studio Code",
    },
    "notepad": {
        "path": "notepad.exe",  # Available system-wide on Windows
        "display_name": "Notepad",
    },
    "explorer": {
        "path": "explorer.exe",  # Windows File Explorer
        "display_name": "File Explorer",
    },
}


def open_application(app_name: str) -> dict:
    """
    Open a desktop application by its friendly name.

    Parameters
    ----------
    app_name : str
        A key from APP_REGISTRY (e.g. "chrome", "vscode", "notepad", "explorer").

    Returns
    -------
    dict
        {
            "status": "success" | "error",
            "message": "<human-readable description>"
        }
    """
    # Normalize the input to lowercase for case-insensitive matching
    app_key = app_name.strip().lower()

    if app_key not in APP_REGISTRY:
        supported = ", ".join(APP_REGISTRY.keys())
        error_msg = (
            f"Unknown application: '{app_name}'. "
            f"Supported applications: {supported}"
        )
        logger.warning("Unknown application")
        return {"status": "error", "message": error_msg}

    app_info = APP_REGISTRY[app_key]
    display_name = app_info["display_name"]
    executable = app_info["path"]

    try:
        # Popen launches the process without blocking the agent
        subprocess.Popen(
            [executable],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        success_msg = f"{display_name} opened successfully"
        logger.info("Application opened")
        return {"status": "success", "message": success_msg}

    except FileNotFoundError:
        error_msg = (
            f"Could not find executable for {display_name} at '{executable}'. "
            f"Please verify the application is installed."
        )
        logger.error("Application executable not installed")
        return {"status": "error", "message": error_msg}

    except PermissionError:
        error_msg = f"Permission denied when trying to open {display_name}."
        logger.error("Application launch permission denied")
        return {"status": "error", "message": error_msg}

    except Exception:
        error_msg = "Failed to open application"
        logger.error(error_msg)
        return {"status": "error", "message": error_msg}
