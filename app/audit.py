from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.models import EventLog

logger = logging.getLogger("godrive")


def log_event(db: Session, kind: str, actor: str, action: str, details: dict | None = None, commit: bool = False):
    db.add(EventLog(kind=kind, actor=actor, action=action, details=details))
    logger.info("%s %s %s", kind, actor, action)
    if commit:
        db.commit()
