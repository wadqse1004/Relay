import React from "react";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import PresenceIndicator from "../components/PresenceIndicator";
import { usePresence } from "../hooks/usePresence";
import type { SocketConnectionStatus } from "../types/chat";
import type {
  PresenceSnapshotResponse,
  PresenceStatusNoticeEvent,
  PresenceUpdatedEvent,
} from "../types/presence";
import PresenceProvider from "./PresenceProvider";

const mockGetPresenceSnapshot = vi.fn();
const mockConnectSharedSocket = vi.fn();

const presenceListeners = new Set<(ev: PresenceUpdatedEvent) => void>();
const presenceNoticeListeners = new Set<(ev: PresenceStatusNoticeEvent) => void>();
const reconnectListeners = new Set<() => void>();
const statusListeners = new Set<(status: SocketConnectionStatus) => void>();
let mockSocketStatus: SocketConnectionStatus = "connected";

let mockUser: {
  id: number;
  name: string;
} | null = { id: 3, name: "홍길동" };
let mockToken: string | null = "token-3";

vi.mock("../hooks/useAuth", () => ({
  useAuth: () => ({
    user: mockUser,
    accessToken: mockToken,
    isAuthenticated: Boolean(mockUser && mockToken),
    isLoading: false,
    login: vi.fn(),
    logout: vi.fn(),
    refreshUser: vi.fn(),
  }),
}));

vi.mock("../api/presence", () => ({
  getPresenceSnapshot: (...args: unknown[]) => mockGetPresenceSnapshot(...args),
}));

vi.mock("../api/socket", () => ({
  connectSharedSocket: (...args: unknown[]) => mockConnectSharedSocket(...args),
  getSocketConnectionStatus: () => mockSocketStatus,
  onPresenceUpdated: (cb: (ev: PresenceUpdatedEvent) => void) => {
    presenceListeners.add(cb);
    return () => {
      presenceListeners.delete(cb);
    };
  },
  onPresenceStatusNotice: (cb: (ev: PresenceStatusNoticeEvent) => void) => {
    presenceNoticeListeners.add(cb);
    return () => {
      presenceNoticeListeners.delete(cb);
    };
  },
  onSocketReconnect: (cb: () => void) => {
    reconnectListeners.add(cb);
    return () => {
      reconnectListeners.delete(cb);
    };
  },
  onSocketStatusChange: (cb: (status: SocketConnectionStatus) => void) => {
    statusListeners.add(cb);
    return () => {
      statusListeners.delete(cb);
    };
  },
}));

function createDeferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function Probe({ userId }: { userId: number }) {
  const { getUserPresence, isAvailable } = usePresence();
  const p = getUserPresence(userId);
  return (
    <div>
      <span data-testid="available">{String(isAvailable)}</span>
      <span data-testid="status">{p.status}</span>
      <span data-testid="last-seen">{p.last_seen_at ?? "NONE"}</span>
      <PresenceIndicator
        status={p.status}
        lastSeenAt={p.last_seen_at}
        showLabel
        showLastSeen
      />
    </div>
  );
}

