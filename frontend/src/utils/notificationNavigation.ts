import type { NotificationItem } from "../types/notification";

export const REALTIME_ALERT_NOTIFICATION_TYPES = new Set<string>([
  "ISSUE_MENTION",
  "CHAT_MENTION",
]);

export function isRealtimeAlertNotification(item: NotificationItem): boolean {
  return REALTIME_ALERT_NOTIFICATION_TYPES.has(item.notification_type);
}

export function getNotificationTargetPath(
  item: NotificationItem
): string | null {
  if (item.entity_type === "ISSUE" && item.entity_id) {
    return `/issues?issueId=${item.entity_id}`;
  }

  if (item.entity_type === "CHAT_MESSAGE" && item.channel_id) {
    const params = new URLSearchParams({
      channelId: String(item.channel_id),
      messageId: String(item.entity_id),
    });
    if (item.parent_message_id) {
      params.set("threadParentId", String(item.parent_message_id));
    }
    return `/chat?${params.toString()}`;
  }

  return null;
}

export function formatNotificationTime(value: string): string {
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
