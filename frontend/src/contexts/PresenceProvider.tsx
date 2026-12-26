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
  onPresenceUpdated,
  onSocketReconnect,
  onSocketStatusChange,
} from "../api/socket";
import { useAuth } from "../hooks/useAuth";
import type {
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
    } catch {
      if (
        epoch !== epochRef.current ||
        activeUserIdRef.current !== targetUserId
      ) {
        return;
      }
      // REST 조회 실패 시 임의로 모두 OFFLINE 처리하지 않고 UNKNOWN 상태 유지
      setLoadedForUserId(targetUserId);
      setHasSnapshot(false);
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

      // 본인 소켓이 최초 연결되면 REST Snapshot 응답 전에도 즉시 ONLINE 상태 반영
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
    const unsubscribeReconnect = onSocketReconnect(handleReconnect);
    const unsubscribeStatus = onSocketStatusChange(handleStatusChange);

    void fetchSnapshot();

    return () => {
      epochRef.current += 1;
      activeUserIdRef.current = null;
      socketEventTsRef.current.clear();
      unsubscribePresence();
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

  // REST Snapshot 성공 또는 Socket 연결이 유지 중인 경우에만 확정 상태 제공
  // 둘 다 불가한 경우에는 임의 OFFLINE 대신 UNKNOWN 반환
  const isAvailable =
    !isStaleUser && (hasSnapshot || socketStatus === "connected");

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

      // 본인 소켓이 끊겨 재연결 중이라면 실시간 상태를 확신할 수 없으므로 UNKNOWN 표시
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
