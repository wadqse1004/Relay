import { apiClient } from "./client";
import type {
  NotificationItem,
  NotificationListParams,
  NotificationReadAllResponse,
  NotificationReadResponse,
  NotificationUnreadCountResponse,
} from "../types/notification";

export async function getNotifications(
  params?: NotificationListParams
): Promise<NotificationItem[]> {
  const response = await apiClient.get<NotificationItem[]>(
    "/api/notifications",
    {
      params: {
        unread_only: params?.unread_only ?? false,
        limit: params?.limit ?? 20,
      },
    }
  );

  return response.data;
}

export async function getUnreadNotificationCount(): Promise<NotificationUnreadCountResponse> {
  const response = await apiClient.get<NotificationUnreadCountResponse>(
    "/api/notifications/unread-count"
  );

  return response.data;
}

export async function markNotificationRead(
  notificationId: number
): Promise<NotificationReadResponse> {
  const response = await apiClient.patch<NotificationReadResponse>(
    `/api/notifications/${notificationId}/read`
  );

  return response.data;
}

export async function markAllNotificationsRead(): Promise<NotificationReadAllResponse> {
  const response = await apiClient.patch<NotificationReadAllResponse>(
    "/api/notifications/read-all"
  );

  return response.data;
}
