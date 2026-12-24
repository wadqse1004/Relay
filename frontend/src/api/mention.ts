import { apiClient } from "./client";
import type { MentionTargetItem } from "../types/mention";

export async function searchMentionTargets(
  query: string,
  limit = 10
): Promise<MentionTargetItem[]> {
  const params: Record<string, string | number> = {
    q: query,
    limit,
  };

  const response = await apiClient.get<MentionTargetItem[]>(
    "/api/mentions/targets",
    { params }
  );

  return response.data;
}
