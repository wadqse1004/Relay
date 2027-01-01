import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "../hooks/useAuth";
import { useNotifications } from "../hooks/useNotifications";
import { useNotificationSound } from "../hooks/useNotificationSound";
import type { NotificationItem } from "../types/notification";
import type {
  NotificationSettings,
  NotificationToastEntry,
} from "../types/notificationUx";
import {
  getNotificationTargetPath,
  isRealtimeAlertNotification,
} from "../utils/notificationNavigation";
import {
  DEFAULT_NOTIFICATION_SETTINGS,
  loadNotificationSettings,
  resetNotificationSettings,
  saveNotificationSettings,
  subscribeNotificationSettingsSync,
} from "../utils/notificationSettings";
import { NotificationTabCoordinator } from "../utils/notificationTabCoordinator";
import { NotificationContext } from "./NotificationContext";

export const MAX_VISIBLE_TOASTS = 3;
export const MAX_QUEUED_TOASTS = 10;
export const TOAST_EXIT_ANIMATION_MS = 220;
const MAX_SEEN_TOAST_IDS = 500;

type ToastTimerRecord = {
  dismissTimer: ReturnType<typeof setTimeout> | null;
  exitTimer: ReturnType<typeof setTimeout> | null;
  startedAt: number;
  remainingMs: number;
  isPaused: boolean;
  isExiting: boolean;
};

type NotificationProviderProps = {
  children: ReactNode;
  coordinator?: NotificationTabCoordinator | null;
};

