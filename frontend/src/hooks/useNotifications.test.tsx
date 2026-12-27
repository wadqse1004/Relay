import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { NotificationItem } from "../types/notification";
import {
  mergeRestNotifications,
  prependUniqueNotification,
  useNotifications,
} from "./useNotifications";

const mockGetNotifications = vi.fn();
const mockGetUnreadNotificationCount = vi.fn();
const mockMarkNotificationRead = vi.fn();
const mockMarkAllNotificationsRead = vi.fn();

let capturedNotificationListener: ((n: NotificationItem) => void) | null = null;
let capturedReconnectListener: (() => void) | null = null;
let capturedRealtimeRecoveredListener: (() => void) | null = null;
const mockConnectNotificationSocket = vi.fn();
const mockDisconnectNotificationSocket = vi.fn();

vi.mock("../api/notification", () => ({
  getNotifications: (...args: unknown[]) => mockGetNotifications(...args),
  getUnreadNotificationCount: (...args: unknown[]) =>
    mockGetUnreadNotificationCount(...args),
  markNotificationRead: (...args: unknown[]) => mockMarkNotificationRead(...args),
  markAllNotificationsRead: (...args: unknown[]) =>
    mockMarkAllNotificationsRead(...args),
}));

vi.mock("../api/socket", () => ({
  connectNotificationSocket: (...args: unknown[]) =>
    mockConnectNotificationSocket(...args),
  disconnectNotificationSocket: (...args: unknown[]) =>
    mockDisconnectNotificationSocket(...args),
  onNotification: (listener: (n: NotificationItem) => void) => {
    capturedNotificationListener = listener;
    return () => {
      if (capturedNotificationListener === listener) {
        capturedNotificationListener = null;
      }
    };
  },
  onSocketReconnect: (listener: () => void) => {
    capturedReconnectListener = listener;
    return () => {
      if (capturedReconnectListener === listener) {
        capturedReconnectListener = null;
      }
    };
  },
  onRealtimeRecovered: (listener: () => void) => {
    capturedRealtimeRecoveredListener = listener;
    return () => {
      if (capturedRealtimeRecoveredListener === listener) {
        capturedRealtimeRecoveredListener = null;
      }
    };
  },
}));

function makeNotif(
  id: number,
  overrides: Partial<NotificationItem> = {}
): NotificationItem {
  return {
    id,
    recipient_id: 2,
    sender_id: 3,
    notification_type: "ISSUE_MENTION",
    notification_type_name: "이슈 멘션",
    title: `알림 #${id}`,
    message: `메시지 #${id}`,
    entity_type: "ISSUE",
    entity_id: 10,
    is_read: false,
    read_at: null,
    created_at: new Date(2026, 11, 24, 10, 0, id).toISOString(),
    ...overrides,
  };
}

function createDeferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("useNotifications pure helpers", () => {
  it("dedupes incoming notification and sorts newest first", () => {
    const n1 = makeNotif(1);
    const n2 = makeNotif(2);

    const added = prependUniqueNotification([n1], n2);
    expect(added.map((n) => n.id)).toEqual([2, 1]);

    // Duplicate ID ignored
    const deduped = prependUniqueNotification(added, n2);
    expect(deduped).toHaveLength(2);
  });

  it("merges REST notifications with preserved in-flight socket IDs", () => {
    const oldItem = makeNotif(1, { is_read: false });
    const dbUpdatedOld = makeNotif(1, { is_read: true, read_at: "2026-12-24T12:00:00Z" });
    const inFlightSocketItem = makeNotif(99);

    const merged = mergeRestNotifications(
      [oldItem, inFlightSocketItem],
      [dbUpdatedOld],
      new Set([99])
    );

    expect(merged.map((n) => n.id)).toEqual([99, 1]);
    expect(merged.find((n) => n.id === 1)?.is_read).toBe(true);
  });
});

