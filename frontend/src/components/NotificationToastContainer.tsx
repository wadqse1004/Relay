import type { FocusEvent } from "react";

import { useNotificationCenter } from "../hooks/useNotificationCenter";
import type { NotificationItem } from "../types/notification";
import {
  formatNotificationTime,
  getNotificationTargetPath,
} from "../utils/notificationNavigation";

function getToastTypeLabel(item: NotificationItem): string {
  if (item.notification_type === "CHAT_MENTION") {
    return item.parent_message_id ? "스레드 멘션" : "채팅 멘션";
  }
  if (item.notification_type === "ISSUE_MENTION") {
    return "이슈 멘션";
  }
  return item.notification_type_name || "알림";
}

function getToastActionLabel(item: NotificationItem): string {
  if (item.entity_type === "CHAT_MESSAGE") {
    return item.parent_message_id ? "스레드 확인하기" : "메시지 확인하기";
  }
  if (item.entity_type === "ISSUE") {
    return "이슈 확인하기";
  }
  return "확인하기";
}

function ToastTypeIcon({ notificationType }: { notificationType: string }) {
  if (notificationType === "CHAT_MENTION") {
    return (
      <svg
        width="16"
        height="16"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
      </svg>
    );
  }

  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <circle cx="12" cy="12" r="10" />
      <line x1="12" y1="8" x2="12" y2="12" />
      <line x1="12" y1="16" x2="12.01" y2="16" />
    </svg>
  );
}

export default function NotificationToastContainer() {
  const { toasts, dismissToast, pauseToast, resumeToast, clickToast } =
    useNotificationCenter();

  if (toasts.length === 0) {
    return null;
  }

  const handleCardBlur = (
    notificationId: number,
    event: FocusEvent<HTMLElement>
  ) => {
    const nextTarget = event.relatedTarget as Node | null;
    if (nextTarget && event.currentTarget.contains(nextTarget)) {
      return;
    }
    resumeToast(notificationId);
  };

  return (
    <section
      className="notification-toast-region"
      aria-label="실시간 알림"
      aria-live="polite"
      aria-atomic="false"
    >
      {toasts.map((entry) => {
        const { notification, isExiting, isPaused } = entry;
        const targetPath = getNotificationTargetPath(notification);
        const typeKind =
          notification.notification_type === "CHAT_MENTION" ? "chat" : "issue";

        return (
          <article
            key={notification.id}
            role="status"
            data-testid={`notification-toast-${notification.id}`}
            data-notification-id={notification.id}
            data-notification-type={notification.notification_type}
            className={`notification-toast-card type-${typeKind}${
              isExiting ? " exiting" : ""
            }${isPaused ? " paused" : ""}`}
            onMouseEnter={() => pauseToast(notification.id)}
            onMouseLeave={() => resumeToast(notification.id)}
            onFocus={() => pauseToast(notification.id)}
            onBlur={(event) => handleCardBlur(notification.id, event)}
          >
            <div className={`notification-toast-icon type-${typeKind}`}>
              <ToastTypeIcon notificationType={notification.notification_type} />
            </div>

            <div className="notification-toast-body">
              <div className="notification-toast-meta">
                <span className="notification-toast-badge">
                  {getToastTypeLabel(notification)}
                </span>
                <time
                  className="notification-toast-time"
                  dateTime={notification.created_at}
                >
                  {formatNotificationTime(notification.created_at)}
                </time>
              </div>

              <div className="notification-toast-title">
                {notification.title}
              </div>

              <p className="notification-toast-message">
                {notification.message}
              </p>

              {targetPath && (
                <button
                  type="button"
                  className="notification-toast-action"
                  onClick={() => void clickToast(notification)}
                >
                  {getToastActionLabel(notification)}
                </button>
              )}
            </div>

            <button
              type="button"
              className="notification-toast-close"
              aria-label="알림 닫기"
              title="닫기"
              onClick={() => dismissToast(notification.id)}
            >
              ×
            </button>
          </article>
        );
      })}
    </section>
  );
}
