"""Keep blocking provider calls off the ASGI event loop with bounded concurrency."""
import asyncio
from config import settings
from schemas import WorkflowPlan

class InferenceBusy(Exception):
    pass

class InferenceTimeout(Exception):
    pass

class InferenceService:
    def __init__(self, max_concurrency: int = 2):
        self._slots = asyncio.Semaphore(max_concurrency)

    async def plan(self, text: str, timeout: float = settings.inference_timeout) -> WorkflowPlan:
        try:
            await asyncio.wait_for(self._slots.acquire(), timeout=1)
        except asyncio.TimeoutError as exc:
            raise InferenceBusy() from exc
        def parse():
            # Import lazily so unused AI providers cannot break structured commands at startup.
            from ai.command_parser import CommandParser
            return WorkflowPlan.model_validate(CommandParser().parse_command(text))
        task = asyncio.create_task(asyncio.to_thread(parse))
        def done(t):
            self._slots.release()
            if not t.cancelled():
                t.exception()  # consume errors even if the client already timed out
        task.add_done_callback(done)
        try:
            return await asyncio.wait_for(asyncio.shield(task), timeout)
        except asyncio.TimeoutError as exc:
            # A Python thread cannot be forcibly cancelled; retain its slot until it exits.
            raise InferenceTimeout() from exc

inference = InferenceService()
