"""Campus alert delivery records (one per alert and recipient).

PENDING   -> the user has not received it yet (offline, or sending failed fewer than 3 times)
DELIVERED -> received live, or seen when the user opened the site
FAILED    -> sending to a CONNECTED user failed ALERT_MAX_ATTEMPTS times
"""
import uuid
from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.service import now
from app.database import SessionLocal
from app.safety.models import (Alert, AlertDelivery, DeliveryStatus, Incident, IncidentStatus)


def alert_payload(alert: Alert, incident: Incident, delivery: AlertDelivery | None = None) -> dict:
    """What students and professors see: never confidence, severity or evidence."""
    payload = {
        "alert_id": str(alert.alert_id),
        "event_type": incident.event_type,
        "location": incident.location,
        "action_type": alert.action_type,
        "instructions": alert.instructions,
        "sent_at": alert.sent_at.isoformat(),
        "replaced": alert.replaced_by_alert_id is not None,  # a newer alert exists for this incident
    }
    if delivery is not None:
        payload["acknowledged"] = delivery.acknowledged
    return payload


def _active_alerts_query(user_id: uuid.UUID):
    return (select(AlertDelivery, Alert, Incident)
            .join(Alert, AlertDelivery.alert_id == Alert.alert_id)
            .join(Incident, Alert.incident_id == Incident.incident_id)
            .where(AlertDelivery.user_id == user_id, Incident.status != IncidentStatus.CLOSED.value)
            .order_by(Alert.sent_at.desc()))


def pending_for(user_ids: list[uuid.UUID]) -> list[tuple[uuid.UUID, uuid.UUID, dict]]:
    """PENDING deliveries for these (connected) users that are due for a try."""
    if not user_ids:
        return []
    due = now() - timedelta(seconds=settings.alert_retry_seconds)
    with SessionLocal() as db:
        rows = db.execute(
            select(AlertDelivery, Alert, Incident)
            .join(Alert, AlertDelivery.alert_id == Alert.alert_id)
            .join(Incident, Alert.incident_id == Incident.incident_id)
            .where(AlertDelivery.user_id.in_(user_ids),
                   AlertDelivery.delivery_status == DeliveryStatus.PENDING.value,
                   Incident.status != IncidentStatus.CLOSED.value,
                   or_(AlertDelivery.last_attempt_at.is_(None), AlertDelivery.last_attempt_at <= due))
            .order_by(Alert.sent_at)  # oldest first, so the newest arrives last
        ).all()
        return [(d.alert_id, d.user_id, alert_payload(a, i, d)) for d, a, i in rows]


def record_attempt(alert_id: uuid.UUID, user_id: uuid.UUID, sent: bool) -> None:
    """Called after trying to send to a connected user."""
    with SessionLocal() as db:
        delivery = db.get(AlertDelivery, (alert_id, user_id))
        if delivery is None or delivery.delivery_status != DeliveryStatus.PENDING.value:
            return
        delivery.attempts += 1
        delivery.last_attempt_at = now()
        if sent:
            delivery.delivery_status = DeliveryStatus.DELIVERED.value
        elif delivery.attempts >= settings.alert_max_attempts:
            delivery.delivery_status = DeliveryStatus.FAILED.value
        db.commit()


def list_and_mark_seen(db: Session, user_id: uuid.UUID) -> list[dict]:
    """The user's active alerts. Opening the site counts as delivery."""
    rows = db.execute(_active_alerts_query(user_id)).all()
    for delivery, _, _ in rows:
        if delivery.delivery_status != DeliveryStatus.DELIVERED.value:
            delivery.delivery_status = DeliveryStatus.DELIVERED.value
    db.commit()
    return [alert_payload(a, i, d) for d, a, i in rows]
