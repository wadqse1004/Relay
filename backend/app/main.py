from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import socketio

from app.core.config import settings
from app.core.database import check_database_connection
from app.core.presence_store import get_presence_store
from app.core.socketio_server import (
    sio,
    start_presence_background_tasks,
    stop_presence_background_tasks,
)
from app.routers.department_router import router as department_router
from app.routers.user_router import router as user_router
from app.routers.auth_router import router as auth_router
from app.routers.approval_router import router as approval_router
from app.routers.leave_router import router as leave_router
from app.routers.issue_router import router as issue_router
from app.routers.application_router import router as application_router
from app.routers.common_code_router import router as common_code_router
from app.routers.mention_router import router as mention_router
from app.routers.notification_router import router as notification_router
from app.routers.channel_router import router as channel_router
from app.routers.message_router import router as message_router
from app.routers.presence_router import router as presence_router
import app.models


@asynccontextmanager
async def lifespan(_: FastAPI):
    await start_presence_background_tasks()
    try:
        yield
    finally:
        await stop_presence_background_tasks()


fastapi_app = FastAPI(
    title="Relay API",
    version="0.1.0",
    lifespan=lifespan,
)


fastapi_app.include_router(department_router)
fastapi_app.include_router(user_router)
fastapi_app.include_router(auth_router)
fastapi_app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
fastapi_app.include_router(approval_router)
fastapi_app.include_router(leave_router)
fastapi_app.include_router(issue_router)
fastapi_app.include_router(application_router)
fastapi_app.include_router(common_code_router)
fastapi_app.include_router(mention_router)
fastapi_app.include_router(notification_router)
fastapi_app.include_router(channel_router)
fastapi_app.include_router(message_router)
fastapi_app.include_router(presence_router)


@fastapi_app.get("/")
def root():
    return {
        "message": "Relay API"
    }


@fastapi_app.get("/health")
def health():
    db_connected = check_database_connection()
    redis_status = (
        "connected" if get_presence_store().ping() else "disconnected"
    ) if settings.is_redis_presence_enabled else "disabled"

    return {
        "status": "ok" if db_connected else "error",
        "database": "connected" if db_connected else "disconnected",
        "presence_backend": settings.presence_store_backend,
        "socketio_backend": settings.socketio_manager_backend,
        "redis": redis_status,
        "instance_id": settings.resolved_instance_id,
    }


app = socketio.ASGIApp(
    sio,
    other_asgi_app=fastapi_app,
)