export default function NotificationProvider({
  children,
  coordinator: injectedCoordinator,
}: NotificationProviderProps) {
  const navigate = useNavigate();
  const { user, accessToken } = useAuth();
  const userId = user?.id ?? null;

  const [settings, setSettings] = useState<NotificationSettings>(() =>
    userId !== null
      ? loadNotificationSettings(userId)
      : { ...DEFAULT_NOTIFICATION_SETTINGS }
  );
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);
  const [toasts, setToasts] = useState<NotificationToastEntry[]>([]);

  const settingsRef = useRef<NotificationSettings>(settings);
  const activeUserIdRef = useRef<number | null>(userId);
  const coordinatorRef = useRef<NotificationTabCoordinator | null>(null);
  const queuedToastsRef = useRef<NotificationToastEntry[]>([]);
  const visibleToastsRef = useRef<NotificationToastEntry[]>([]);
  const timersRef = useRef<Map<number, ToastTimerRecord>>(new Map());
  const seenToastIdsRef = useRef<Set<number>>(new Set());
  const isMountedRef = useRef(true);

  const {
    autoplayNotice,
    clearAutoplayNotice,
    playForNotification,
    previewSound,
    resetSoundState,
  } = useNotificationSound();

  useEffect(() => {
    settingsRef.current = settings;
  }, [settings]);

  useEffect(() => {
    activeUserIdRef.current = userId;
  }, [userId]);

  useEffect(() => {
    visibleToastsRef.current = toasts;
  }, [toasts]);

  const clearTimerForToast = useCallback((notificationId: number) => {
    const rec = timersRef.current.get(notificationId);
    if (!rec) {
      return;
    }
    if (rec.dismissTimer !== null) {
      clearTimeout(rec.dismissTimer);
    }
    if (rec.exitTimer !== null) {
      clearTimeout(rec.exitTimer);
    }
    timersRef.current.delete(notificationId);
  }, []);

  const clearAllToastsAndTimers = useCallback(() => {
    for (const rec of timersRef.current.values()) {
      if (rec.dismissTimer !== null) {
        clearTimeout(rec.dismissTimer);
      }
      if (rec.exitTimer !== null) {
        clearTimeout(rec.exitTimer);
      }
    }
    timersRef.current.clear();
    queuedToastsRef.current = [];
    visibleToastsRef.current = [];
    seenToastIdsRef.current.clear();
  }, []);

  const scheduleToastDismissRef = useRef<
    (notificationId: number, delayMs: number) => void
  >(() => undefined);

  const removeToastImmediately = useCallback(
    (notificationId: number) => {
      clearTimerForToast(notificationId);
      const remaining = visibleToastsRef.current.filter(
        (entry) => entry.notification.id !== notificationId
      );

      let nextVisible = remaining;
      if (
        remaining.length < MAX_VISIBLE_TOASTS &&
        queuedToastsRef.current.length > 0
      ) {
        const nextEntry = queuedToastsRef.current.shift()!;
        nextVisible = [...remaining, nextEntry];
        scheduleToastDismissRef.current(
          nextEntry.notification.id,
          nextEntry.remainingMs
        );
      }

      visibleToastsRef.current = nextVisible;
      setToasts(nextVisible);
    },
    [clearTimerForToast]
  );

  const beginToastExit = useCallback(
    (notificationId: number) => {
      const existing = timersRef.current.get(notificationId);
      if (existing?.isExiting) {
        return;
      }

      if (existing?.dismissTimer !== null && existing?.dismissTimer !== undefined) {
        clearTimeout(existing.dismissTimer);
      }

      const exitTimer = setTimeout(() => {
        if (!isMountedRef.current) {
          return;
        }
        removeToastImmediately(notificationId);
      }, TOAST_EXIT_ANIMATION_MS);

      timersRef.current.set(notificationId, {
        dismissTimer: null,
        exitTimer,
        startedAt: Date.now(),
        remainingMs: 0,
        isPaused: false,
        isExiting: true,
      });

      const nextVisible = visibleToastsRef.current.map((entry) =>
        entry.notification.id === notificationId
          ? { ...entry, isExiting: true, isPaused: false }
          : entry
      );
      visibleToastsRef.current = nextVisible;
      setToasts(nextVisible);
    },
    [removeToastImmediately]
  );

  const scheduleToastDismiss = useCallback(
    (notificationId: number, delayMs: number) => {
      clearTimerForToast(notificationId);
      const safeDelay = Math.max(250, delayMs);
      const dismissTimer = setTimeout(() => {
        if (!isMountedRef.current) {
          return;
        }
        beginToastExit(notificationId);
      }, safeDelay);

      timersRef.current.set(notificationId, {
        dismissTimer,
        exitTimer: null,
        startedAt: Date.now(),
        remainingMs: safeDelay,
        isPaused: false,
        isExiting: false,
      });
    },
    [beginToastExit, clearTimerForToast]
  );

  useEffect(() => {
    scheduleToastDismissRef.current = scheduleToastDismiss;
  }, [scheduleToastDismiss]);

  const enqueueToast = useCallback(
    (notification: NotificationItem, durationMs: number) => {
      if (seenToastIdsRef.current.has(notification.id)) {
        return;
      }

      seenToastIdsRef.current.add(notification.id);
      while (seenToastIdsRef.current.size > MAX_SEEN_TOAST_IDS) {
        const oldest = seenToastIdsRef.current.values().next().value;
        if (oldest === undefined) {
          break;
        }
        seenToastIdsRef.current.delete(oldest);
      }

      const entry: NotificationToastEntry = {
        notification,
        durationMs,
        remainingMs: durationMs,
        isPaused: false,
        isExiting: false,
      };

      const activeVisible = visibleToastsRef.current.filter(
        (item) => !item.isExiting
      );

      if (activeVisible.length < MAX_VISIBLE_TOASTS) {
        const nextVisible = [...visibleToastsRef.current, entry];
        visibleToastsRef.current = nextVisible;
        setToasts(nextVisible);
        scheduleToastDismiss(notification.id, durationMs);
        return;
      }

      if (
        queuedToastsRef.current.some(
          (queued) => queued.notification.id === notification.id
        )
      ) {
        return;
      }

      // Bounded queue: drop oldest queued Toast if queue is full so newer alerts stay responsive.
      while (queuedToastsRef.current.length >= MAX_QUEUED_TOASTS) {
        queuedToastsRef.current.shift();
      }
      queuedToastsRef.current.push(entry);
    },
    [scheduleToastDismiss]
  );

  const dismissToast = useCallback(
    (notificationId: number) => {
      beginToastExit(notificationId);
    },
    [beginToastExit]
  );

  const pauseToast = useCallback((notificationId: number) => {
    const rec = timersRef.current.get(notificationId);
    if (!rec || rec.isPaused || rec.isExiting) {
      return;
    }

    if (rec.dismissTimer !== null) {
      clearTimeout(rec.dismissTimer);
    }

    const elapsed = Date.now() - rec.startedAt;
    const remainingMs = Math.max(250, rec.remainingMs - elapsed);

    timersRef.current.set(notificationId, {
      ...rec,
      dismissTimer: null,
      remainingMs,
      isPaused: true,
    });

    setToasts((prev) =>
      prev.map((entry) =>
        entry.notification.id === notificationId
          ? { ...entry, isPaused: true, remainingMs }
          : entry
      )
    );
  }, []);

  const resumeToast = useCallback(
    (notificationId: number) => {
      const rec = timersRef.current.get(notificationId);
      if (!rec || !rec.isPaused || rec.isExiting) {
        return;
      }

      scheduleToastDismiss(notificationId, rec.remainingMs);

      setToasts((prev) =>
        prev.map((entry) =>
          entry.notification.id === notificationId
            ? { ...entry, isPaused: false }
            : entry
        )
      );
    },
    [scheduleToastDismiss]
  );

  useEffect(() => {
    isMountedRef.current = true;
    if (userId === null) {
      coordinatorRef.current = null;
      return () => {
        isMountedRef.current = false;
        clearAllToastsAndTimers();
        resetSoundState();
      };
    }

    const coord =
      injectedCoordinator !== undefined
        ? injectedCoordinator
        : new NotificationTabCoordinator(userId);
    coordinatorRef.current = coord;

    const unsubscribeSettings = subscribeNotificationSettingsSync(
      userId,
      (synced) => {
        if (!isMountedRef.current || activeUserIdRef.current !== userId) {
          return;
        }
        setSettings(synced);
      }
    );

    return () => {
      isMountedRef.current = false;
      unsubscribeSettings();
      if (injectedCoordinator === undefined && coord) {
        coord.dispose();
      }
      coordinatorRef.current = null;
      clearAllToastsAndTimers();
      resetSoundState();
    };
  }, [userId, injectedCoordinator, clearAllToastsAndTimers, resetSoundState]);

  const handleRealtimeNotification = useCallback(
    (incoming: NotificationItem) => {
      if (
        !isMountedRef.current ||
        activeUserIdRef.current === null ||
        incoming.recipient_id !== activeUserIdRef.current ||
        incoming.sender_id === activeUserIdRef.current ||
        incoming.is_read ||
        !isRealtimeAlertNotification(incoming)
      ) {
        return;
      }

      const expectedUserId = activeUserIdRef.current;
      const coord = coordinatorRef.current;

      const deliver = () => {
        if (
          !isMountedRef.current ||
          activeUserIdRef.current !== expectedUserId
        ) {
          return;
        }

        const currentSettings = settingsRef.current;
        if (currentSettings.soundEnabled) {
          void playForNotification(incoming.id, currentSettings);
        }

        if (currentSettings.toastEnabled) {
          enqueueToast(incoming, currentSettings.toastDurationSeconds * 1000);
        }
      };

      if (!coord) {
        deliver();
        return;
      }

      void coord
        .claimNotification(incoming.id)
        .then((claimed) => {
          if (claimed) {
            deliver();
          }
        })
        .catch(() => {
          // Coordination failure must never break core notifications
        });
    },
    [enqueueToast, playForNotification]
  );

  const notificationState = useNotifications(userId, accessToken, {
    onRealtimeNotification: handleRealtimeNotification,
  });

  const { markAsRead } = notificationState;

  const clickToast = useCallback(
    async (notification: NotificationItem): Promise<void> => {
      removeToastImmediately(notification.id);

      if (!notification.is_read) {
        const ok = await markAsRead(notification);
        if (!ok) {
          return;
        }
      }

      const targetPath = getNotificationTargetPath(notification);
      if (targetPath) {
        navigate(targetPath);
      }
    },
    [markAsRead, navigate, removeToastImmediately]
  );

  const updateSettings = useCallback(
    (patch: Partial<NotificationSettings>) => {
      if (userId === null) {
        return;
      }
      setSettings((prev) => saveNotificationSettings(userId, { ...prev, ...patch }));
    },
    [userId]
  );

  const resetSettings = useCallback(() => {
    if (userId === null) {
      return;
    }
    const next = resetNotificationSettings(userId);
    setSettings(next);
    clearAutoplayNotice();
  }, [userId, clearAutoplayNotice]);

  const openSettings = useCallback(() => {
    clearAutoplayNotice();
    setIsSettingsOpen(true);
  }, [clearAutoplayNotice]);

  const closeSettings = useCallback(() => {
    setIsSettingsOpen(false);
  }, []);

  const value = useMemo(
    () => ({
      ...notificationState,
      settings,
      updateSettings,
      resetSettings,
      isSettingsOpen,
      openSettings,
      closeSettings,
      previewSound,
      autoplayNotice,
      clearAutoplayNotice,
      toasts,
      dismissToast,
      pauseToast,
      resumeToast,
      clickToast,
    }),
    [
      notificationState,
      settings,
      updateSettings,
      resetSettings,
      isSettingsOpen,
      openSettings,
      closeSettings,
      previewSound,
      autoplayNotice,
      clearAutoplayNotice,
      toasts,
      dismissToast,
      pauseToast,
      resumeToast,
      clickToast,
    ]
  );

  return (
    <NotificationContext.Provider value={value}>
      {children}
    </NotificationContext.Provider>
  );
}
