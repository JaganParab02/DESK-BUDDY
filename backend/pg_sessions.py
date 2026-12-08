"""Authoritative device-to-gateway leases and generation fencing."""
from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select, update

import database
from config import settings
from coordination_models import DeviceRoute
from device_credentials import verify_device_token
from models import Device

LEASE = timedelta(seconds=8)


@dataclass(frozen=True)
class Connection:
    device_id: str
    instance: str
    session: str
    generation: int


def lock_device(db, device_id):
    return db.scalar(select(Device).where(Device.device_id == device_id).with_for_update())


def current(db, device_id, now):
    route = db.get(DeviceRoute, device_id)
    if route is not None and route.session_id and route.expires_at > now and route.session_expires_at > now:
        return route
    return None


def matches(route, session, generation):
    return route is not None and route.session_id == session and route.generation == generation


def register(device_id, token, instance):
    with database.SessionLocal.begin() as db:
        device = lock_device(db, device_id)
        if device is None or device.revoked_at is not None or not verify_device_token(token, device.device_token):
            return None
        now = database.db_now(db)
        route = db.get(DeviceRoute, device_id)
        if current(db, device_id, now) is not None:
            return None
        if route is None:
            route = DeviceRoute(device_id=device_id, generation=0)
            db.add(route)
        route.generation += 1
        route.session_id = uuid4().hex
        route.instance_id = instance
        route.session_expires_at = now + timedelta(seconds=settings.socket_lifetime)
        route.expires_at = min(now + LEASE, route.session_expires_at)
        device.status = "online"
        device.last_seen = now
        return Connection(device_id, instance, route.session_id, route.generation)


def invalidate(db, device_id):
    route = db.get(DeviceRoute, device_id)
    if route is not None:
        route.generation += 1
        route.instance_id = route.session_id = route.expires_at = route.session_expires_at = None


def detach(connection):
    with database.SessionLocal.begin() as db:
        device = lock_device(db, connection.device_id)
        if device is None:
            return
        route = db.get(DeviceRoute, connection.device_id)
        if matches(route, connection.session, connection.generation):
            invalidate(db, connection.device_id)
            device.status = "offline"
            device.last_seen = database.db_now(db)


def touch(connection):
    with database.SessionLocal.begin() as db:
        device = lock_device(db, connection.device_id)
        if device is None or device.revoked_at is not None:
            return False
        now = database.db_now(db)
        if not matches(current(db, connection.device_id, now), connection.session, connection.generation):
            return False
        device.last_seen = now
        return True


def refresh(instance, sessions, renew):
    if not sessions:
        return set()
    with database.SessionLocal.begin() as db:
        stamp = database.db_now(db)
        conditions = (DeviceRoute.instance_id == instance, DeviceRoute.session_id.in_(sessions),
                      DeviceRoute.expires_at > stamp, DeviceRoute.session_expires_at > stamp)
        if renew:
            # The predicates also hold after any concurrent credential change.
            from sqlalchemy import func
            query = (update(DeviceRoute).where(*conditions)
                     .values(expires_at=func.least(stamp + LEASE, DeviceRoute.session_expires_at))
                     .returning(DeviceRoute.session_id))
        else:
            query = select(DeviceRoute.session_id).where(*conditions)
        return set(db.scalars(query))
