import logging
from redis import Redis
from redis.exceptions import RedisError

from app.core.presence_store import (
    ExpiredTransition,
    PresenceStatus,
    PresenceStoreUnavailableError,
    SessionTransition,
)

logger = logging.getLogger("relay.presence.redis")

# =============================================================================
# Redis Key 설계 ({prefix} 기본값: "relay")
# - {prefix}:presence:session:{sid}      (HASH: user_id, instance_id, connected_at_ms, expires_at_ms; PEXPIRE 안전망)
# - {prefix}:presence:user:{uid}:sessions (SET: 활성 sid 목록)
# - {prefix}:presence:online             (SET: 현재 ONLINE인 user_id 목록)
# - {prefix}:presence:instance:{inst}    (SET: 해당 인스턴스가 소유한 sid 목록)
# - {prefix}:presence:expiry             (ZSET: member=sid, score=expires_at_ms [Redis TIME 기준])
# - {prefix}:presence:rev:{uid}          (STRING: 사용자별 단조 증가 revision 카운터)
#
# 모든 상태 전이와 만료 정리는 Redis 서버 TIME 기반 Lua Script로 원자적 실행한다.
# KEYS * / FLUSHALL / FLUSHDB를 일절 사용하지 않는다.
# =============================================================================

_ADD_SESSION_LUA = """
local prefix = ARGV[1]
local user_id = ARGV[2]
local sid = ARGV[3]
local instance_id = ARGV[4]
local ttl_ms = tonumber(ARGV[5])

local t = redis.call('TIME')
local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local expires_at_ms = now_ms + ttl_ms

local expiry_key = prefix .. ':presence:expiry'
local online_key = prefix .. ':presence:online'
local sess_key = prefix .. ':presence:session:' .. sid
local user_sess_key = prefix .. ':presence:user:' .. user_id .. ':sessions'
local inst_key = prefix .. ':presence:instance:' .. instance_id
local rev_key = prefix .. ':presence:rev:' .. user_id

-- 동일 SID가 다른 사용자에게 남아 있었다면 정리
local old_uid = redis.call('HGET', sess_key, 'user_id')
local old_inst = redis.call('HGET', sess_key, 'instance_id')
if old_uid and old_uid ~= user_id then
    local old_user_key = prefix .. ':presence:user:' .. old_uid .. ':sessions'
    redis.call('SREM', old_user_key, sid)
    if redis.call('SCARD', old_user_key) == 0 then
        redis.call('SREM', online_key, old_uid)
    end
end
if old_inst and old_inst ~= instance_id then
    redis.call('SREM', prefix .. ':presence:instance:' .. old_inst, sid)
end

-- 현재 사용자 Set에서 이미 만료된 고아 SID를 먼저 제거하여 정확한 prev_count 계산
local existing_sids = redis.call('SMEMBERS', user_sess_key)
local prev_valid_count = 0
for _, esid in ipairs(existing_sids) do
    local score = redis.call('ZSCORE', expiry_key, esid)
    if (not score) or tonumber(score) <= now_ms then
        if esid ~= sid then
            redis.call('SREM', user_sess_key, esid)
            redis.call('ZREM', expiry_key, esid)
            local einf = redis.call('HGET', prefix .. ':presence:session:' .. esid, 'instance_id')
            if einf then
                redis.call('SREM', prefix .. ':presence:instance:' .. einf, esid)
            end
            redis.call('DEL', prefix .. ':presence:session:' .. esid)
        end
    else
        prev_valid_count = prev_valid_count + 1
    end
end

local was_already_present = redis.call('SISMEMBER', user_sess_key, sid)

redis.call('HSET', sess_key,
    'user_id', user_id,
    'instance_id', instance_id,
    'connected_at_ms', tostring(now_ms),
    'expires_at_ms', tostring(expires_at_ms)
)
redis.call('PEXPIRE', sess_key, ttl_ms * 2)
redis.call('SADD', user_sess_key, sid)
redis.call('SADD', inst_key, sid)
redis.call('ZADD', expiry_key, expires_at_ms, sid)
redis.call('SADD', online_key, user_id)

local new_count = redis.call('SCARD', user_sess_key)
local changed = 0
local rev = tonumber(redis.call('GET', rev_key) or '0')
if prev_valid_count == 0 and was_already_present == 0 then
    changed = 1
    rev = redis.call('INCR', rev_key)
elseif prev_valid_count == 0 and was_already_present == 1 then
    -- 만료 직전 동일 SID 재등록 시에도 ONLINE 전이 보장
    changed = 1
    rev = redis.call('INCR', rev_key)
end

return {changed, new_count, rev, now_ms}
"""

