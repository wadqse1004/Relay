import { apiClient } from "./client";
import type {
  AuthUser,
  LoginRequest,
  LoginResponse,
} from "../types/auth";

export async function loginApi(
  payload: LoginRequest
): Promise<LoginResponse> {
  const response = await apiClient.post<LoginResponse>(
    "/api/auth/login",
    payload
  );

  return response.data;
}

export async function getMeApi(): Promise<AuthUser> {
  const response = await apiClient.get<AuthUser>("/api/auth/me");

  return response.data;
}
