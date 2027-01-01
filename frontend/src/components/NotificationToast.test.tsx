import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import NotificationBell from "./NotificationBell";
import NotificationSettingsModal from "./NotificationSettingsModal";
import NotificationToastContainer from "./NotificationToastContainer";
import { AuthContext, type AuthContextType } from "../contexts/AuthContext";
import NotificationProvider from "../contexts/NotificationProvider";
import type { NotificationItem } from "../types/notification";
import {
  loadNotificationSettings,
  saveNotificationSettings,
} from "../utils/notificationSettings";
import { notificationSoundManager } from "../utils/notificationSound";

const mockGetNotifications = vi.fn();
const mockGetUnreadNotificationCount = vi.fn();
const mockMarkNotificationRead = vi.fn();
const mockMarkAllNotificationsRead = vi.fn();

let capturedNotificationListener: ((n: NotificationItem) => void) | null = null;
let capturedReconnectListener: (() => void) | null = null;
let capturedRealtimeRecoveredListener: (() => void) | null = null;

vi.mock("../api/notification", () => ({
  getNotifications: (...args: unknown[]) => mockGetNotifications(...args),
  getUnreadNotificationCount: (...args: unknown[]) =>
    mockGetUnreadNotificationCount(...args),
  markNotificationRead: (...args: unknown[]) => mockMarkNotificationRead(...args),
  markAllNotificationsRead: (...args: unknown[]) =>
    mockMarkAllNotificationsRead(...args),
}));