_REMOVE_SESSION_LUA = """
local prefix = ARGV[1]
local expected_uid = ARGV[2]
local sid = ARGV[3]
local expected_inst = ARGV[4]

local t = redis.call('TIME')
local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)

local expiry_key = prefix .. ':presence:expiry'
local online_key = prefix .. ':presence:online'
local sess_key = prefix .. ':presence:session:' .. sid

local sess_uid = redis.call('HGET', sess_key, 'user_id')
local sess_inst = redis.call('HGET', sess_key, 'instance_id')

local target_uid = sess_uid
if (not target_uid) or target_uid == '' then
    if expected_uid == '' then
        return {0, 0, 0, now_ms, ''}
    end
    target_uid = expected_uid
    local user_sess_key = prefix .. ':presence:user:' .. target_uid .. ':sessions'
    local cnt = redis.call('SCARD', user_sess_key)
    local rev = tonumber(redis.call('GET', prefix .. ':presence:rev:' .. target_uid) or '0')
    return {0, cnt, rev, now_ms, target_uid}
end

if expected_uid ~= '' and target_uid ~= expected_uid then
    local ukey = prefix .. ':presence:user:' .. expected_uid .. ':sessions'
    local cnt = redis.call('SCARD', ukey)
    local rev = tonumber(redis.call('GET', prefix .. ':presence:rev:' .. expected_uid) or '0')
    return {0, cnt, rev, now_ms, expected_uid}
end

if expected_inst ~= '' and sess_inst and sess_inst ~= expected_inst then
    local ukey = prefix .. ':presence:user:' .. target_uid .. ':sessions'
    local cnt = redis.call('SCARD', ukey)
    local rev = tonumber(redis.call('GET', prefix .. ':presence:rev:' .. target_uid) or '0')
    return {0, cnt, rev, now_ms, target_uid}
end

local user_sess_key = prefix .. ':presence:user:' .. target_uid .. ':sessions'
local rev_key = prefix .. ':presence:rev:' .. target_uid

local was_member = redis.call('SREM', user_sess_key, sid)
redis.call('ZREM', expiry_key, sid)
redis.call('DEL', sess_key)
if sess_inst and sess_inst ~= '' then
    redis.call('SREM', prefix .. ':presence:instance:' .. sess_inst, sid)
end

-- 남은 SID 중 이미 만료된 고아 SID 함께 정리하여 정확한 활성 세션 수 계산
local remaining_sids = redis.call('SMEMBERS', user_sess_key)
local valid_count = 0
for _, rsid in ipairs(remaining_sids) do
    local score = redis.call('ZSCORE', expiry_key, rsid)
    if (not score) or tonumber(score) <= now_ms then
        redis.call('SREM', user_sess_key, rsid)
        redis.call('ZREM', expiry_key, rsid)
        local rinst = redis.call('HGET', prefix .. ':presence:session:' .. rsid, 'instance_id')
        if rinst then
            redis.call('SREM', prefix .. ':presence:instance:' .. rinst, rsid)
        end
        redis.call('DEL', prefix .. ':presence:session:' .. rsid)
    else
        valid_count = valid_count + 1
    end
end

local changed = 0
local rev = tonumber(redis.call('GET', rev_key) or '0')
if valid_count == 0 then
    local removed_online = redis.call('SREM', online_key, target_uid)
    if removed_online == 1 or was_member == 1 then
        if removed_online == 1 then
            changed = 1
            rev = redis.call('INCR', rev_key)
        end
    end
end

return {changed, valid_count, rev, now_ms, target_uid}
"""

