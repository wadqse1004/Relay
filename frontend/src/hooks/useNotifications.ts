import axios from "axios";
import { useCallback, useEffect, useRef, useState } from "react";

import {
  getNotifications,
  getUnreadNotificationCount,
  markAllNotificationsRead,
  markNotificationRead,
} from "../api/notification";
import {
  connectNotificationSocket,
  disconnectNotificationSocket,
  onNotification,
  onRealtimeRecovered,
  onSocketReconnect,
} from "../api/socket";
import type { NotificationItem } from "../types/notification";

const NOTIFICATION_PAGE_LIMIT = 30;
const MAX_KNOWN_NOTIFICATION_IDS = 500;

export type UseNotificationsOptions = {
  onRealtimeNotification?: (notification: NotificationItem) => void;
};

function rememberBoundedId(set: Set<number>, id: number): void {
  set.add(id);
  while (set.size > MAX_KNOWN_NOTIFICATION_IDS) {
    const oldest = set.values().next().value;
    if (oldest === undefined) {
      break;
    }
    set.delete(oldest);
  }
}

function sortNotificationsDesc(items: NotificationItem[]): NotificationItem[] {
  return [...items].sort((a, b) => {
    const timeDiff =
      new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
    if (!Number.isNaN(timeDiff) && timeDiff !== 0) {
      return timeDiff;
    }
    return b.id - a.id;
  });
}

export function prependUniqueNotification(
  existing: NotificationItem[],
  incoming: NotificationItem
): NotificationItem[] {
  if (existing.some((item) => item.id === incoming.id)) {
    return existing;
  }

  return sortNotificationsDesc([incoming, ...existing]);
}

export function mergeRestNotifications(
  existing: NotificationItem[],
  fetched: NotificationItem[],
  preserveSocketIds: ReadonlySet<number> = new Set()
): NotificationItem[] {
  const byId = new Map<number, NotificationItem>();

  for (const item of fetched) {
    byId.set(item.id, item);
  }

  for (const item of existing) {
    if (preserveSocketIds.has(item.id) && !byId.has(item.id)) {
      byId.set(item.id, item);
    }
  }

  return sortNotificationsDesc(Array.from(byId.values()));
}

function extractErrorMessage(
  error: unknown,
  fallbackMessage: string
): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === "string" && detail.trim().length > 0) {
      return detail;
    }
  }

  return fallbackMessage;
}

