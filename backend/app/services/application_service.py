from sqlalchemy.orm import Session

from app.models.application import Application
from app.repositories import application_repository


def get_applications(db: Session) -> list[Application]:
    return application_repository.find_all(db)
