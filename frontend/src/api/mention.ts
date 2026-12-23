import { apiClient } from "./client";
import type { MentionTargetItem } from "../types/mention";

export async function searchMentionTargets(
  query: string,
  currentUserId?: number,
  limit = 10
): Promise<MentionTargetItem[]> {
  const params: Record<string, string | number> = {
    q: query,
    limit,
  };

  if (currentUserId !== undefined) {
    params.current_user_id = currentUserId;
  }

  const response = await apiClient.get<MentionTargetItem[]>(
    "/api/mentions/targets",
    { params }
  );

  return response.data;
}