export function useNotifications(
  recipientId: number | null,
  accessToken: string | null,
  options?: UseNotificationsOptions
) {
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [isLoading, setIsLoading] = useState(
    Boolean(recipientId && accessToken)
  );
  const [errorMessage, setErrorMessage] = useState("");
  const [isMarkingAll, setIsMarkingAll] = useState(false);

  const requestEpochRef = useRef(0);
  const activeUserIdRef = useRef<number | null>(recipientId);
  const socketEventSeqRef = useRef(0);
  const mutationSeqRef = useRef(0);
  const knownNotificationIdsRef = useRef<Set<number>>(new Set());
  const inFlightSocketIdsRef = useRef<Set<number>>(new Set());
  const onRealtimeNotificationRef = useRef<
    ((notification: NotificationItem) => void) | undefined
  >(options?.onRealtimeNotification);

  useEffect(() => {
    onRealtimeNotificationRef.current = options?.onRealtimeNotification;
  }, [options?.onRealtimeNotification]);

  const syncFromServer = useCallback(
    async (allowFollowUp = true): Promise<void> => {
      if (recipientId === null || !accessToken) {
        return;
      }

      const maxAttempts = allowFollowUp ? 2 : 1;

      for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
        const epoch = requestEpochRef.current;
        const startSocketSeq = socketEventSeqRef.current;
        const startMutationSeq = mutationSeqRef.current;

        try {
          const [fetched, unreadResult] = await Promise.all([
            getNotifications({ limit: NOTIFICATION_PAGE_LIMIT }),
            getUnreadNotificationCount(),
          ]);

          if (
            epoch !== requestEpochRef.current ||
            activeUserIdRef.current !== recipientId
          ) {
            return;
          }

          // 초기 REST 조회 중 읽음/전체읽음 mutation이 먼저 완료된 경우
          // 오래된 REST 응답으로 읽음 상태를 덮어쓰지 않고 최신 DB 상태를 재조회한다.
          if (mutationSeqRef.current > startMutationSeq) {
            continue;
          }

          const socketArrivedDuringFetch =
            socketEventSeqRef.current > startSocketSeq;

          setNotifications((prev) => {
            const merged = mergeRestNotifications(
              prev,
              fetched,
              socketArrivedDuringFetch
                ? inFlightSocketIdsRef.current
                : new Set()
            );
            for (const item of merged) {
              rememberBoundedId(knownNotificationIdsRef.current, item.id);
            }
            return merged;
          });

          setUnreadCount(unreadResult.unread_count);
          setErrorMessage("");
          inFlightSocketIdsRef.current.clear();

          if (socketArrivedDuringFetch && attempt + 1 < maxAttempts) {
            continue;
          }

          return;
        } catch (error) {
          if (
            epoch !== requestEpochRef.current ||
            activeUserIdRef.current !== recipientId
          ) {
            return;
          }

          setErrorMessage(
            extractErrorMessage(error, "알림 목록을 불러오지 못했습니다.")
          );
          return;
        } finally {
          if (
            epoch === requestEpochRef.current &&
            activeUserIdRef.current === recipientId
          ) {
            setIsLoading(false);
          }
        }
      }
    },
    [recipientId, accessToken]
  );

  useEffect(() => {
    requestEpochRef.current += 1;
    activeUserIdRef.current = recipientId;
    knownNotificationIdsRef.current = new Set();
    inFlightSocketIdsRef.current = new Set();

    if (recipientId === null || !accessToken) {
      disconnectNotificationSocket();
      return;
    }

    const epoch = requestEpochRef.current;

    const handleIncomingNotification = (incoming: NotificationItem) => {
      if (
        epoch !== requestEpochRef.current ||
        incoming.recipient_id !== activeUserIdRef.current
      ) {
        return;
      }

      if (knownNotificationIdsRef.current.has(incoming.id)) {
        return;
      }

      rememberBoundedId(knownNotificationIdsRef.current, incoming.id);
      inFlightSocketIdsRef.current.add(incoming.id);
      socketEventSeqRef.current += 1;

      setNotifications((prev) => prependUniqueNotification(prev, incoming));

      if (!incoming.is_read) {
        setUnreadCount((prev) => prev + 1);
      }

      if (
        !incoming.is_read &&
        incoming.sender_id !== activeUserIdRef.current &&
        onRealtimeNotificationRef.current
      ) {
        try {
          onRealtimeNotificationRef.current(incoming);
        } catch {
          // Real-time UX side effects (sound/Toast) must not affect core state
        }
      }
    };

    const handleReconnect = () => {
      if (
        epoch !== requestEpochRef.current ||
        activeUserIdRef.current !== recipientId
      ) {
        return;
      }

      void syncFromServer(true);
    };

    const unsubscribeNotification = onNotification(handleIncomingNotification);
    const unsubscribeReconnect = onSocketReconnect(handleReconnect);
    const unsubscribeRealtimeRecovered = onRealtimeRecovered(handleReconnect);

    connectNotificationSocket(recipientId, accessToken);
    void syncFromServer(true);

    return () => {
      requestEpochRef.current += 1;
      unsubscribeNotification();
      unsubscribeReconnect();
      unsubscribeRealtimeRecovered();
    };
  }, [recipientId, accessToken, syncFromServer]);

  const markAsRead = useCallback(
    async (notification: NotificationItem): Promise<boolean> => {
      if (recipientId === null || notification.is_read) {
        return true;
      }

      const epoch = requestEpochRef.current;
      mutationSeqRef.current += 1;

      try {
        const result = await markNotificationRead(notification.id);

        if (
          epoch !== requestEpochRef.current ||
          activeUserIdRef.current !== recipientId
        ) {
          return false;
        }

        setNotifications((prev) =>
          prev.map((item) =>
            item.id === notification.id
              ? {
                  ...item,
                  is_read: result.is_read,
                  read_at: result.read_at,
                }
              : item
          )
        );
        setUnreadCount((prev) => Math.max(0, prev - 1));
        setErrorMessage("");

        // DB 최종 정합성 확인 (멀티 브라우저에서 이미 읽은 경우 등 보정)
        try {
          const countRes = await getUnreadNotificationCount();
          if (
            epoch === requestEpochRef.current &&
            activeUserIdRef.current === recipientId
          ) {
            setUnreadCount(countRes.unread_count);
          }
        } catch {
          // 낙관적 차감값 유지
        }

        return true;
      } catch (error) {
        if (epoch === requestEpochRef.current) {
          setErrorMessage(
            extractErrorMessage(error, "알림 읽음 처리에 실패했습니다.")
          );
        }
        return false;
      }
    },
    [recipientId]
  );

  const markAllAsRead = useCallback(async (): Promise<boolean> => {
    if (recipientId === null || unreadCount === 0 || isMarkingAll) {
      return true;
    }

    const epoch = requestEpochRef.current;
    mutationSeqRef.current += 1;
    setIsMarkingAll(true);

    try {
      await markAllNotificationsRead();

      if (
        epoch !== requestEpochRef.current ||
        activeUserIdRef.current !== recipientId
      ) {
        return false;
      }

      // 전체 읽음 처리 도중 도착한 신규 알림을 잘못 읽음 처리하지 않도록 DB 기준으로 재동기화
      await syncFromServer(true);
      return true;
    } catch (error) {
      if (epoch === requestEpochRef.current) {
        setErrorMessage(
          extractErrorMessage(error, "전체 알림 읽음 처리에 실패했습니다.")
        );
      }
      return false;
    } finally {
      if (epoch === requestEpochRef.current) {
        setIsMarkingAll(false);
      }
    }
  }, [recipientId, unreadCount, isMarkingAll, syncFromServer]);

  const refresh = useCallback(async () => {
    await syncFromServer(true);
  }, [syncFromServer]);

  return {
    notifications,
    unreadCount,
    isLoading,
    errorMessage,
    isMarkingAll,
    refresh,
    markAsRead,
    markAllAsRead,
  };
}
