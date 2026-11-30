# backend/app/sockets.py
import asyncio
import socketio
import logging
import weakref
from asgiref.sync import async_to_sync
from django.conf import settings

logger = logging.getLogger(__name__)


def _create_server():
    cors_origins = getattr(settings, "CORS_ALLOWED_ORIGINS", [])
    kwargs = {}
    redis_url = getattr(settings, "REDIS_URL", None)
    if redis_url:
        kwargs["client_manager"] = socketio.AsyncRedisManager(redis_url)
    # Without client_manager python-socketio uses its in-memory AsyncManager.
    return socketio.AsyncServer(
        async_mode="asgi",
        cors_allowed_origins=cors_origins,
        transports=["websocket"],
        **kwargs,
    )


sio = _create_server()
# WebSocket authentication and room checks also use the ORM, outside Django's
# HTTP lifecycle. Bound them separately and release each connection afterwards.
_orm_slots = asyncio.Semaphore(settings.ASGI_HTTP_CONCURRENCY)

# The member pages join at most three rooms at once; the cap only stops abuse.
MAX_ROOMS_PER_CONNECTION = 16
MAX_ROOM_NAME_LENGTH = 64

# python-socketio handles every event in its own task, so a burst of joins
# would check the cap against the same snapshot. One lock per sid serializes
# them; a lock disappears once no join holds or waits for it.
_join_locks = weakref.WeakValueDictionary()


def _join_lock(sid):
    lock = _join_locks.get(sid)
    if lock is None:
        lock = _join_locks[sid] = asyncio.Lock()
    return lock


def _authenticate_socket(request):
    from django.db import connections
    from backend.oauth2.auth import CookieJWTAuthentication

    try:
        return CookieJWTAuthentication().authenticate(request)
    finally:
        connections.close_all()


def _authorize_join(user_id, room):
    from django.db import connections
    from .socket_rooms import may_join

    try:
        return may_join(user_id, room)
    finally:
        connections.close_all()


def _room_from(data):
    """The room name in a join/leave payload, or None if it is malformed."""
    if not isinstance(data, dict):
        return None
    room = data.get("room")
    if not isinstance(room, str) or len(room) > MAX_ROOM_NAME_LENGTH:
        return None
    return room


@sio.event
async def connect(sid, environ):
    from django.http import HttpRequest

    request = HttpRequest()
    cookies = environ.get("HTTP_COOKIE", "")
    for cookie in cookies.split(";"):
        cookie = cookie.strip()
        if cookie.startswith("access_token="):
            request.COOKIES["access_token"] = cookie.split("=", 1)[1]
            break

    async with _orm_slots:
        result = await asyncio.to_thread(_authenticate_socket, request)

    if result is None:
        logger.warning(f"Connection rejected, authentication failed: {sid}")
        return False

    user, token = result
    logger.debug(f"Client connected: {sid} (user={user.username})")
    await sio.save_session(sid, {"user_id": user.id, "username": user.username})


@sio.event
async def disconnect(sid):
    logger.debug(f"Client disconnected: {sid}")


@sio.event
async def join(sid, data):
    """Join a room after checking that the user may see its data.

    The return value is the acknowledgement for clients that ask for one.
    """
    room = _room_from(data)
    if room is None:
        return {"ok": False, "error": "invalid_room"}

    async with _join_lock(sid):
        return await _join(sid, room)


async def _join(sid, room):
    joined = [r for r in sio.rooms(sid) if r != sid]
    if room in joined:
        return {"ok": True}
    if len(joined) >= MAX_ROOMS_PER_CONNECTION:
        return {"ok": False, "error": "too_many_rooms"}

    session = await sio.get_session(sid)
    user_id = session.get("user_id")
    allowed = False
    if user_id is not None:
        async with _orm_slots:
            allowed = await asyncio.to_thread(_authorize_join, user_id, room)
    if not allowed:
        logger.warning("Client %s (user=%s) denied room %r", sid, user_id, room)
        return {"ok": False, "error": "forbidden"}

    logger.debug("Client %s joining room: %s", sid, room)
    await sio.enter_room(sid, room)
    return {"ok": True}


@sio.event
async def leave(sid, data):
    room = _room_from(data)
    # A client's own sid room is how the server reaches it directly.
    if room is None or room == sid:
        return {"ok": False, "error": "invalid_room"}
    logger.debug("Client %s leaving room: %s", sid, room)
    await sio.leave_room(sid, room)
    return {"ok": True}


@sio.event
async def ping(sid, data):
    logger.debug(f"Received ping from {sid}: {data}")
    await sio.emit("pong", {"message": "pong"}, to=sid)


def emit_event(
    event: str,
    data: dict,
    room: str | None = None,
    namespace: str | None = None,
    timeout: float | None = None,
):
    """
    Sync-safe Socket.IO emit wrapper for Django signals / ORM hooks.
    """

    async def emit():
        async with asyncio.timeout(timeout):
            await sio.emit(event, data, room=room, namespace=namespace)

    async_to_sync(emit)()
