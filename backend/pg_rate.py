"""Bounded PostgreSQL quotas shared by all API and gateway replicas."""
import hashlib
import math
from datetime import timedelta

from sqlalchemy import delete, func, select

import database
from config import settings
from coordination_models import Quota

NAMESPACE = 24402
SHARDS = 16


def retry_after(scope, key, limit):
    digest = hashlib.sha256(f"{scope}\0{key}".encode()).hexdigest()
    shard = int(digest[:2], 16) % SHARDS
    with database.SessionLocal.begin() as db:
        database.transaction_lock(db, NAMESPACE, shard)
        now = database.db_now(db)
        bucket = db.get(Quota, digest)
        if bucket is not None:
            if bucket.expires_at <= now:
                bucket.expires_at = now + timedelta(seconds=settings.rate_window)
                bucket.count = 0
            if bucket.count >= limit:
                return max(1, math.ceil((bucket.expires_at - now).total_seconds()))
            bucket.count += 1
            return None
        db.execute(delete(Quota).where(Quota.shard == shard, Quota.expires_at <= now))
        count, first = db.execute(select(func.count(Quota.key), func.min(Quota.expires_at))
                                  .where(Quota.shard == shard)).one()
        if count >= settings.limiter_keys // SHARDS:
            return max(1, math.ceil((first - now).total_seconds()))
        db.add(Quota(key=digest, shard=shard, expires_at=now + timedelta(seconds=settings.rate_window), count=1))
        return None