_RENEW_SESSION_LUA = """
local prefix = ARGV[1]
local user_id = ARGV[2]
local sid = ARGV[3]
local instance_id = ARGV[4]
local ttl_ms = tonumber(ARGV[5])

local t = redis.call('TIME')
local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local expires_at_ms = now_ms + ttl_ms

local expiry_key = prefix .. ':presence:expiry'
local online_key = prefix .. ':presence:online'
local sess_key = prefix .. ':presence:session:' .. sid
local user_sess_key = prefix .. ':presence:user:' .. user_id .. ':sessions'
local inst_key = prefix .. ':presence:instance:' .. instance_id
local rev_key = prefix .. ':presence:rev:' .. user_id

local existing_uid = redis.call('HGET', sess_key, 'user_id')
local existing_inst = redis.call('HGET', sess_key, 'instance_id')

if existing_uid and existing_inst then
    if existing_uid ~= user_id or existing_inst ~= instance_id then
        -- 다른 인스턴스나 사용자 소유 세션은 갱신하지 않음
        return {0, 0, 0, now_ms, 0}
    end
    redis.call('HSET', sess_key, 'expires_at_ms', tostring(expires_at_ms))
    redis.call('PEXPIRE', sess_key, ttl_ms * 2)
    redis.call('ZADD', expiry_key, expires_at_ms, sid)
    redis.call('SADD', user_sess_key, sid)
    redis.call('SADD', inst_key, sid)
    local added_online = redis.call('SADD', online_key, user_id)
    local cnt = redis.call('SCARD', user_sess_key)
    local rev = tonumber(redis.call('GET', rev_key) or '0')
    local changed = 0
    if added_online == 1 then
        changed = 1
        rev = redis.call('INCR', rev_key)
    end
    return {changed, cnt, rev, now_ms, 1}
end

-- Redis 재시작/데이터 초기화 이후 살아 있는 로컬 유효 세션 재등록
local prev_online = redis.call('SISMEMBER', online_key, user_id)
redis.call('HSET', sess_key,
    'user_id', user_id,
    'instance_id', instance_id,
    'connected_at_ms', tostring(now_ms),
    'expires_at_ms', tostring(expires_at_ms)
)
redis.call('PEXPIRE', sess_key, ttl_ms * 2)
redis.call('SADD', user_sess_key, sid)
redis.call('SADD', inst_key, sid)
redis.call('ZADD', expiry_key, expires_at_ms, sid)
redis.call('SADD', online_key, user_id)

local cnt = redis.call('SCARD', user_sess_key)
local rev = tonumber(redis.call('GET', rev_key) or '0')
local changed = 0
if prev_online == 0 then
    changed = 1
    rev = redis.call('INCR', rev_key)
end
return {changed, cnt, rev, now_ms, 2}
"""

_SWEEP_EXPIRED_LUA = """
local prefix = ARGV[1]
local batch_limit = tonumber(ARGV[2])

local t = redis.call('TIME')
local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)

local expiry_key = prefix .. ':presence:expiry'
local online_key = prefix .. ':presence:online'

local expired_sids = redis.call('ZRANGEBYSCORE', expiry_key, '-inf', now_ms, 'LIMIT', 0, batch_limit)
local affected_uids = {}
local affected_set = {}

for _, sid in ipairs(expired_sids) do
    local score = redis.call('ZSCORE', expiry_key, sid)
    if score and tonumber(score) <= now_ms then
        redis.call('ZREM', expiry_key, sid)
        local sess_key = prefix .. ':presence:session:' .. sid
        local uid = redis.call('HGET', sess_key, 'user_id')
        local inst = redis.call('HGET', sess_key, 'instance_id')
        redis.call('DEL', sess_key)
        if inst and inst ~= '' then
            redis.call('SREM', prefix .. ':presence:instance:' .. inst, sid)
        end
        if uid and uid ~= '' then
            redis.call('SREM', prefix .. ':presence:user:' .. uid .. ':sessions', sid)
            if not affected_set[uid] then
                affected_set[uid] = true
                table.insert(affected_uids, uid)
            end
        end
    end
end

local transitions = {}
for _, uid in ipairs(affected_uids) do
    local ukey = prefix .. ':presence:user:' .. uid .. ':sessions'
    local rem = redis.call('SMEMBERS', ukey)
    local valid = 0
    for _, rsid in ipairs(rem) do
        local sc = redis.call('ZSCORE', expiry_key, rsid)
        if (not sc) or tonumber(sc) <= now_ms then
            redis.call('SREM', ukey, rsid)
            redis.call('ZREM', expiry_key, rsid)
            redis.call('DEL', prefix .. ':presence:session:' .. rsid)
        else
            valid = valid + 1
        end
    end
    if valid == 0 then
        local removed_online = redis.call('SREM', online_key, uid)
        if removed_online == 1 then
            local rev = redis.call('INCR', prefix .. ':presence:rev:' .. uid)
            table.insert(transitions, uid)
            table.insert(transitions, tostring(rev))
            table.insert(transitions, tostring(now_ms))
        end
    end
end

return transitions
"""

_GET_ONLINE_USERS_LUA = """
local prefix = ARGV[1]
local t = redis.call('TIME')
local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)

local expiry_key = prefix .. ':presence:expiry'
local online_key = prefix .. ':presence:online'
local members = redis.call('SMEMBERS', online_key)
local active = {}

for _, uid in ipairs(members) do
    local ukey = prefix .. ':presence:user:' .. uid .. ':sessions'
    local sids = redis.call('SMEMBERS', ukey)
    local has_valid = false
    for _, sid in ipairs(sids) do
        local sc = redis.call('ZSCORE', expiry_key, sid)
        if sc and tonumber(sc) > now_ms then
            has_valid = true
            break
        end
    end
    if has_valid then
        table.insert(active, uid)
    end
end

return active
"""

