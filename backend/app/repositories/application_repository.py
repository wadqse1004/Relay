from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.application import Application


def find_all(db: Session) -> list[Application]:
    statement = (
        select(Application)
        .where(Application.is_active.is_(True))
        .order_by(Application.id)
    )

    return list(db.scalars(statement).all())
