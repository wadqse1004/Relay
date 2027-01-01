import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { useNotificationCenter } from "../hooks/useNotificationCenter";
import type { NotificationItem } from "../types/notification";
import {
  formatNotificationTime,
  getNotificationTargetPath,
} from "../utils/notificationNavigation";

export default function NotificationBell() {
  const navigate = useNavigate();
  const [isOpen, setIsOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const {
    notifications,
    unreadCount,
    isLoading,
    errorMessage,
    isMarkingAll,
    refresh,
    markAsRead,
    markAllAsRead,
    openSettings,
  } = useNotificationCenter();

  useEffect(() => {
    if (!isOpen) {
      return;
    }

    const handleClickOutside = (event: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setIsOpen(false);
      }
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setIsOpen(false);
      }
    };

    document.addEventListener("mousedown", handleClickOutside);
    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen]);

  const handleToggleDropdown = () => {
    const nextOpen = !isOpen;
    setIsOpen(nextOpen);

    if (nextOpen) {
      void refresh();
    }
  };

  const handleOpenSettings = () => {
    setIsOpen(false);
    openSettings();
  };

  const handleNotificationClick = async (item: NotificationItem) => {
    if (!item.is_read) {
      const ok = await markAsRead(item);
      if (!ok) {
        return;
      }
    }

    const targetPath = getNotificationTargetPath(item);
    if (targetPath) {
      setIsOpen(false);
      navigate(targetPath);
    }
  };

  const badgeLabel = unreadCount > 99 ? "99+" : String(unreadCount);

  return (
    <div className="notification-bell-wrapper" ref={containerRef}>
      <button
        type="button"
        className="notification-bell-button"
        onClick={handleToggleDropdown}
        aria-label={
          unreadCount > 0 ? `알림 (${unreadCount}건 미읽음)` : "알림"
        }
        aria-expanded={isOpen}
        aria-haspopup="true"
        title="알림"
      >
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
          <path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9" />
          <path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
        </svg>

        {unreadCount > 0 && (
          <span className="notification-badge" aria-live="polite">
            {badgeLabel}
          </span>
        )}
      </button>

      {isOpen && (
        <div
          className="notification-dropdown"
          role="dialog"
          aria-label="알림 목록"
        >
          <div className="notification-dropdown-header">
            <div className="notification-dropdown-title">
              <strong>알림</strong>
              {unreadCount > 0 && (
                <span className="notification-unread-label">
                  미읽음 {unreadCount}건
                </span>
              )}
            </div>

            <div className="notification-dropdown-actions">
              <button
                type="button"
                className="notification-settings-inline-button"
                onClick={handleOpenSettings}
              >
                설정
              </button>
              <button
                type="button"
                className="notification-read-all-button"
                onClick={() => void markAllAsRead()}
                disabled={unreadCount === 0 || isMarkingAll}
              >
                모두 읽음
              </button>
            </div>
          </div>

          {errorMessage && (
            <div className="notification-error" role="alert">
              {errorMessage}
            </div>
          )}

          {isLoading ? (
            <div className="notification-empty">
              알림을 불러오는 중입니다.
            </div>
          ) : notifications.length === 0 ? (
            <div className="notification-empty">알림이 없습니다.</div>
          ) : (
            <ul className="notification-list">
              {notifications.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    className={`notification-item ${
                      item.is_read ? "read" : "unread"
                    }`}
                    onClick={() => void handleNotificationClick(item)}
                  >
                    <div className="notification-item-top">
                      <span className="notification-item-title">
                        {!item.is_read && (
                          <span
                            className="notification-unread-dot"
                            aria-hidden="true"
                          />
                        )}
                        {item.title}
                      </span>

                      <span className="notification-item-status">
                        {item.is_read ? "읽음" : "안읽음"}
                      </span>
                    </div>

                    <p className="notification-item-message">{item.message}</p>

                    <span className="notification-item-time">
                      {formatNotificationTime(item.created_at)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
