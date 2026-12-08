"""Owner-scoped views of durable history."""
from datetime import timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from database import SessionLocal, distributed
from dependencies import get_current_user
from models import Device, User, Workflow
from workflow_store import WorkflowStatus, steps

router = APIRouter(prefix="/workflows", tags=["Workflows"])


def view(row, fields):
    data = {}
    for field in fields.split():
        value = getattr(row, field)
        if value is not None and field.endswith("_at"):
            value = value.replace(tzinfo=timezone.utc).isoformat()
        data[field] = value
    return data


def summary(flow):
    return view(flow, "id device_id status continue_on_error created_at updated_at started_at finished_at error_code")


@router.get("")
def history(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=100000),
            status: WorkflowStatus | None = None, device_id: str | None = Query(None, max_length=64),
            user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        query = select(Workflow).filter_by(user_id=user.id)
        if device_id is not None:
            if db.scalar(select(Device.id).filter_by(user_id=user.id, device_id=device_id)) is None:
                raise HTTPException(404, "Device not found")
            query = query.filter_by(device_id=device_id)
        if status is not None:
            query = query.filter_by(status=status)
        query = query.order_by(Workflow.created_at.desc(), Workflow.id.desc()).offset(offset).limit(limit)
        return [summary(flow) for flow in db.scalars(query)]


@router.get("/{workflow_id}")
def detail(workflow_id: str, user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        flow = db.scalar(select(Workflow).filter_by(id=workflow_id, user_id=user.id))
        if flow is None:
            raise HTTPException(404, "Workflow not found")
        return {**summary(flow), "steps": [
            view(step, "id sequence action status started_at finished_at error_code")
            for step in steps(db, workflow_id)
        ]}


@router.delete("/{workflow_id}", status_code=204)
def cancel_queued(workflow_id: str, user: User = Depends(get_current_user)):
    if not distributed():
        raise HTTPException(409, "Queue cancellation requires PostgreSQL")
    from pg_queue import cancel
    try:
        result = cancel(workflow_id, user.id)
    except SQLAlchemyError:
        raise HTTPException(503, "Workflow queue unavailable", headers={"Retry-After": "1"}) from None
    if result is None:
        raise HTTPException(404, "Workflow not found")
    if not result:
        raise HTTPException(409, "Workflow has passed the cancellation boundary")
    return Response(status_code=204)
