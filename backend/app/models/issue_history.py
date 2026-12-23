from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, String, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class IssueHistory(Base):
    __tablename__ = "issue_histories"

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
    )

    issue_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("issues.id"),
        nullable=False,
    )

    actor_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id"),
        nullable=True,
    )

    action_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    field_name: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    old_value: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )

    new_value: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )

    comment: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP,
        nullable=False,
    )
