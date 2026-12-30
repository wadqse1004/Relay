import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { UserPresence } from "../types/presence";
import UsersPage from "./UsersPage";

const mockGetUserDirectory = vi.fn();
let mockPresenceByUserId: Record<number, UserPresence> = {};
let mockIsAvailable = true;

vi.mock("../api/user", () => ({
  getUserDirectory: (...args: unknown[]) => mockGetUserDirectory(...args),
}));

vi.mock("../hooks/useAuth", () => ({
  useAuth: () => ({
    user: { id: 3, name: "홍길동", roles: ["EMPLOYEE"] },
    accessToken: "mock-token",
    isAuthenticated: true,
    isLoading: false,
    login: vi.fn(),
    logout: vi.fn(),
    refreshUser: vi.fn(),
  }),
}));

vi.mock("../hooks/usePresence", () => ({
  usePresence: () => ({
    presenceByUserId: mockPresenceByUserId,
    isAvailable: mockIsAvailable,
    getUserPresence: (uid: number): UserPresence => {
      if (!mockIsAvailable) {
        return { user_id: uid, status: "UNKNOWN", last_seen_at: null };
      }
      return (
        mockPresenceByUserId[uid] ?? {
          user_id: uid,
          status: "UNKNOWN",
          last_seen_at: null,
        }
      );
    },
    refreshPresence: vi.fn(),
  }),
}));

const SAMPLE_USERS = [
  {
    id: 1,
    employee_no: "EMP0001",
    name: "시스템관리자",
    department_id: 1,
    department_name: "경영지원팀",
    roles: ["SYSTEM_ADMIN", "MANAGER", "EMPLOYEE"],
    is_active: true,
  },
  {
    id: 2,
    employee_no: "EMP0002",
    name: "김개발",
    department_id: 2,
    department_name: "개발팀",
    roles: ["DEVELOPER", "EMPLOYEE"],
    is_active: true,
  },
  {
    id: 3,
    employee_no: "EMP0003",
    name: "홍길동",
    department_id: 3,
    department_name: "EMR팀",
    roles: ["EMPLOYEE"],
    is_active: true,
  },
];

describe("UsersPage (UAT-003 & UAT-004)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockIsAvailable = true;
    mockPresenceByUserId = {
      1: {
        user_id: 1,
        status: "OFFLINE",
        last_seen_at: "2026-12-30T10:00:00Z",
      },
      2: {
        user_id: 2,
        status: "OFFLINE",
        last_seen_at: null,
      },
      3: {
        user_id: 3,
        status: "ONLINE",
        last_seen_at: null,
      },
    };
  });

  afterEach(() => {
    cleanup();
  });

  it("displays summary counts, presence statuses, last seen text/tooltips, and supports search & status filtering", async () => {
    mockGetUserDirectory.mockResolvedValueOnce(SAMPLE_USERS);

    render(<UsersPage />);

    await waitFor(() => {
      expect(screen.getByText("시스템관리자")).toBeTruthy();
      expect(screen.getByText("김개발")).toBeTruthy();
      expect(screen.getByText("홍길동")).toBeTruthy();
    });

    expect(screen.getByTestId("users-count-total").textContent).toBe("3");
    expect(screen.getByTestId("users-count-online").textContent).toBe("1");
    expect(screen.getByTestId("users-count-offline").textContent).toBe("2");

    // UAT-004 display rules: ONLINE -> 현재 접속 중, OFFLINE null -> 접속 기록 없음
    expect(screen.getByText("현재 접속 중")).toBeTruthy();
    expect(screen.getByText("접속 기록 없음")).toBeTruthy();

    // Filter by ONLINE only
    fireEvent.click(screen.getByRole("button", { name: "온라인" }));
    expect(screen.getByText("홍길동")).toBeTruthy();
    expect(screen.queryByText("김개발")).toBeNull();

    // Reset filter to ALL & search by department ("개발팀")
    fireEvent.click(screen.getByRole("button", { name: "전체" }));
    fireEvent.change(screen.getByLabelText("사용자 이름 또는 부서 검색"), {
      target: { value: "개발팀" },
    });
    expect(screen.getByText("김개발")).toBeTruthy();
    expect(screen.queryByText("홍길동")).toBeNull();
  });

  it("shows UNKNOWN instead of OFFLINE when Presence store (Redis) is unavailable", async () => {
    mockIsAvailable = false;
    mockGetUserDirectory.mockResolvedValueOnce(SAMPLE_USERS);

    render(<UsersPage />);

    await waitFor(() => {
      expect(screen.getByText("시스템관리자")).toBeTruthy();
    });

    expect(screen.getByTestId("users-count-offline").textContent).toBe("0");
    expect(screen.getByTestId("users-count-unknown").textContent).toBe("3");
    expect(screen.getAllByText("접속 상태 확인 불가").length).toBeGreaterThanOrEqual(3);
  });
});