_GET_USER_ACTIVE_SESSIONS_LUA = """
local prefix = ARGV[1]
local user_id = ARGV[2]
local t = redis.call('TIME')
local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)

local expiry_key = prefix .. ':presence:expiry'
local ukey = prefix .. ':presence:user:' .. user_id .. ':sessions'
local sids = redis.call('SMEMBERS', ukey)
local valid = {}

for _, sid in ipairs(sids) do
    local sc = redis.call('ZSCORE', expiry_key, sid)
    if sc and tonumber(sc) > now_ms then
        table.insert(valid, sid)
    end
end

return valid
"""


class RedisPresenceStore:
    """
    Redis Lua Script 기반 분산 PresenceStore 구현체.
    - 다중 Backend 인스턴스 간 원자적 ONLINE/OFFLINE 전이 및 revision 관리
    - ZSET 만료 인덱스 + TTL 갱신 + 주기적 고아 세션 정리
    - 장애 발생 시 임의로 InMemory로 전환하지 않고 PresenceStoreUnavailableError를 발생시켜
      split-brain을 원천 차단한다.
    """

    def __init__(
        self,
        redis_url: str,
        key_prefix: str = "relay",
        session_ttl_seconds: int = 45,
        instance_id: str = "default",
        connect_timeout: float = 2.0,
        socket_timeout: float = 2.0,
    ) -> None:
        self.redis_url = redis_url
        self.key_prefix = key_prefix.strip(":") or "relay"
        self.session_ttl_ms = max(1000, int(session_ttl_seconds * 1000))
        self.instance_id = instance_id
        self.client = Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=connect_timeout,
            socket_timeout=socket_timeout,
            retry_on_timeout=False,
        )
        self._add_script = self.client.register_script(_ADD_SESSION_LUA)
        self._remove_script = self.client.register_script(_REMOVE_SESSION_LUA)
        self._renew_script = self.client.register_script(_RENEW_SESSION_LUA)
        self._sweep_script = self.client.register_script(_SWEEP_EXPIRED_LUA)
        self._online_script = self.client.register_script(_GET_ONLINE_USERS_LUA)
        self._user_sessions_script = self.client.register_script(
            _GET_USER_ACTIVE_SESSIONS_LUA
        )

    def _raise_unavailable(self, action: str, exc: Exception) -> None:
        logger.warning("redis presence %s failed error=%s", action, repr(exc))
        raise PresenceStoreUnavailableError(
            f"Redis presence store unavailable during {action}: {exc}"
        ) from exc

    def add_session(
        self,
        user_id: int,
        sid: str,
        instance_id: str | None = None,
    ) -> SessionTransition:
        owner = instance_id or self.instance_id
        try:
            res = self._add_script(
                keys=[],
                args=[
                    self.key_prefix,
                    str(user_id),
                    sid,
                    owner,
                    str(self.session_ttl_ms),
                ],
            )
            changed = bool(int(res[0]))
            new_count = int(res[1])
            rev = int(res[2])
            now_ms = int(res[3])
            return SessionTransition(
                user_id=user_id,
                sid=sid,
                previous_status="OFFLINE" if changed else "ONLINE",
                current_status="ONLINE" if new_count > 0 else "OFFLINE",
                changed=changed,
                session_count=new_count,
                revision=rev,
                timestamp_ms=now_ms,
            )
        except RedisError as exc:
            self._raise_unavailable("add_session", exc)
            raise  # unreachable

    def remove_session(
        self,
        user_id: int,
        sid: str,
        instance_id: str | None = None,
    ) -> SessionTransition:
        expected_inst = instance_id or ""
        try:
            res = self._remove_script(
                keys=[],
                args=[self.key_prefix, str(user_id), sid, expected_inst],
            )
            changed = bool(int(res[0]))
            valid_count = int(res[1])
            rev = int(res[2])
            now_ms = int(res[3])
            current_status: PresenceStatus = (
                "ONLINE" if valid_count > 0 else "OFFLINE"
            )
            previous_status: PresenceStatus = (
                "ONLINE" if changed else current_status
            )
            return SessionTransition(
                user_id=user_id,
                sid=sid,
                previous_status=previous_status,
                current_status=current_status,
                changed=changed,
                session_count=valid_count,
                revision=rev,
                timestamp_ms=now_ms,
            )
        except RedisError as exc:
            self._raise_unavailable("remove_session", exc)
            raise  # unreachable

    def remove_sid(
        self,
        sid: str,
        instance_id: str | None = None,
    ) -> SessionTransition | None:
        expected_inst = instance_id or ""
        try:
            res = self._remove_script(
                keys=[],
                args=[self.key_prefix, "", sid, expected_inst],
            )
            resolved_uid = str(res[4]) if len(res) > 4 else ""
            if not resolved_uid.isdigit():
                return None
            uid = int(resolved_uid)
            changed = bool(int(res[0]))
            valid_count = int(res[1])
            rev = int(res[2])
            now_ms = int(res[3])
            current_status: PresenceStatus = (
                "ONLINE" if valid_count > 0 else "OFFLINE"
            )
            previous_status: PresenceStatus = (
                "ONLINE" if changed else current_status
            )
            return SessionTransition(
                user_id=uid,
                sid=sid,
                previous_status=previous_status,
                current_status=current_status,
                changed=changed,
                session_count=valid_count,
                revision=rev,
                timestamp_ms=now_ms,
            )
        except RedisError as exc:
            self._raise_unavailable("remove_sid", exc)
            raise  # unreachable

    def renew_session(
        self,
        sid: str,
        user_id: int,
        instance_id: str,
    ) -> SessionTransition | None:
        try:
            res = self._renew_script(
                keys=[],
                args=[
                    self.key_prefix,
                    str(user_id),
                    sid,
                    instance_id,
                    str(self.session_ttl_ms),
                ],
            )
            changed = bool(int(res[0]))
            cnt = int(res[1])
            rev = int(res[2])
            now_ms = int(res[3])
            if not changed:
                return None
            return SessionTransition(
                user_id=user_id,
                sid=sid,
                previous_status="OFFLINE",
                current_status="ONLINE",
                changed=True,
                session_count=cnt,
                revision=rev,
                timestamp_ms=now_ms,
            )
        except RedisError as exc:
            self._raise_unavailable("renew_session", exc)
            raise  # unreachable

    def sweep_expired(self, batch_limit: int = 200) -> list[ExpiredTransition]:
        try:
            raw = self._sweep_script(
                keys=[],
                args=[self.key_prefix, str(batch_limit)],
            )
            transitions: list[ExpiredTransition] = []
            for idx in range(0, len(raw), 3):
                uid = int(raw[idx])
                rev = int(raw[idx + 1])
                ts_ms = int(raw[idx + 2])
                transitions.append(
                    ExpiredTransition(
                        user_id=uid,
                        revision=rev,
                        timestamp_ms=ts_ms,
                    )
                )
            return transitions
        except RedisError as exc:
            self._raise_unavailable("sweep_expired", exc)
            raise  # unreachable

    def get_user_status(self, user_id: int) -> PresenceStatus:
        sessions = self.get_user_sessions(user_id)
        return "ONLINE" if len(sessions) > 0 else "OFFLINE"

    def get_online_user_ids(self) -> set[int]:
        try:
            raw = self._online_script(keys=[], args=[self.key_prefix])
            return {int(uid) for uid in raw if str(uid).isdigit()}
        except RedisError as exc:
            self._raise_unavailable("get_online_user_ids", exc)
            raise  # unreachable

    def get_user_revision(self, user_id: int) -> int:
        try:
            val = self.client.get(f"{self.key_prefix}:presence:rev:{user_id}")
            return int(val) if val and str(val).isdigit() else 0
        except RedisError as exc:
            self._raise_unavailable("get_user_revision", exc)
            raise  # unreachable

    def get_session_count(self, user_id: int) -> int:
        return len(self.get_user_sessions(user_id))

    def get_user_sessions(self, user_id: int) -> set[str]:
        try:
            raw = self._user_sessions_script(
                keys=[],
                args=[self.key_prefix, str(user_id)],
            )
            return {str(s) for s in raw}
        except RedisError as exc:
            self._raise_unavailable("get_user_sessions", exc)
            raise  # unreachable

    def ping(self) -> bool:
        try:
            return bool(self.client.ping())
        except RedisError:
            return False

    def reset(self) -> None:
        """
        테스트 정리 전용: KEYS * / FLUSHDB 대신 SCAN으로 현재 key_prefix 하위 키만 안전하게 삭제한다.
        """
        try:
            pattern = f"{self.key_prefix}:presence:*"
            cursor = 0
            while True:
                cursor, keys = self.client.scan(
                    cursor=cursor, match=pattern, count=200
                )
                if keys:
                    self.client.delete(*keys)
                if cursor == 0:
                    break
        except RedisError as exc:
            self._raise_unavailable("reset", exc)
