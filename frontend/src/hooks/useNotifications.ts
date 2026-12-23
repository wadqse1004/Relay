import axios from "axios";
import { useCallback, useEffect, useState } from "react";

import {
  getNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from "../api/notification";
import {
  connectNotificationSocket,
  onNotification,
} from "../api/socket";
import type { NotificationItem } from "../types/notification";

// TODO: JWT CurrentUser 연동 전 임시 사용자 ID (기본값: 홍길동=3, LeavePage/IssuesPage와 동일)
const DEFAULT_TEMP_USER_ID = 3;
const TEMP_USER_STORAGE_KEY = "relay_temp_user_id";

export function getTemporaryCurrentUserId(): number {
  const stored = localStorage.getItem(TEMP_USER_STORAGE_KEY);
  if (stored && /^\d+$/.test(stored.trim())) {
    const parsed = Number(stored.trim());
    if (parsed > 0) {
      return parsed;
    }
  }
  return DEFAULT_TEMP_USER_ID;
}

export function prependUniqueNotification(
  existing: NotificationItem[],
  incoming: NotificationItem
): NotificationItem[] {
  if (existing.some((item) => item.id === incoming.id)) {
    return existing;
  }

  return [incoming, ...existing];
}

export function mergeRestNotifications(
  existing: NotificationItem[],
  fetched: NotificationItem[]
): NotificationItem[] {
  const byId = new Map<number, NotificationItem>();

  for (const item of fetched) {
    byId.set(item.id, item);
  }

  for (const item of existing) {
    if (!byId.has(item.id)) {
      byId.set(item.id, item);
    }
  }

  return Array.from(byId.values()).sort((a, b) => {
    const timeDiff =
      new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
    if (!Number.isNaN(timeDiff) && timeDiff !== 0) {
      return timeDiff;
    }
    return b.id - a.id;
  });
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

export function useNotifications(recipientId: number) {
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState("");
  const [isMarkingAll, setIsMarkingAll] = useState(false);

  const unreadCount = notifications.filter((item) => !item.is_read).length;

  const refresh = useCallback(async () => {
    try {
      const fetched = await getNotifications({
        recipient_id: recipientId,
        limit: 30,
      });

      setNotifications((prev) => mergeRestNotifications(prev, fetched));
      setErrorMessage("");
    } catch (error) {
      setErrorMessage(
        extractErrorMessage(error, "알림 목록을 불러오지 못했습니다.")
      );
    } finally {
      setIsLoading(false);
    }
  }, [recipientId]);

  useEffect(() => {
    let cancelled = false;

    const handleIncomingNotification = (incoming: NotificationItem) => {
      if (incoming.recipient_id !== recipientId) {
        return;
      }

      setNotifications((prev) => prependUniqueNotification(prev, incoming));
    };

    const unsubscribe = onNotification(handleIncomingNotification);
    connectNotificationSocket(recipientId);

    const loadInitial = async () => {
      try {
        const fetched = await getNotifications({
          recipient_id: recipientId,
          limit: 30,
        });

        if (!cancelled) {
          setNotifications((prev) => mergeRestNotifications(prev, fetched));
          setErrorMessage("");
        }
      } catch (error) {
        if (!cancelled) {
          setErrorMessage(
            extractErrorMessage(error, "알림 목록을 불러오지 못했습니다.")
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    };

    void loadInitial();

    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, [recipientId]);

  const markAsRead = useCallback(
    async (notification: NotificationItem): Promise<boolean> => {
      if (notification.is_read) {
        return true;
      }

      try {
        const result = await markNotificationRead(
          notification.id,
          recipientId
        );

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
        setErrorMessage("");
        return true;
      } catch (error) {
        setErrorMessage(
          extractErrorMessage(error, "알림 읽음 처리에 실패했습니다.")
        );
        return false;
      }
    },
    [recipientId]
  );

  const markAllAsRead = useCallback(async (): Promise<boolean> => {
    if (unreadCount === 0 || isMarkingAll) {
      return true;
    }

    setIsMarkingAll(true);

    try {
      const result = await markAllNotificationsRead(recipientId);

      setNotifications((prev) =>
        prev.map((item) =>
          item.is_read
            ? item
            : {
                ...item,
                is_read: true,
                read_at: result.read_at,
              }
        )
      );
      setErrorMessage("");
      return true;
    } catch (error) {
      setErrorMessage(
        extractErrorMessage(error, "전체 알림 읽음 처리에 실패했습니다.")
      );
      return false;
    } finally {
      setIsMarkingAll(false);
    }
  }, [recipientId, unreadCount, isMarkingAll]);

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
