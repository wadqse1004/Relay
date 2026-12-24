import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { clearAccessToken, getAccessToken, setAccessToken } from "../api/client";
import ProtectedRoute from "../components/ProtectedRoute";
import { useAuth } from "../hooks/useAuth";
import type { AuthUser } from "../types/auth";
import AuthProvider from "./AuthProvider";

const mockLoginApi = vi.fn();
const mockGetMeApi = vi.fn();
const mockDisconnectSocket = vi.fn();

vi.mock("../api/auth", () => ({
  loginApi: (...args: unknown[]) => mockLoginApi(...args),
  getMeApi: (...args: unknown[]) => mockGetMeApi(...args),
}));

vi.mock("../api/socket", () => ({
  disconnectNotificationSocket: (...args: unknown[]) =>
    mockDisconnectSocket(...args),
}));

const SAMPLE_USER: AuthUser = {
  id: 2,
  employee_no: "EMP0002",
  name: "김개발",
  email: "developer@relay.local",
  department_id: 3,
  department_name: "EMR팀",
  roles: ["EMPLOYEE", "DEVELOPER"],
};

function ProtectedProbe() {
  const { user, logout } = useAuth();
  return (
    <div>
      <span data-testid="user-name">{user?.name}</span>
      <button type="button" onClick={logout}>
        로그아웃
      </button>
    </div>
  );
}

function LoginProbe() {
  const { login } = useAuth();
  return (
    <div>
      <span>LOGIN_PAGE</span>
      <button
        type="button"
        onClick={() => void login("developer@relay.local", "password123")}
      >
        로그인실행
      </button>
    </div>
  );
}

describe("AuthContext and ProtectedRoute", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    clearAccessToken();
  });

  afterEach(() => {
    cleanup();
    clearAccessToken();
  });

  it("redirects unauthenticated user to /login", async () => {
    render(
      <MemoryRouter initialEntries={["/issues"]}>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<LoginProbe />} />
            <Route
              path="/issues"
              element={
                <ProtectedRoute>
                  <ProtectedProbe />
                </ProtectedRoute>
              }
            />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("LOGIN_PAGE")).toBeTruthy();
    });
  });

  it("restores authenticated session via /api/auth/me without premature redirect and supports logout", async () => {
    setAccessToken("valid-jwt-token");
    mockGetMeApi.mockResolvedValue(SAMPLE_USER);

    render(
      <MemoryRouter initialEntries={["/issues"]}>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<LoginProbe />} />
            <Route
              path="/issues"
              element={
                <ProtectedRoute>
                  <ProtectedProbe />
                </ProtectedRoute>
              }
            />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    );

    // Loading state shown while initializing
    expect(screen.getByRole("status").textContent).toContain("인증 정보");

    await waitFor(() => {
      expect(screen.getByTestId("user-name").textContent).toBe("김개발");
    });

    // Logout clears token, disconnects socket, and redirects to /login
    act(() => {
      screen.getByText("로그아웃").click();
    });

    await waitFor(() => {
      expect(screen.getByText("LOGIN_PAGE")).toBeTruthy();
    });
    expect(getAccessToken()).toBeNull();
    expect(mockDisconnectSocket).toHaveBeenCalled();
  });

  it("clears invalid/expired token on init failure and redirects to /login", async () => {
    setAccessToken("expired-jwt-token");
    mockGetMeApi.mockRejectedValue(new Error("401 Unauthorized"));

    render(
      <MemoryRouter initialEntries={["/issues"]}>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<LoginProbe />} />
            <Route
              path="/issues"
              element={
                <ProtectedRoute>
                  <ProtectedProbe />
                </ProtectedRoute>
              }
            />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("LOGIN_PAGE")).toBeTruthy();
    });
    expect(getAccessToken()).toBeNull();
    expect(mockDisconnectSocket).toHaveBeenCalled();
  });

  it("updates auth state immediately after login without page reload", async () => {
    mockLoginApi.mockResolvedValue({
      access_token: "fresh-jwt-token",
      token_type: "bearer",
    });
    mockGetMeApi.mockResolvedValue(SAMPLE_USER);

    function AuthStatus() {
      const { isAuthenticated, user, login } = useAuth();
      return (
        <div>
          <span data-testid="auth-flag">{String(isAuthenticated)}</span>
          <span data-testid="auth-user">{user?.name ?? "NONE"}</span>
          <button
            type="button"
            onClick={() => void login("developer@relay.local", "password123")}
          >
            DO_LOGIN
          </button>
        </div>
      );
    }

    render(
      <AuthProvider>
        <AuthStatus />
      </AuthProvider>
    );

    expect(screen.getByTestId("auth-flag").textContent).toBe("false");

    await act(async () => {
      screen.getByText("DO_LOGIN").click();
    });

    await waitFor(() => {
      expect(screen.getByTestId("auth-flag").textContent).toBe("true");
      expect(screen.getByTestId("auth-user").textContent).toBe("김개발");
    });
    expect(getAccessToken()).toBe("fresh-jwt-token");
  });
});
