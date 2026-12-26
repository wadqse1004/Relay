import { apiClient } from "./client";
import type {
  PresenceSnapshotItem,
  PresenceSnapshotResponse,
} from "../types/presence";

export async function getPresenceSnapshot(
  userIds?: number[]
): Promise<PresenceSnapshotResponse> {
  const params =
    userIds && userIds.length > 0 ? { user_ids: userIds.join(",") } : undefined;
  const response = await apiClient.get<PresenceSnapshotResponse>(
    "/api/presence",
    { params }
  );
  return response.data;
}

export async function getUserPresenceApi(
  userId: number
): Promise<PresenceSnapshotItem> {
  const response = await apiClient.get<PresenceSnapshotItem>(
    `/api/presence/${userId}`
  );
  return response.data;
}
