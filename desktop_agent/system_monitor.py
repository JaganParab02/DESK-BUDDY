"""
system_monitor.py — System Monitoring Module

Collects real-time system information using the psutil library:
    • CPU usage percentage
    • RAM usage (total, used, available, percentage)
    • Disk usage (total, used, free, percentage)
    • Battery status (percentage, plugged-in state, time remaining)

Returns all metrics in a single JSON-compatible dictionary.
"""

import psutil
import logging

# Configure module-level logger
logger = logging.getLogger(__name__)


def _get_cpu_info() -> dict:
    """Return CPU usage percentage (sampled over 1 second)."""
    cpu_percent = psutil.cpu_percent(interval=1)
    return {"cpu_usage_percent": cpu_percent}


def _get_ram_info() -> dict:
    """Return RAM usage details in human-readable GB values."""
    memory = psutil.virtual_memory()
    return {
        "total_gb": round(memory.total / (1024 ** 3), 2),
        "used_gb": round(memory.used / (1024 ** 3), 2),
        "available_gb": round(memory.available / (1024 ** 3), 2),
        "usage_percent": memory.percent,
    }


def _get_disk_info() -> dict:
    """Return disk usage details for the root/C: partition."""
    disk = psutil.disk_usage("/")
    return {
        "total_gb": round(disk.total / (1024 ** 3), 2),
        "used_gb": round(disk.used / (1024 ** 3), 2),
        "free_gb": round(disk.free / (1024 ** 3), 2),
        "usage_percent": disk.percent,
    }


def _get_battery_info() -> dict:
    """
    Return battery status.

    On desktops without a battery, psutil.sensors_battery() returns None,
    so we handle that gracefully.
    """
    battery = psutil.sensors_battery()

    if battery is None:
        return {"status": "No battery detected (desktop PC)"}

    # secsleft can be psutil.POWER_TIME_UNLIMITED when plugged in
    if battery.secsleft == psutil.POWER_TIME_UNLIMITED:
        time_remaining = "Charging / Unlimited"
    elif battery.secsleft == psutil.POWER_TIME_UNKNOWN:
        time_remaining = "Unknown"
    else:
        mins, secs = divmod(battery.secsleft, 60)
        hours, mins = divmod(mins, 60)
        time_remaining = f"{int(hours)}h {int(mins)}m {int(secs)}s"

    return {
        "battery_percent": round(battery.percent, 1),
        "plugged_in": battery.power_plugged,
        "time_remaining": time_remaining,
    }


def get_system_status() -> dict:
    """
    Aggregate all system metrics into a single response.

    Returns
    -------
    dict
        {
            "status": "success" | "error",
            "data": {
                "cpu": {...},
                "ram": {...},
                "disk": {...},
                "battery": {...}
            }
        }
    """
    try:
        system_data = {
            "cpu": _get_cpu_info(),
            "ram": _get_ram_info(),
            "disk": _get_disk_info(),
            "battery": _get_battery_info(),
        }
        logger.info("System status retrieved successfully")
        return {"status": "success", "data": system_data}

    except Exception as e:
        error_msg = f"Failed to retrieve system status: {e}"
        logger.error(error_msg, exc_info=True)
        return {"status": "error", "message": error_msg}
