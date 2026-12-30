import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "../hooks/useAuth";
import { useNotifications } from "../hooks/useNotifications";
import type { NotificationItem } from "../types/notification";

function formatNotificationTime(value: string): string {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return value;
  }

  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  const hours = String(date.getHours()).padStart(2, "0");
  const minutes = String(date.getMinutes()).padStart(2, "0");

  return `${year}-${month}-${day} ${hours}:${minutes}`;
}

export default function NotificationBell() {
  const navigate = useNavigate();
  const { user, accessToken } = useAuth();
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
  } = useNotifications(user?.id ?? null, accessToken);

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

  const handleNotificationClick = async (item: NotificationItem) => {
    if (!item.is_read) {
      const ok = await markAsRead(item);
      if (!ok) {
        return;
      }
    }

    if (item.entity_type === "ISSUE" && item.entity_id) {
      setIsOpen(false);
      navigate(`/issues?issueId=${item.entity_id}`);
      return;
    }

    if (item.entity_type === "CHAT_MESSAGE" && item.channel_id) {
      setIsOpen(false);
      const params = new URLSearchParams({
        channelId: String(item.channel_id),
        messageId: String(item.entity_id),
      });
      if (item.parent_message_id) {
        params.set("threadParentId", String(item.parent_message_id));
      }
      navigate(`/chat?${params.toString()}`);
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

            <button
              type="button"
              className="notification-read-all-button"
              onClick={() => void markAllAsRead()}
              disabled={unreadCount === 0 || isMarkingAll}
            >
              모두 읽음
            </button>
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