describe("useNotifications hook consistency and race conditions", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    capturedNotificationListener = null;
    capturedReconnectListener = null;
    capturedRealtimeRecoveredListener = null;
  });

  it("uses server unread_count accurately even beyond 30 items and dedupes duplicate socket events", async () => {
    mockGetNotifications.mockResolvedValue([makeNotif(105), makeNotif(104)]);
    mockGetUnreadNotificationCount.mockResolvedValue({ unread_count: 105 });

    const { result } = renderHook(() => useNotifications(2, "token-dev"));

    await waitFor(() => {
      expect(result.current.isLoading).toBe(false);
    });

    expect(result.current.notifications).toHaveLength(2);
    expect(result.current.unreadCount).toBe(105);

    const incoming = makeNotif(106);
    act(() => {
      capturedNotificationListener?.(incoming);
      // Duplicate emission of the exact same notification
      capturedNotificationListener?.(incoming);
    });

    expect(result.current.notifications.map((n) => n.id)).toEqual([106, 105, 104]);
    expect(result.current.unreadCount).toBe(106);
  });

  it("prevents stale initial REST response from overwriting read state after markAsRead", async () => {
    const initialDeferred = createDeferred<NotificationItem[]>();
    const initialUnreadDeferred = createDeferred<{ unread_count: number }>();

    mockGetNotifications
      .mockReturnValueOnce(initialDeferred.promise)
      .mockResolvedValueOnce([
        makeNotif(10, { is_read: true, read_at: "2026-12-24T11:00:00Z" }),
      ]);
    mockGetUnreadNotificationCount
      .mockReturnValueOnce(initialUnreadDeferred.promise)
      .mockResolvedValueOnce({ unread_count: 0 })
      .mockResolvedValueOnce({ unread_count: 0 });
    mockMarkNotificationRead.mockResolvedValue({
      id: 10,
      recipient_id: 2,
      is_read: true,
      read_at: "2026-12-24T11:00:00Z",
    });

    const { result } = renderHook(() => useNotifications(2, "token-dev"));

    // Notification arrives via Socket before initial REST completes
    const liveItem = makeNotif(10, { is_read: false });
    act(() => {
      capturedNotificationListener?.(liveItem);
    });

    // User clicks notification and marks it read while initial REST is still in flight
    await act(async () => {
      await result.current.markAsRead(liveItem);
    });
    expect(result.current.notifications[0].is_read).toBe(true);

    // Now the stale initial REST (which still had is_read: false) resolves
    await act(async () => {
      initialDeferred.resolve([makeNotif(10, { is_read: false })]);
      initialUnreadDeferred.resolve({ unread_count: 1 });
    });

    // Hook must re-sync from DB and keep item marked as read (never revert to unread!)
    await waitFor(() => {
      expect(result.current.notifications[0].is_read).toBe(true);
      expect(result.current.unreadCount).toBe(0);
    });
  });

  it("recovers missed notifications on socket reconnect and re-syncs DB after markAllAsRead", async () => {
    mockGetNotifications
      .mockResolvedValueOnce([makeNotif(1)])
      .mockResolvedValueOnce([makeNotif(2), makeNotif(1)])
      .mockResolvedValueOnce([
        makeNotif(3, { is_read: false }),
        makeNotif(2, { is_read: true }),
        makeNotif(1, { is_read: true }),
      ]);
    mockGetUnreadNotificationCount
      .mockResolvedValueOnce({ unread_count: 1 })
      .mockResolvedValueOnce({ unread_count: 2 })
      .mockResolvedValueOnce({ unread_count: 1 });
    mockMarkAllNotificationsRead.mockResolvedValue({
      recipient_id: 2,
      updated_count: 2,
      read_at: "2026-12-24T12:00:00Z",
    });

    const { result } = renderHook(() => useNotifications(2, "token-dev"));

    await waitFor(() => {
      expect(result.current.unreadCount).toBe(1);
    });

    // Simulate socket reconnect -> recovers missed notification #2
    await act(async () => {
      capturedReconnectListener?.();
    });

    await waitFor(() => {
      expect(result.current.notifications.map((n) => n.id)).toEqual([2, 1]);
      expect(result.current.unreadCount).toBe(2);
    });

    // Simulate markAllAsRead during which notification #3 arrives in DB -> DB sync keeps #3 unread
    await act(async () => {
      await result.current.markAllAsRead();
    });

    await waitFor(() => {
      expect(result.current.unreadCount).toBe(1);
      expect(result.current.notifications[0].id).toBe(3);
      expect(result.current.notifications[0].is_read).toBe(false);
    });
  });

  it("discards delayed REST responses after switching user", async () => {
    const slowUser3Notifs = createDeferred<NotificationItem[]>();
    const slowUser3Count = createDeferred<{ unread_count: number }>();

    mockGetNotifications
      .mockReturnValueOnce(slowUser3Notifs.promise)
      .mockResolvedValueOnce([makeNotif(20, { recipient_id: 2 })]);
    mockGetUnreadNotificationCount
      .mockReturnValueOnce(slowUser3Count.promise)
      .mockResolvedValueOnce({ unread_count: 1 });

    const { result, rerender } = renderHook(
      ({ uid, token }: { uid: number | null; token: string | null }) =>
        useNotifications(uid, token),
      { initialProps: { uid: 3 as number | null, token: "token-3" as string | null } }
    );

    // Switch to user 2 before user 3's slow request resolves
    rerender({ uid: 2, token: "token-2" });

    await waitFor(() => {
      expect(result.current.notifications.map((n) => n.id)).toEqual([20]);
    });

    // Now user 3's delayed response arrives -> must be ignored!
    await act(async () => {
      slowUser3Notifs.resolve([makeNotif(999, { recipient_id: 3 })]);
      slowUser3Count.resolve({ unread_count: 99 });
    });

    expect(result.current.notifications.map((n) => n.id)).toEqual([20]);
    expect(result.current.unreadCount).toBe(1);
  });

  it("recovers missed notifications and unread_count on Redis recovery without Socket reconnect", async () => {
    mockGetNotifications
      .mockResolvedValueOnce([makeNotif(1)])
      .mockResolvedValueOnce([makeNotif(50), makeNotif(1)]);
    mockGetUnreadNotificationCount
      .mockResolvedValueOnce({ unread_count: 1 })
      .mockResolvedValueOnce({ unread_count: 2 });

    const { result } = renderHook(() => useNotifications(2, "token-dev"));

    await waitFor(() => {
      expect(result.current.unreadCount).toBe(1);
    });

    // Redis outage -> recovery notice (Socket stayed connected, onSocketReconnect NOT called)
    await act(async () => {
      capturedRealtimeRecoveredListener?.();
    });

    await waitFor(() => {
      expect(result.current.notifications.map((n) => n.id)).toEqual([50, 1]);
      expect(result.current.unreadCount).toBe(2);
    });
  });
});
