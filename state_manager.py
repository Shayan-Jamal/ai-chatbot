from sqlmodel import Session, select
from database import engine, BotStatus, LeadDATA


def set_takeover(session_id: str, enable_human: bool):
    """enable_human=True -> Bot OFF (is_active=False). enable_human=False -> Bot ON."""
    with Session(engine) as db:
        status_row = db.exec(
            select(BotStatus).where(BotStatus.session_id == session_id)
        ).first()

        if not status_row:
            status_row = BotStatus(session_id=session_id)

        status_row.is_active = not enable_human
        db.add(status_row)
        db.commit()


def is_bot_active(session_id: str) -> bool:
    with Session(engine) as db:
        status_row = db.exec(
            select(BotStatus).where(BotStatus.session_id == session_id)
        ).first()

        if not status_row:
            return True

        return status_row.is_active


def DataRouter(session_id: str):
    with Session(engine) as db:
        data_row = db.exec(
            select(LeadDATA).where(LeadDATA.session_id == session_id)
        ).first()

        if not data_row or not data_row.email or not data_row.gender or not data_row.name:
            return "NotAvailable"

        return {
            "name": data_row.name,
            "email": data_row.email,
            "gender": data_row.gender,
            "session_id": data_row.session_id,
        }


def get_lead_info(session_id: str) -> dict | None:
    result = DataRouter(session_id)
    if result == "NotAvailable":
        return None
    return result
