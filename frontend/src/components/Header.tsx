import { useNavigate } from "react-router-dom";

import { useAuth } from "../hooks/useAuth";
import { useNotificationCenter } from "../hooks/useNotificationCenter";
import { usePresence } from "../hooks/usePresence";
import { useTheme } from "../hooks/useTheme";
import NotificationBell from "./NotificationBell";
import PresenceIndicator from "./PresenceIndicator";

export default function Header() {
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const { getUserPresence } = usePresence();
  const { theme, toggleTheme } = useTheme();
  const { openSettings } = useNotificationCenter();
  const myPresence = user ? getUserPresence(user.id) : null;

  const handleLogout = () => {
    logout();
    navigate("/login", { replace: true });
  };

  return (
    <header className="main-header">
      <div className="header-user-info">
        {user && (
          <>
            <span className="header-user-name-with-presence">
              <strong>{user.name}</strong>
              {myPresence && (
                <PresenceIndicator
                  status={myPresence.status}
                  lastSeenAt={myPresence.last_seen_at}
                  showLabel
                  size="sm"
                />
              )}
            </span>
            {user.department_name && <span>{user.department_name}</span>}
          </>
        )}
      </div>

      <div style={{ display: "flex", alignItems: "center", gap: "12px" }}>
        {user && (
          <>
            <NotificationBell />
            <button
              type="button"
              className="notification-settings-trigger"
              onClick={openSettings}
              aria-label="알림 설정"
              title="알림 설정"
            >
              <svg
                width="17"
                height="17"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <circle cx="12" cy="12" r="3" />
                <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
              </svg>
            </button>
          </>
        )}
        <button
          type="button"
          className="relay-login-theme"
          style={{ position: "static" }}
          onClick={toggleTheme}
          aria-label={
            theme === "dark" ? "라이트 모드로 전환" : "다크 모드로 전환"
          }
          title={theme === "dark" ? "라이트 모드로 전환" : "다크 모드로 전환"}
        >
          {theme === "dark" ? (
            <svg
              width="18"
              height="18"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <circle cx="12" cy="12" r="4" />
              <path d="M12 2v2" />
              <path d="M12 20v2" />
              <path d="m4.93 4.93 1.41 1.41" />
              <path d="m17.66 17.66 1.41 1.41" />
              <path d="M2 12h2" />
              <path d="M20 12h2" />
              <path d="m6.34 17.66-1.41 1.41" />
              <path d="m19.07 4.93-1.41 1.41" />
            </svg>
          ) : (
            <svg
              width="18"
              height="18"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79Z" />
            </svg>
          )}
        </button>

        <button type="button" className="theme-button" onClick={handleLogout}>
          로그아웃
        </button>
      </div>
    </header>
  );
}
