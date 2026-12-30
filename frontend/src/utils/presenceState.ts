import type {
  PresenceSnapshotResponse,
  PresenceStatus,
  PresenceUpdatedEvent,
  UserPresence,
} from "../types/presence";

function parseIsoMs(value: string | null | undefined): number {
  if (!value) {
    return 0;
  }
  const ms = new Date(value).getTime();
  return Number.isNaN(ms) ? 0 : ms;
}

/**
 * REST Presence Snapshot을 현재 맵에 병합한다.
 * REST 요청 진행 중에 더 최신 Socket presence:updated 이벤트가 먼저 도착했다면
 * 오래된 Snapshot 응답이 최신 실시간 상태를 덮어쓰지 않도록 방어한다.
 */
export function mergePresenceSnapshot(
  current: Record<number, UserPresence>,
  snapshot: PresenceSnapshotResponse,
  socketEventTimestamps: ReadonlyMap<number, number>
): Record<number, UserPresence> {
  const snapshotMs = parseIsoMs(snapshot.server_time);
  const snapshotGen = snapshot.generation ?? null;
  const next: Record<number, UserPresence> = {};

  for (const item of snapshot.items) {
    const existing = current[item.user_id];
    const lastSocketMs = socketEventTimestamps.get(item.user_id) ?? 0;
    const itemGen = item.generation ?? snapshotGen;

    const existingIsNewerGeneration =
      existing?.generation != null &&
      itemGen != null &&
      existing.generation > itemGen;
    const snapshotIsNewerGeneration =
      existing?.generation != null &&
      itemGen != null &&
      itemGen > existing.generation;
    const sameGenerationHigherSocketRev =
      existing?.generation != null &&
      itemGen != null &&
      existing.generation === itemGen &&
      existing.revision != null &&
      item.revision != null &&
      existing.revision > item.revision;

    if (
      existing &&
      !snapshotIsNewerGeneration &&
      (existingIsNewerGeneration ||
        sameGenerationHigherSocketRev ||
        (lastSocketMs > 0 && snapshotMs > 0 && lastSocketMs > snapshotMs))
    ) {
      next[item.user_id] = existing;
      continue;
    }

    next[item.user_id] = {
      user_id: item.user_id,
      status: item.status,
      last_seen_at: item.status === "ONLINE" ? null : item.last_seen_at,
      updated_at: snapshot.server_time,
      revision: item.revision ?? existing?.revision ?? null,
      generation: itemGen ?? existing?.generation ?? null,
    };
  }

  // Snapshot에 포함되지 않았지만 직전에 실시간 이벤트를 수신한 사용자 유지
  for (const [rawId, entry] of Object.entries(current)) {
    const uid = Number(rawId);
    if (!(uid in next)) {
      const lastSocketMs = socketEventTimestamps.get(uid) ?? 0;
      if (lastSocketMs > snapshotMs) {
        next[uid] = entry;
      }
    }
  }

  return next;
}

/**
 * 실시간 presence:updated 이벤트를 적용한다.
 * - 중복 동일 상태 무시
 * - 분산 환경의 revision 및 updated_at 기반으로 지연/역순 이벤트에 의한 상태 역행 방지
 *   (단, Redis 재시작으로 revision이 초기화된 경우 더 최신 updated_at 이벤트는 수용)
 */
