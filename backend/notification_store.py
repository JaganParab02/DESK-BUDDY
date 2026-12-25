"""Write deduplicated events in the transaction that changes the resource."""
from datetime import timedelta
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from assistant_models import Alert, MutedGroup
from database import db_now, distributed


MESSAGES = {
    "workflow.succeeded": ("Workflow completed", "All required steps finished."),
    "workflow.failed": ("Workflow failed", "Review the workflow history."),
    "workflow.denied": ("Workflow denied", "A step was denied."),
    "workflow.outcome_unknown": ("Workflow outcome unknown", "Check the device before taking further action."),
    "workflow.interrupted": ("Workflow interrupted", "Review the recorded steps."),
    "device.online": ("Device connected", "An enrolled device connected."),
    "device.offline": ("Device disconnected", "An enrolled device went offline."),
    "credential.enrolled": ("Device enrolled", "A device credential was issued."),
    "credential.rotated": ("Device credential rotated", "The previous credential was invalidated."),
    "credential.revoked": ("Device revoked", "The enrollment was revoked."),
    "schedule.reminder_due": ("Reminder due", "A reminder is available in your agenda."),
    "schedule.review_workflows": ("Workflow review due", "Your scheduled review is available."),
    "schedule.approval_requested": ("Desktop proposal due", "Open the agenda to review the proposal."),
}


def emit(db, owner, category, resource, transition):
    if category not in MESSAGES or db.get(MutedGroup, (owner, category.split(".")[0])):
        return
    identity = uuid5(NAMESPACE_URL, f"deskbuddy/{owner}/{category}/{resource}/{transition}").hex
    insert = pg_insert if distributed(db.get_bind()) else sqlite_insert
    db.execute(insert(Alert).values(id=identity, owner=owner, category=category, resource=resource,
                                    created_at=db_now(db), seen=False).on_conflict_do_nothing(index_elements=["id"]))


def cutoff(db):
    return db_now(db) - timedelta(days=30)


def housekeeping(db):
    db.execute(delete(Alert).where(Alert.created_at <= cutoff(db)))
