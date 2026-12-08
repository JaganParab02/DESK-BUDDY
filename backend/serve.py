"""Run one ASGI process with DeskBuddy transport limits and trusted proxies."""
import logging
import os

import uvicorn

from config import integer, settings
from logger import quiet_third_party


def main(app=None):
    # Third-party diagnostics can contain URLs, credentials and exception payloads.
    quiet_third_party()
    logging.getLogger("uvicorn").disabled = True
    logging.getLogger("uvicorn.error").disabled = True
    if app is None:
        from main import app

    uvicorn.run(app, host=os.getenv("DESKBUDDY_BIND_HOST", "127.0.0.1"),
                port=integer("DESKBUDDY_PORT", 8000, 1, 65535), workers=1,
                proxy_headers=bool(settings.proxy_ips), forwarded_allow_ips=",".join(settings.proxy_ips),
                ws="websockets-sansio", ws_max_size=settings.socket_bytes, ws_max_queue=8,
                ws_per_message_deflate=False, limit_concurrency=settings.http_concurrency + settings.socket_capacity,
                timeout_keep_alive=5, timeout_graceful_shutdown=35,
                access_log=False, log_config=None)


if __name__ == "__main__":
    main()
