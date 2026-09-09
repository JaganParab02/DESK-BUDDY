"""
logger.py — API Logging Configuration

Sets up logging for the FastAPI backend.
Creates a 'logs' directory if it doesn't exist.
Logs are written to 'logs/api.log' and the console.
"""

import logging
import os
from logging.handlers import RotatingFileHandler

# Define the logs directory path relative to this file
LOGS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")

# Ensure the logs directory exists
if not os.path.exists(LOGS_DIR):
    os.makedirs(LOGS_DIR)

LOG_FILE = os.path.join(LOGS_DIR, "api.log")

def setup_logger():
    """
    Configures and returns the main application logger.
    """
    logger = logging.getLogger("backend_api")
    logger.setLevel(logging.INFO)

    # Avoid adding handlers multiple times if imported in different modules
    if not logger.handlers:
        # File Handler: 5MB per file, keep 3 backups
        file_handler = RotatingFileHandler(LOG_FILE, maxBytes=5*1024*1024, backupCount=3)
        file_handler.setLevel(logging.INFO)

        # Console Handler
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)

        # Formatter
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S"
        )

        file_handler.setFormatter(formatter)
        console_handler.setFormatter(formatter)

        logger.addHandler(file_handler)
        logger.addHandler(console_handler)

    return logger

# Create a singleton logger instance
api_logger = setup_logger()