describe("PresenceProvider & PresenceIndicator", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    presenceListeners.clear();
    presenceNoticeListeners.clear();
    reconnectListeners.clear();
    statusListeners.clear();
    mockSocketStatus = "connected";
    mockUser = { id: 3, name: "홍길동" };
    mockToken = "token-3";
  });

  afterEach(() => {
    cleanup();
  });

  it("loads initial REST snapshot, applies realtime updates, ignores duplicates & stale out-of-order events, and resyncs on reconnect", async () => {
    mockGetPresenceSnapshot
      .mockResolvedValueOnce({
        items: [
          { user_id: 2, status: "OFFLINE", last_seen_at: "2026-12-26T10:00:00Z" },
          { user_id: 3, status: "ONLINE", last_seen_at: null },
        ],
        server_time: "2026-12-26T10:05:00Z",
      })
      .mockResolvedValueOnce({
        items: [
          { user_id: 2, status: "ONLINE", last_seen_at: null },
          { user_id: 3, status: "ONLINE", last_seen_at: null },
        ],
        server_time: "2026-12-26T10:20:00Z",
      });

    render(
      <PresenceProvider>
        <Probe userId={2} />
      </PresenceProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId("status").textContent).toBe("OFFLINE");
      expect(screen.getByTestId("last-seen").textContent).toBe("2026-12-26T10:00:00Z");
    });

    // Realtime ONLINE event
    await act(async () => {
      presenceListeners.forEach((cb) =>
        cb({
          user_id: 2,
          status: "ONLINE",
          last_seen_at: null,
          updated_at: "2026-12-26T10:10:00Z",
        })
      );
      // Duplicate ONLINE event
      presenceListeners.forEach((cb) =>
        cb({
          user_id: 2,
          status: "ONLINE",
          last_seen_at: null,
          updated_at: "2026-12-26T10:10:00Z",
        })
      );
    });
    expect(screen.getByTestId("status").textContent).toBe("ONLINE");
    expect(screen.getByTestId("last-seen").textContent).toBe("NONE");

    // Delayed older OFFLINE event MUST NOT regress ONLINE state
    await act(async () => {
      presenceListeners.forEach((cb) =>
        cb({
          user_id: 2,
          status: "OFFLINE",
          last_seen_at: "2026-12-26T10:08:00Z",
          updated_at: "2026-12-26T10:08:00Z",
        })
      );
    });
    expect(screen.getByTestId("status").textContent).toBe("ONLINE");

    // Newer OFFLINE event transitions cleanly & shows Last Seen
    await act(async () => {
      presenceListeners.forEach((cb) =>
        cb({
          user_id: 2,
          status: "OFFLINE",
          last_seen_at: "2026-12-26T10:15:00Z",
          updated_at: "2026-12-26T10:15:00Z",
        })
      );
    });
    expect(screen.getByTestId("status").textContent).toBe("OFFLINE");
    expect(screen.getByText(/마지막 접속:/)).toBeTruthy();

    // Socket reconnect triggers authoritative REST snapshot refresh
    await act(async () => {
      reconnectListeners.forEach((cb) => cb());
    });
    await waitFor(() => {
      expect(mockGetPresenceSnapshot).toHaveBeenCalledTimes(2);
      expect(screen.getByTestId("status").textContent).toBe("ONLINE");
    });
  });

  it("defends against REST snapshot overwriting a newer Socket event arriving during initial fetch", async () => {
    const deferred = createDeferred<PresenceSnapshotResponse>();
    mockGetPresenceSnapshot.mockReturnValueOnce(deferred.promise);

    render(
      <PresenceProvider>
        <Probe userId={2} />
      </PresenceProvider>
    );

    // Newer Socket ONLINE arrives while older REST snapshot is still in flight
    await act(async () => {
      presenceListeners.forEach((cb) =>
        cb({
          user_id: 2,
          status: "ONLINE",
          last_seen_at: null,
          updated_at: "2026-12-26T11:00:05Z",
        })
      );
    });

    // Older REST snapshot resolves with OFFLINE (server_time 11:00:00Z < 11:00:05Z) -> MUST NOT overwrite!
    await act(async () => {
      deferred.resolve({
        items: [
          { user_id: 2, status: "OFFLINE", last_seen_at: "2026-12-26T10:50:00Z" },
        ],
        server_time: "2026-12-26T11:00:00Z",
      });
    });

    await waitFor(() => {
      expect(screen.getByTestId("status").textContent).toBe("ONLINE");
    });
  });

  it("shows UNKNOWN instead of false OFFLINE when REST fails and socket is disconnected, and cleans up on logout / account switch", async () => {
    mockSocketStatus = "disconnected";
    mockGetPresenceSnapshot.mockRejectedValueOnce(new Error("network down"));

    const { rerender } = render(
      <PresenceProvider>
        <Probe userId={2} />
      </PresenceProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId("available").textContent).toBe("false");
      expect(screen.getByTestId("status").textContent).toBe("UNKNOWN");
      expect(screen.getByRole("status").getAttribute("aria-label")).toBe(
        "접속 상태 확인 불가"
      );
    });

    // Account switch to user 1 with working snapshot
    mockSocketStatus = "connected";
    mockUser = { id: 1, name: "시스템관리자" };
    mockToken = "token-1";
    mockGetPresenceSnapshot.mockResolvedValueOnce({
      items: [{ user_id: 2, status: "OFFLINE", last_seen_at: null }],
      server_time: "2026-12-26T12:00:00Z",
    });

    rerender(
      <PresenceProvider>
        <Probe userId={2} />
      </PresenceProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId("status").textContent).toBe("OFFLINE");
      expect(screen.getByText(/접속 기록 없음/)).toBeTruthy();
    });

    // Logout clears state and unsubscribes all listeners
    mockUser = null;
    mockToken = null;
    rerender(
      <PresenceProvider>
        <Probe userId={2} />
      </PresenceProvider>
    );

    expect(screen.getByTestId("status").textContent).toBe("UNKNOWN");
    expect(presenceListeners.size).toBe(0);
    expect(reconnectListeners.size).toBe(0);
  });

  it("does not leak duplicate listeners under React StrictMode", async () => {
    mockGetPresenceSnapshot.mockResolvedValue({
      items: [{ user_id: 2, status: "ONLINE", last_seen_at: null }],
      server_time: "2026-12-26T12:00:00Z",
    });

    const { unmount } = render(
      <React.StrictMode>
        <PresenceProvider>
          <Probe userId={2} />
        </PresenceProvider>
      </React.StrictMode>
    );

    await waitFor(() => {
      expect(screen.getByTestId("status").textContent).toBe("ONLINE");
    });

    expect(presenceListeners.size).toBe(1);
    expect(reconnectListeners.size).toBe(1);
    unmount();
    expect(presenceListeners.size).toBe(0);
  });

  it("switches to UNKNOWN during Redis outage even while Socket stays connected, recovers on resync, and defends revision order", async () => {
    mockSocketStatus = "connected";
    mockGetPresenceSnapshot
      .mockResolvedValueOnce({
        items: [{ user_id: 2, status: "ONLINE", last_seen_at: null, revision: 5 }],
        server_time: "2026-12-27T01:00:00Z",
      })
      .mockResolvedValueOnce({
        items: [
          {
            user_id: 2,
            status: "OFFLINE",
            last_seen_at: "2026-12-27T01:05:00Z",
            revision: 1,
          },
        ],
        server_time: "2026-12-27T01:06:00Z",
      });

    render(
      <PresenceProvider>
        <Probe userId={2} />
      </PresenceProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId("status").textContent).toBe("ONLINE");
    });

    // Delayed lower-revision OFFLINE event from same/older timestamp is ignored
    await act(async () => {
      presenceListeners.forEach((cb) =>
        cb({
          user_id: 2,
          status: "OFFLINE",
          last_seen_at: "2026-12-27T00:59:00Z",
          updated_at: "2026-12-27T00:59:00Z",
          revision: 4,
        })
      );
    });
    expect(screen.getByTestId("status").textContent).toBe("ONLINE");

    // Redis outage notice arrives while Socket is STILL connected -> MUST show UNKNOWN!
    await act(async () => {
      presenceNoticeListeners.forEach((cb) => cb({ available: false }));
    });
    expect(screen.getByTestId("status").textContent).toBe("UNKNOWN");
    expect(screen.getByTestId("available").textContent).toBe("false");

    // Redis recovers -> resyncs authoritative Snapshot cleanly (even after Redis rev reset!)
    await act(async () => {
      presenceNoticeListeners.forEach((cb) => cb({ available: true }));
    });
    await waitFor(() => {
      expect(mockGetPresenceSnapshot).toHaveBeenCalledTimes(2);
      expect(screen.getByTestId("status").textContent).toBe("OFFLINE");
      expect(screen.getByTestId("available").textContent).toBe("true");
    });
  });

  it("enforces Redis generation ordering across Redis restart even with clock skew", async () => {
    mockSocketStatus = "connected";
    mockGetPresenceSnapshot.mockResolvedValueOnce({
      items: [
        {
          user_id: 2,
          status: "ONLINE",
          last_seen_at: null,
          revision: 1,
          generation: 2000,
        },
      ],
      server_time: "2026-12-27T02:00:00Z",
      generation: 2000,
    });

    render(
      <PresenceProvider>
        <Probe userId={2} />
      </PresenceProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId("status").textContent).toBe("ONLINE");
    });

    // Delayed event from OLD Redis generation (gen=1000, rev=99, even with skewed future timestamp!) MUST be rejected
    await act(async () => {
      presenceListeners.forEach((cb) =>
        cb({
          user_id: 2,
          status: "OFFLINE",
          last_seen_at: "2026-12-27T02:05:00Z",
          updated_at: "2026-12-27T02:05:00Z",
          revision: 99,
          generation: 1000,
        })
      );
    });
    expect(screen.getByTestId("status").textContent).toBe("ONLINE");

    // Newer Redis generation (gen=3000, rev=1 reset after restart) MUST be accepted
    await act(async () => {
      presenceListeners.forEach((cb) =>
        cb({
          user_id: 2,
          status: "OFFLINE",
          last_seen_at: "2026-12-27T02:01:00Z",
          updated_at: "2026-12-27T02:01:00Z",
          revision: 1,
          generation: 3000,
        })
      );
    });
    expect(screen.getByTestId("status").textContent).toBe("OFFLINE");
  });
});
