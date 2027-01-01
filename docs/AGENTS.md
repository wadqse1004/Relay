# Relay Agent Rules

## Project Goal

Build an internal company workflow platform.

Core features:

- leave / half-day request and approval
- internal issue tracking
- employee and department management
- internal collaboration
- notifications

## Tech Stack

Frontend:

- React
- TypeScript
- Vite

Backend:

- Python
- FastAPI
- SQLAlchemy
- Pydantic
- Alembic

Database:

- PostgreSQL

## Repository Structure

/frontend
/backend
/database
/docs

## Development Rules

- Work incrementally.
- Do not implement future-stage features unless explicitly requested.
- Do not modify unrelated files.
- Avoid unnecessary abstraction.
- Reuse existing structure and conventions.
- Inspect existing code before making changes.
- Run available tests/build/type checks after changes.
- Always derive the authenticated actor from the server-side JWT `CurrentUser` dependency (`get_current_user`) on protected APIs and from the verified JWT handshake on Socket.IO.
- Never trust client-supplied user IDs (`user_id`, `reporter_id`, `author_id`, `approver_id`, `recipient_id`, `current_user_id`, or query string `user_id`) as authentication identity.
- Always emit Socket.IO realtime events only after the database transaction `commit()` succeeds (best-effort; emit failures must not roll back committed DB data).
- Separate Authentication (JWT `CurrentUser`) from Authorization (server-side role checks in `app/core/permissions.py` / Service layer); never rely on UI hiding alone.
- Enforce `ISSUE_STATUS` transition rules and INSERT ONLY `issue_histories` recording for changed fields only.
- Acquire PostgreSQL row locks in a consistent order (`approval_documents` → `approval_lines` → `leave_balances` with `FOR UPDATE`) during approval/leave state changes to prevent race conditions and deadlocks.
- Enforce server-side channel membership and role checks (`OWNER` / `ADMIN` / `MEMBER`) on all channel/message APIs; never expose private channel existence or messages to non-members.
- Preserve same-channel referential integrity for chat messages (`parent_message_id`) and read pointers (`last_read_message_id`) at both service and PostgreSQL composite-FK levels.
- Keep chat read pointers (`PATCH /api/channels/{channel_id}/read`) monotonic by `(created_at, id)` and auto-archive channels when the last active member leaves to prevent managerless channels.
- Never render user-authored chat messages as raw HTML; guard Enter-to-send against active IME composition and guard channel switches against stale async responses.
- Share one JWT-authenticated Socket.IO connection across Notification (`user:{user_id}`) and Chat (`channel:{channel_id}`); enforce active channel membership on `chat:channel:join`, evict all user sessions on leave/kick after commit, and re-verify active membership/token expiry right before emitting `chat:message:new`.
- Deduplicate realtime chat messages by `message.id` across REST responses, Socket events, and reconnect `after_id` recovery (using an overlap window to tolerate MVCC commit ordering), and keep PostgreSQL as the source of truth for channel `unread_count`.
- Enforce author-only message edits and Soft Deletes (`is_deleted`/`deleted_at`) with consistent lock order (`channels FOR SHARE` → `channel_members FOR SHARE` → `messages FOR UPDATE`/`FOR SHARE` → `message_reactions`), never expose deleted original content in REST/Socket/thread previews, and block new edits/replies/reactions on deleted messages or archived channels.
- Keep threads strictly 1-level (`parent_message_id` pointing to a top-level message in the same channel), separate replies from main channel lists/unread counts/read pointers, emit user-neutral reaction counts in shared rooms (never leak per-user `reacted_by_me`), and guard frontend state against delayed/out-of-order edit or reaction events resurrecting deleted messages.
- Manage user online presence (`ONLINE` / `OFFLINE`) through the `PresenceStore` Protocol abstraction (`InMemoryPresenceStore` in single-node mode, `RedisPresenceStore` in distributed mode) using multi-session SID tracking: transition to `ONLINE` only on the first active session, remain `ONLINE` while any valid session stays connected, persist UTC `users.last_seen_at` via monotonic conditional `UPDATE` and emit `presence:updated` (`OFFLINE`) only when the last valid session ends (never update DB on heartbeat, never trust client-supplied status/user_id, never include PII in events, and fall back to `UNKNOWN` on frontend when presence availability cannot be confirmed).
- In Redis distributed mode, execute Presence state transitions, TTL renewals, and orphan session sweeps atomically via Redis Lua scripts using Redis server `TIME`, per-user monotonic `revision`, `generation` epoch (`SETNX`), and `sid_meta` companion index (never use `KEYS *`, `FLUSHALL`, or `FLUSHDB`, and ensure physical HASH expiration cannot leave orphan `user`/`instance`/`online` entries); never silently fall back to `InMemoryPresenceStore` on Redis outage (prevent split-brain), preserve PostgreSQL business REST APIs, and enforce per-node PostgreSQL membership/expiry re-verification in `RelayAsyncRedisManager._handle_emit` before delivering remote Pub/Sub room events to local sockets.
- On Redis recovery while client sockets remain connected (`presence:status {available: true, scope: "realtime"}`), re-synchronize Chat (authoritative latest window + `ids` refresh + open thread + membership eviction), Notifications, and Presence Snapshot via single in-flight guarded REST calls without requiring a full page reload; offload blocking sync DB/Redis operations inside async Socket.IO loops via `asyncio.to_thread` and use batch queries (`find_active_user_ids`) to avoid N+1 queries.
- Never return raw internal exception strings (`str(e)`) in HTTP 500 responses, validate foreign-key inputs (`leave_type_id`, active `approver_ids`, no self-approval) with HTTP 400 before DB flush, preserve reproducible regression tests for every fixed defect, and treat Refresh Token/HttpOnly cookie/server-side revocation as mandatory pre-production security gates.
- Keep thread `reply_count` idempotent by applying server-authoritative `parent_reply_count` on REST reply create/delete and `chat:thread:reply:new`/`chat:message:deleted` events (never blindly `+1`/`-1` across REST and Socket races).
- Scope chat mentions (`USER` active channel members only, `DEPARTMENT` active dept ∩ active channel members, `@all` channel `OWNER`/`ADMIN` only) inside the message DB transaction (send notifications only on initial creation, never on edit; never include private message body in notification text; block unauthorized/kicked channel deep-links), and serve `/users` via minimal-PII `GET /api/users/directory` + shared `PresenceProvider` without per-user presence N+1 requests.
- Keep Notification Sound & Toast UX (`NotificationProvider`, `notificationSound.ts`, `notificationSettings.ts`, `notificationTabCoordinator.ts`) strictly frontend-only on top of existing `ISSUE_MENTION`/`CHAT_MENTION` real-time `notification:new` events: never trigger sound/Toast on initial REST load, page reload, Socket reconnect recovery, or Redis outage resync; never leak PRIVATE chat content or render raw HTML in Toasts; deduplicate across same-profile tabs via Web Locks (`navigator.locks`) + bounded `localStorage` claim records with representative priority (`focused > visible > fallback`); and persist per-user settings in `localStorage` (`relay:notification-settings:{user_id}`) without altering DB schemas or adding extra Socket connections.

## Database Rules

- Use snake_case.
- Use BIGINT GENERATED ALWAYS AS IDENTITY for PK.
- Use BOOLEAN for true/false values.
- Use code_groups/common_codes for simple master codes.
- Use separate master tables for entities with relationships.
- Business/master tables should include:
  - created_by
  - created_at
  - updated_by
  - updated_at

## Architecture

Backend:

Router
→ Service
→ Repository
→ Database

Frontend:

pages
components
hooks
api
types

## MVP Scope

Do not introduce these unless explicitly requested:

- Redis
- Kafka
- Docker (production deployment stack)
- Kubernetes
- Raw WebSocket chat server (Socket.IO is used for realtime notifications and realtime chat)
