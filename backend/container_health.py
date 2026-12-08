"""Private loopback readiness probe inside the proxy network namespace."""
import os
from urllib.request import Request, urlopen

request = Request("http://127.0.0.1:8000/health/ready", headers={
    "Host": os.environ["ALLOWED_HOSTS"].split(",")[0],
    "X-Forwarded-Proto": "https",
})
with urlopen(request, timeout=3) as response:
    if response.status != 200:
        raise SystemExit(1)
