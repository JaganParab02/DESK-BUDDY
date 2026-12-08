"""Run the single worker with DeskBuddy transport limits and trusted proxies."""
import logging

import uvicorn

from config import settings


def main(app=None):
    # Third-party diagnostics can contain URLs, credentials and exception payloads.
    root = logging.getLogger()
    root.setLevel(logging.CRITICAL + 1)
    root.addHandler(logging.NullHandler())
    for namespace in ("httpx", "httpx2", "httpcore", "websockets", "openai", "groq", "google", "urllib3"):
        upstream = logging.getLogger(namespace)
        upstream.handlers = [logging.NullHandler()]
        upstream.propagate = False
    logging.getLogger("uvicorn").disabled = True
    logging.getLogger("uvicorn.error").disabled = True
    if app is None:
        from main import app

    uvicorn.run(app, host="127.0.0.1", port=8000, workers=1,
                proxy_headers=bool(settings.proxy_ips), forwarded_allow_ips=",".join(settings.proxy_ips),
                ws="websockets-sansio", ws_max_size=settings.socket_bytes, ws_max_queue=8,
                ws_per_message_deflate=False, limit_concurrency=settings.http_concurrency + settings.socket_capacity,
                timeout_keep_alive=5, timeout_graceful_shutdown=35,
                access_log=False, log_config=None)


if __name__ == "__main__":
    main()
