"""Start a loopback-only DeskBuddy API for browser tests and local review."""
import os
import json
import secrets
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
    with TemporaryDirectory(prefix="deskbuddy-web-") as directory:
        os.environ.update(
            PYTHON_DOTENV_DISABLED="1",
            DATABASE_URL=f"sqlite:///{Path(directory).as_posix()}/test.db",
            JWT_SECRET_KEY=secrets.token_urlsafe(48),
            REGISTRATION_OPEN="true",
            DESKBUDDY_MODE="development",
            DESKBUDDY_ROLE="all",
        )
        if "--mock-provider" in sys.argv:
            from inference_service import inference

            async def simulated_conversation(instruction, packet):
                return json.dumps({"intent": "informational", "answer": "Synthetic provider reply."})

            inference.conversation = simulated_conversation
        uvicorn.run("main:app", host="127.0.0.1", port=18741, access_log=False)