export function applyPresenceUpdatedEvent(
  current: Record<number, UserPresence>,
  event: PresenceUpdatedEvent,
  socketEventTimestamps: Map<number, number>
): Record<number, UserPresence> {
  const eventMs =
    parseIsoMs(event.updated_at) ||
    parseIsoMs(event.last_seen_at) ||
    Date.now();
  const existing = current[event.user_id];
  const prevEventMs = Math.max(
    socketEventTimestamps.get(event.user_id) ?? 0,
    parseIsoMs(existing?.updated_at)
  );

  // Redis generation(세대) 구분: 이전 세대의 지연 이벤트는 무조건 무시하고,
  // 새 세대(Redis 재시작 이후) 이벤트는 revision이 1로 초기화되었더라도 수용한다.
  if (existing?.generation != null && event.generation != null) {
    if (event.generation < existing.generation) {
      return current;
    }
    if (event.generation === existing.generation) {
      if (
        existing.revision != null &&
        event.revision != null &&
        event.revision < existing.revision
      ) {
        return current;
      }
      if (
        prevEventMs > 0 &&
        eventMs < prevEventMs &&
        !(
          existing.revision != null &&
          event.revision != null &&
          event.revision > existing.revision
        )
      ) {
        return current;
      }
    }
  } else {
    // generation이 없는 경우(InMemory 모드 또는 구버전 payload): revision + updated_at 기반 방어
    if (
      existing?.revision != null &&
      event.revision != null &&
      event.revision < existing.revision &&
      eventMs <= prevEventMs
    ) {
      return current;
    }

    if (
      prevEventMs > 0 &&
      eventMs < prevEventMs &&
      !(
        existing?.revision != null &&
        event.revision != null &&
        event.revision > existing.revision
      )
    ) {
      return current;
    }
  }

  const normalizedLastSeen =
    event.status === "ONLINE" ? null : event.last_seen_at;

  if (
    existing &&
    existing.status === event.status &&
    existing.last_seen_at === normalizedLastSeen &&
    (event.revision == null || existing.revision === event.revision) &&
    (event.generation == null || existing.generation === event.generation)
  ) {
    if (eventMs > prevEventMs) {
      socketEventTimestamps.set(event.user_id, eventMs);
    }
    return current;
  }

  socketEventTimestamps.set(event.user_id, Math.max(eventMs, prevEventMs));

  return {
    ...current,
    [event.user_id]: {
      user_id: event.user_id,
      status: event.status,
      last_seen_at: normalizedLastSeen,
      updated_at: event.updated_at ?? event.last_seen_at ?? null,
      revision: event.revision ?? existing?.revision ?? null,
      generation: event.generation ?? existing?.generation ?? null,
    },
  };
}

export function formatExactDateTime(value: string | null): string | null {
  if (!value) {
    return null;
  }

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }

  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  const hours = String(date.getHours()).padStart(2, "0");
  const minutes = String(date.getMinutes()).padStart(2, "0");
  const seconds = String(date.getSeconds()).padStart(2, "0");
  return `${year}-${month}-${day} ${hours}:${minutes}:${seconds}`;
}

export function formatLastSeen(lastSeenAt: string | null): string {
  if (!lastSeenAt) {
    return "접속 기록 없음";
  }

  const date = new Date(lastSeenAt);
  if (Number.isNaN(date.getTime())) {
    return lastSeenAt;
  }

  const diffMs = Date.now() - date.getTime();
  if (diffMs >= 0 && diffMs < 60_000) {
    return "방금 전";
  }
  if (diffMs >= 60_000 && diffMs < 3_600_000) {
    const minutes = Math.floor(diffMs / 60_000);
    return `${minutes}분 전`;
  }
  if (diffMs >= 3_600_000 && diffMs < 86_400_000) {
    const hours = Math.floor(diffMs / 3_600_000);
    return `${hours}시간 전`;
  }

  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  const hours = String(date.getHours()).padStart(2, "0");
  const minutes = String(date.getMinutes()).padStart(2, "0");
  return `${year}-${month}-${day} ${hours}:${minutes}`;
}

export function formatPresenceActivityText(
  status: PresenceStatus,
  lastSeenAt: string | null
): string {
  if (status === "ONLINE") {
    return "현재 접속 중";
  }
  if (status === "UNKNOWN") {
    return "접속 상태 확인 불가";
  }
  return formatLastSeen(lastSeenAt);
}

export function getPresenceLabel(status: PresenceStatus): string {
  if (status === "ONLINE") {
    return "온라인";
  }
  if (status === "OFFLINE") {
    return "오프라인";
  }
  return "상태 확인 불가";
}

export function getPresenceAriaLabel(
  status: PresenceStatus,
  lastSeenAt?: string | null
): string {
  if (status === "ONLINE") {
    return "온라인 · 현재 접속 중";
  }
  if (status === "OFFLINE") {
    const relative = formatLastSeen(lastSeenAt ?? null);
    const exact = formatExactDateTime(lastSeenAt ?? null);
    if (exact && exact !== relative) {
      return `오프라인 · 마지막 접속 ${relative} (${exact})`;
    }
    return `오프라인 · 마지막 접속 ${relative}`;
  }
  return "접속 상태 확인 불가";
}
