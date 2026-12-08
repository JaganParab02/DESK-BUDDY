"""Execute a bounded, validated plan sequentially; never retry side effects."""
import asyncio
from collections.abc import Awaitable, Callable
from uuid import uuid4
from schemas import WorkflowPlan

async def execute_workflow(plan: WorkflowPlan, execute_step: Callable[[dict], Awaitable[dict]],
                           continue_on_error: bool = False, *, workflow_id: str | None = None) -> dict:
    results = []
    stopped = False
    for index, step in enumerate(plan.steps, 1):
        command = step.model_dump()
        if stopped:
            results.append({"step": index, "action": command["action"], "status": "skipped"})
            continue
        try:
            result = await execute_step(command)
        except asyncio.CancelledError:
            raise
        except Exception:
            if workflow_id is not None:
                raise
            result = {"status": "unknown", "message": "Step execution failed; outcome may be unknown"}
        status = result.get("status", "error")
        results.append({"step": index, "action": command["action"], "status": status, "result": result})
        # Denial and uncertain outcomes are always terminal, regardless of continue_on_error.
        if status in {"timeout", "denied", "unknown"} or (status != "success" and not continue_on_error):
            stopped = True
    succeeded = sum(step["status"] == "success" for step in results)
    return {"workflow_id": workflow_id or str(uuid4()),
            "status": "success" if succeeded == len(results) else "partial" if succeeded else "error",
            "steps": results}
