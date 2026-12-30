import { apiClient } from "./client";
import type { UserDirectoryItem } from "../types/user";

export async function getUserDirectory(): Promise<UserDirectoryItem[]> {
  const response = await apiClient.get<UserDirectoryItem[]>(
    "/api/users/directory"
  );
  return response.data;
}
