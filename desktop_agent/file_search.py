"""
file_search.py — File Search Module

Searches for files matching a query string within common user directories:
    • Desktop
    • Documents
    • Downloads

Uses os.walk() for recursive directory traversal and performs
case-insensitive substring matching on filenames.
"""

import os
import logging

# Configure module-level logger
logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────
# Default search directories (Windows user profile)
# ──────────────────────────────────────────────
USER_HOME = os.path.expanduser("~")

SEARCH_DIRECTORIES = [
    os.path.join(USER_HOME, "Desktop"),
    os.path.join(USER_HOME, "Documents"),
    os.path.join(USER_HOME, "Downloads"),
]


def search_files(query: str) -> dict:
    """
    Search for files whose names contain the query string.

    The search is:
        • Case-insensitive
        • Recursive (walks subdirectories)
        • Limited to Desktop, Documents, and Downloads

    Parameters
    ----------
    query : str
        The search term to match against file names.

    Returns
    -------
    dict
        {
            "status": "success" | "error",
            "query": "<original query>",
            "results_count": <int>,
            "results": [
                {"file_name": "...", "full_path": "..."},
                ...
            ]
        }
    """
    if not query or not query.strip():
        error_msg = "Search query cannot be empty."
        logger.warning(error_msg)
        return {"status": "error", "message": error_msg}

    query_lower = query.strip().lower()
    matched_files = []

    logger.info(f"Searching for '{query}' in: {', '.join(SEARCH_DIRECTORIES)}")

    for directory in SEARCH_DIRECTORIES:
        # Skip directories that don't exist on this system
        if not os.path.exists(directory):
            logger.warning(f"Directory not found, skipping: {directory}")
            continue

        try:
            for root, _dirs, files in os.walk(directory):
                for file_name in files:
                    if query_lower in file_name.lower():
                        full_path = os.path.join(root, file_name)
                        matched_files.append({
                            "file_name": file_name,
                            "full_path": full_path,
                        })
        except PermissionError:
            logger.warning(f"Permission denied for directory: {directory}")
            continue
        except Exception as e:
            logger.error(f"Error searching in {directory}: {e}", exc_info=True)
            continue

    results_count = len(matched_files)

    if results_count > 0:
        logger.info(f"Found {results_count} file(s) matching '{query}'")
    else:
        logger.info(f"No files found matching '{query}'")

    return {
        "status": "success",
        "query": query,
        "results_count": results_count,
        "results": matched_files,
    }
