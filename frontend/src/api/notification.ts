import { apiClient } from "./client";
import type {
  NotificationItem,
  NotificationListParams,
  NotificationReadAllResponse,
  NotificationReadResponse,
} from "../types/notification";

export async function getNotifications(
  params: NotificationListParams
): Promise<NotificationItem[]> {
  const response = await apiClient.get<NotificationItem[]>(
    "/api/notifications",
    {
      params: {
        recipient_id: params.recipient_id,
        unread_only: params.unread_only ?? false,
        limit: params.limit ?? 20,
      },
    }
  );

  return response.data;
}

export async function markNotificationRead(
  notificationId: number,
  recipientId: number
): Promise<NotificationReadResponse> {
  const response = await apiClient.patch<NotificationReadResponse>(
    `/api/notifications/${notificationId}/read`,
    null,
    {
      params: {
        recipient_id: recipientId,
      },
    }
  );

  return response.data;
}

export async function markAllNotificationsRead(
  recipientId: number
): Promise<NotificationReadAllResponse> {
  const response = await apiClient.patch<NotificationReadAllResponse>(
    "/api/notifications/read-all",
    null,
    {
      params: {
        recipient_id: recipientId,
      },
    }
  );

  return response.data;
}
