import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { getPresenceSnapshot } from "../api/presence";
import {
  connectSharedSocket,
  getSocketConnectionStatus,
  onPresenceStatusNotice,
  onPresenceUpdated,
  onSocketReconnect,
  onSocketStatusChange,
} from "../api/socket";
import { useAuth } from "../hooks/useAuth";
import type {
  PresenceStatusNoticeEvent,
  PresenceUpdatedEvent,
  UserPresence,
} from "../types/presence";
import {
  applyPresenceUpdatedEvent,
  mergePresenceSnapshot,
} from "../utils/presenceState";
import { PresenceContext } from "./PresenceContext";

type PresenceProviderProps = {
  children: ReactNode;
};

export default function PresenceProvider({ children }: PresenceProviderProps) {
  const { user, accessToken } = useAuth();
  const currentUserId = user?.id ?? null;

  const [loadedForUserId, setLoadedForUserId] = useState<number | null>(null);
  const [presenceMap, setPresenceMap] = useState<Record<number, UserPresence>>(
    {}
  );
  const [hasSnapshot, setHasSnapshot] = useState(false);
  const [isDegraded, setIsDegraded] = useState(false);
  const [socketStatus, setSocketStatus] = useState(() =>
    getSocketConnectionStatus()
  );

  const epochRef = useRef(0);
  const activeUserIdRef = useRef<number | null>(null);
  const socketEventTsRef = useRef<Map<number, number>>(new Map());

  const fetchSnapshot = useCallback(async () => {
    const targetUserId = activeUserIdRef.current;
    if (targetUserId === null) {
      return;
    }

    const epoch = epochRef.current;
    try {
      const snapshot = await getPresenceSnapshot();
      if (
        epoch !== epochRef.current ||
        activeUserIdRef.current !== targetUserId
      ) {
        return;
      }

      setPresenceMap((prev) =>
        mergePresenceSnapshot(prev, snapshot, socketEventTsRef.current)
      );
      setLoadedForUserId(targetUserId);
      setHasSnapshot(true);
      setIsDegraded(false);
    } catch {
      if (
        epoch !== epochRef.current ||
        activeUserIdRef.current !== targetUserId
      ) {
        return;
      }
      // Redis 장애(503) 또는 조회 실패 시 Socket이 살아 있더라도 임의 OFFLINE 대신 UNKNOWN 표시
      setLoadedForUserId(targetUserId);
      setHasSnapshot(false);
      setIsDegraded(true);
    }
  }, []);

  useEffect(() => {
    epochRef.current += 1;
    activeUserIdRef.current = currentUserId;
    socketEventTsRef.current = new Map();

    if (currentUserId === null || !accessToken) {
      return;
    }

    const epoch = epochRef.current;
    const targetUserId = currentUserId;

    connectSharedSocket(targetUserId, accessToken);

    const handlePresenceUpdated = (event: PresenceUpdatedEvent) => {
      if (
        epoch !== epochRef.current ||
        activeUserIdRef.current !== targetUserId
      ) {
        return;
      }

      setPresenceMap((prev) =>
        applyPresenceUpdatedEvent(prev, event, socketEventTsRef.current)
      );
    };

    const handlePresenceStatusNotice = (notice: PresenceStatusNoticeEvent) => {
      if (
        epoch !== epochRef.current ||
        activeUserIdRef.current !== targetUserId
      ) {
        return;
      }

      if (!notice.available) {
        // Redis 장애 통지: Socket 연결이 살아 있어도 Presence를 UNKNOWN으로 격하
        setIsDegraded(true);
        setHasSnapshot(false);
      } else {
        // Redis 복구 통지: 이전 이벤트 타임스탬프를 초기화하고 서버 Snapshot 재동기화
        socketEventTsRef.current.clear();
        void fetchSnapshot();
      }
    };

    const handleReconnect = () => {
      if (
        epoch !== epochRef.current ||
        activeUserIdRef.current !== targetUserId
      ) {
        return;
      }
      void fetchSnapshot();
    };

    const handleStatusChange = (
      nextStatus: ReturnType<typeof getSocketConnectionStatus>
    ) => {
      if (
        epoch !== epochRef.current ||
        activeUserIdRef.current !== targetUserId
      ) {
        return;
      }
      setSocketStatus(nextStatus);

      // 본인 소켓이 정상 연결되었고 Presence 백엔드가 정상일 때 즉시 ONLINE 반영
      if (nextStatus === "connected") {
        setPresenceMap((prev) =>
          applyPresenceUpdatedEvent(
            prev,
            {
              user_id: targetUserId,
              status: "ONLINE",
              last_seen_at: null,
              updated_at: new Date().toISOString(),
            },
            socketEventTsRef.current
          )
        );
      }
    };

    const unsubscribePresence = onPresenceUpdated(handlePresenceUpdated);
    const unsubscribeNotice = onPresenceStatusNotice(
      handlePresenceStatusNotice
    );
    const unsubscribeReconnect = onSocketReconnect(handleReconnect);
    const unsubscribeStatus = onSocketStatusChange(handleStatusChange);

    void fetchSnapshot();

    return () => {
      epochRef.current += 1;
      activeUserIdRef.current = null;
      socketEventTsRef.current.clear();
      unsubscribePresence();
      unsubscribeNotice();
      unsubscribeReconnect();
      unsubscribeStatus();
    };
  }, [currentUserId, accessToken, fetchSnapshot]);

  const isStaleUser =
    currentUserId === null ||
    !accessToken ||
    loadedForUserId !== currentUserId;

  const effectiveMap = useMemo(
    () => (isStaleUser ? {} : presenceMap),
    [isStaleUser, presenceMap]
  );

  // Redis 장애(isDegraded) 시 Socket 연결 여부와 무관하게 Presence 비가용(UNKNOWN) 처리
  const isAvailable =
    !isStaleUser &&
    !isDegraded &&
    (hasSnapshot || socketStatus === "connected");

  const getUserPresence = useCallback(
    (userId: number): UserPresence => {
      if (!isAvailable) {
        return {
          user_id: userId,
          status: "UNKNOWN",
          last_seen_at: null,
        };
      }

      const found = effectiveMap[userId];
      if (!found) {
        if (userId === currentUserId && socketStatus === "connected") {
          return {
            user_id: userId,
            status: "ONLINE",
            last_seen_at: null,
          };
        }
        return {
          user_id: userId,
          status: "UNKNOWN",
          last_seen_at: null,
        };
      }

      if (
        socketStatus === "reconnecting" ||
        (socketStatus === "disconnected" && !hasSnapshot)
      ) {
        return {
          user_id: userId,
          status: "UNKNOWN",
          last_seen_at: found.last_seen_at,
        };
      }

      return found;
    },
    [isAvailable, effectiveMap, currentUserId, socketStatus, hasSnapshot]
  );

  const value = useMemo(
    () => ({
      presenceByUserId: effectiveMap,
      isAvailable,
      getUserPresence,
      refreshPresence: fetchSnapshot,
    }),
    [effectiveMap, isAvailable, getUserPresence, fetchSnapshot]
  );

  return (
    <PresenceContext.Provider value={value}>
      {children}
    </PresenceContext.Provider>
  );
}