vi.mock("../api/socket", () => ({
  connectNotificationSocket: vi.fn(),
  disconnectNotificationSocket: vi.fn(),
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

function LocationProbe() {
  const location = useLocation();
  return (
    <div data-testid="location-probe">
      {location.pathname}
      {location.search}
    </div>
  );
}

function makeNotif(
  id: number,
  overrides: Partial<NotificationItem> = {}
): NotificationItem {
  return {
    id,
    recipient_id: 2,
    sender_id: 3,
    notification_type: "CHAT_MENTION",
    notification_type_name: "채팅 멘션",
    title: `채팅 멘션 #${id}`,
    message: `박사원님이 #일반 채널에서 회원님을 멘션했습니다.`,
    entity_type: "CHAT_MESSAGE",
    entity_id: 500 + id,
    channel_id: 12,
    parent_message_id: null,
    is_read: false,
    read_at: null,
    created_at: "2026-12-30T10:00:00Z",
    ...overrides,
  };
}

function createAuthValue(userId: number, name: string): AuthContextType {
  return {
    user: {
      id: userId,
      employee_no: `EMP00${userId}`,
      name,
      email: `user${userId}@relay.local`,
      department_id: 1,
      department_name: "개발팀",
      roles: ["DEVELOPER"],
    },
    accessToken: `token-${userId}`,
    isAuthenticated: true,
    isLoading: false,
    login: vi.fn(),
    logout: vi.fn(),
    refreshUser: vi.fn(),
  };
}

function renderHarness(userId = 2, name = "김개발") {
  return render(
    <MemoryRouter initialEntries={["/"]}>
      <AuthContext.Provider value={createAuthValue(userId, name)}>
        <NotificationProvider key={userId} coordinator={null}>
          <NotificationBell />
          <NotificationToastContainer />
          <NotificationSettingsModal />
          <LocationProbe />
        </NotificationProvider>
      </AuthContext.Provider>
    </MemoryRouter>
  );
}

describe("Notification Toast & Settings UX integration", () => {
  let playSpy: ReturnType<typeof vi.spyOn>;
  let previewSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    capturedNotificationListener = null;
    capturedReconnectListener = null;
    capturedRealtimeRecoveredListener = null;
    notificationSoundManager.reset();
    playSpy = vi
      .spyOn(notificationSoundManager, "playForNotification")
      .mockResolvedValue({ played: true });
    previewSpy = vi
      .spyOn(notificationSoundManager, "previewSound")
      .mockResolvedValue({ played: true });

    mockGetNotifications.mockResolvedValue([]);
    mockGetUnreadNotificationCount.mockResolvedValue({ unread_count: 0 });
    mockMarkNotificationRead.mockImplementation(async (id: number) => ({
      id,
      recipient_id: 2,
      is_read: true,
      read_at: "2026-12-30T10:05:00Z",
    }));
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    playSpy.mockRestore();
    previewSpy.mockRestore();
  });

  it("does NOT trigger Toast or sound on initial REST load, socket reconnect, or Redis recovery", async () => {
    mockGetNotifications
      .mockResolvedValueOnce([makeNotif(1)])
      .mockResolvedValueOnce([makeNotif(2), makeNotif(1)])
      .mockResolvedValueOnce([makeNotif(3), makeNotif(2), makeNotif(1)]);
    mockGetUnreadNotificationCount
      .mockResolvedValueOnce({ unread_count: 1 })
      .mockResolvedValueOnce({ unread_count: 2 })
      .mockResolvedValueOnce({ unread_count: 3 });

    renderHarness();

    await waitFor(() => {
      expect(screen.getByLabelText("알림 (1건 미읽음)")).toBeTruthy();
    });

    await act(async () => {
      capturedReconnectListener?.();
    });
    await waitFor(() => {
      expect(screen.getByLabelText("알림 (2건 미읽음)")).toBeTruthy();
    });

    await act(async () => {
      capturedRealtimeRecoveredListener?.();
    });
    await waitFor(() => {
      expect(screen.getByLabelText("알림 (3건 미읽음)")).toBeTruthy();
    });

    expect(screen.queryByRole("status")).toBeNull();
    expect(playSpy).not.toHaveBeenCalled();
  });

  it("shows Toast and plays sound on live mention, and navigates + marks read on click", async () => {
    renderHarness();
    await waitFor(() => {
      expect(mockGetNotifications).toHaveBeenCalledTimes(1);
    });

    const threadNotif = makeNotif(42, {
      parent_message_id: 999,
      title: "스레드 멘션",
      message: "박사원님이 #보안채널 스레드에서 회원님을 멘션했습니다.",
    });

    act(() => {
      capturedNotificationListener?.(threadNotif);
    });

    const toast = await screen.findByTestId("notification-toast-42");
    expect(toast.textContent).toContain("스레드 멘션");
    expect(playSpy).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "스레드 확인하기" }));

    await waitFor(() => {
      expect(mockMarkNotificationRead).toHaveBeenCalledWith(42);
      expect(screen.getByTestId("location-probe").textContent).toBe(
        "/chat?channelId=12&messageId=542&threadParentId=999"
      );
    });
    expect(screen.queryByTestId("notification-toast-42")).toBeNull();
  });

  it("pauses auto-dismiss on hover/focus and never marks read on auto-dismiss or manual close", async () => {
    vi.useFakeTimers();
    saveNotificationSettings(2, {
      soundEnabled: true,
      soundId: "classic",
      volume: 60,
      toastEnabled: true,
      toastDurationSeconds: 3,
    });

    renderHarness();
    await act(async () => {
      await Promise.resolve();
    });

    act(() => {
      capturedNotificationListener?.(makeNotif(70));
    });

    const toast = screen.getByTestId("notification-toast-70");
    // Advance 2s, then hover to pause
    act(() => {
      vi.advanceTimersByTime(2000);
    });
    fireEvent.mouseEnter(toast);

    // Advance 5s while hovered -> must stay visible!
    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(screen.getByTestId("notification-toast-70")).toBeTruthy();

    // Leave hover -> remaining ~1s + 220ms exit animation removes it
    fireEvent.mouseLeave(toast);
    act(() => {
      vi.advanceTimersByTime(1500);
    });
    expect(screen.queryByTestId("notification-toast-70")).toBeNull();
    expect(mockMarkNotificationRead).not.toHaveBeenCalled();

    // Keyboard focus pause & blur resume
    act(() => {
      capturedNotificationListener?.(makeNotif(71));
    });
    const focusToast = screen.getByTestId("notification-toast-71");
    fireEvent.focus(focusToast);
    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(screen.getByTestId("notification-toast-71")).toBeTruthy();

    // Manual close also does NOT mark read
    fireEvent.click(screen.getByRole("button", { name: "알림 닫기" }));
    act(() => {
      vi.advanceTimersByTime(300);
    });
    expect(screen.queryByTestId("notification-toast-71")).toBeNull();
    expect(mockMarkNotificationRead).not.toHaveBeenCalled();
  });

  it("caps visible Toasts at 3, queues overflow, promotes on dismiss, and renders safe text only", async () => {
    vi.useFakeTimers();
    renderHarness();
    await act(async () => {
      await Promise.resolve();
    });

    act(() => {
      capturedNotificationListener?.(
        makeNotif(81, { message: "<img src=x onerror=alert(1)> 안전한 텍스트" })
      );
      capturedNotificationListener?.(makeNotif(82));
      capturedNotificationListener?.(makeNotif(83));
      capturedNotificationListener?.(makeNotif(84));
      // Duplicate ID must be ignored
      capturedNotificationListener?.(makeNotif(84));
    });

    expect(screen.getByTestId("notification-toast-81")).toBeTruthy();
    expect(screen.getByTestId("notification-toast-82")).toBeTruthy();
    expect(screen.getByTestId("notification-toast-83")).toBeTruthy();
    expect(screen.queryByTestId("notification-toast-84")).toBeNull();

    // Verify no HTML injection occurred
    expect(document.querySelector("img[src='x']")).toBeNull();
    expect(
      screen.getByTestId("notification-toast-81").textContent
    ).toContain("<img src=x onerror=alert(1)> 안전한 텍스트");

    // Dismiss #81 -> #84 promoted from queue
    const closeButtons = screen.getAllByRole("button", { name: "알림 닫기" });
    fireEvent.click(closeButtons[0]);
    act(() => {
      vi.advanceTimersByTime(260);
    });

    expect(screen.queryByTestId("notification-toast-81")).toBeNull();
    expect(screen.getByTestId("notification-toast-84")).toBeTruthy();
  });

  it("respects independent soundEnabled and toastEnabled settings and clears state on user switch", async () => {
    saveNotificationSettings(2, {
      soundEnabled: false,
      soundId: "classic",
      volume: 60,
      toastEnabled: false,
      toastDurationSeconds: 5,
    });

    const { rerender } = renderHarness(2, "김개발");
    await waitFor(() => {
      expect(mockGetNotifications).toHaveBeenCalledTimes(1);
    });

    act(() => {
      capturedNotificationListener?.(makeNotif(91));
    });

    // Bell badge still increments even when sound & Toast are both OFF
    expect(screen.getByLabelText("알림 (1건 미읽음)")).toBeTruthy();
    expect(screen.queryByTestId("notification-toast-91")).toBeNull();
    expect(playSpy).not.toHaveBeenCalled();

    // Enable Toast for user 2, show Toast, then switch to user 3 -> Toast must vanish!
    saveNotificationSettings(2, {
      soundEnabled: false,
      soundId: "classic",
      volume: 60,
      toastEnabled: true,
      toastDurationSeconds: 5,
    });
    rerender(
      <MemoryRouter initialEntries={["/"]}>
        <AuthContext.Provider value={createAuthValue(2, "김개발")}>
          <NotificationProvider key="2-reload" coordinator={null}>
            <NotificationBell />
            <NotificationToastContainer />
            <NotificationSettingsModal />
            <LocationProbe />
          </NotificationProvider>
        </AuthContext.Provider>
      </MemoryRouter>
    );
    await waitFor(() => {
      expect(mockGetNotifications).toHaveBeenCalledTimes(2);
    });

    act(() => {
      capturedNotificationListener?.(makeNotif(92));
    });
    expect(await screen.findByTestId("notification-toast-92")).toBeTruthy();

    // Switch account to User 3 -> User 2's Toast must not remain visible
    rerender(
      <MemoryRouter initialEntries={["/"]}>
        <AuthContext.Provider value={createAuthValue(3, "박사원")}>
          <NotificationProvider key="3" coordinator={null}>
            <NotificationBell />
            <NotificationToastContainer />
            <NotificationSettingsModal />
            <LocationProbe />
          </NotificationProvider>
        </AuthContext.Provider>
      </MemoryRouter>
    );

    expect(screen.queryByTestId("notification-toast-92")).toBeNull();
  });

  it("opens settings modal from bell, previews sound, persists changes, and resets defaults", async () => {
    renderHarness(2, "김개발");
    await waitFor(() => {
      expect(mockGetNotifications).toHaveBeenCalledTimes(1);
    });

    fireEvent.click(screen.getByTitle("알림"));
    fireEvent.click(screen.getByRole("button", { name: "설정" }));

    expect(screen.getByRole("dialog", { name: "알림 설정" })).toBeTruthy();

    // Select Relay Digital & volume 80 & Toast duration 10s
    fireEvent.click(screen.getByDisplayValue("digital"));
    fireEvent.change(screen.getByLabelText("알림음 볼륨"), {
      target: { value: "80" },
    });
    fireEvent.click(screen.getByRole("radio", { name: "10초" }));

    expect(loadNotificationSettings(2)).toEqual({
      soundEnabled: true,
      soundId: "digital",
      volume: 80,
      toastEnabled: true,
      toastDurationSeconds: 10,
    });

    // Preview invokes previewSound without creating notifications
    fireEvent.click(screen.getByRole("button", { name: "알림음 미리 듣기" }));
    await waitFor(() => {
      expect(previewSpy).toHaveBeenCalledWith("digital", 80);
    });

    // Reset restores defaults
    fireEvent.click(screen.getByRole("button", { name: "기본값 복원" }));
    expect(loadNotificationSettings(2)).toEqual({
      soundEnabled: true,
      soundId: "classic",
      volume: 60,
      toastEnabled: true,
      toastDurationSeconds: 5,
    });

    // Escape closes modal
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: "알림 설정" })).toBeNull();
  });
});
