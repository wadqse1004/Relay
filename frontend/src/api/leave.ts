import { apiClient } from "./client";
import type {
  LeaveBalance,
  LeaveRequestCreate,
  LeaveRequestListItem,
  LeaveRequestResponse,
  LeaveTypeOption,
} from "../types/leave";

export async function getLeaveTypes(): Promise<LeaveTypeOption[]> {
  const response = await apiClient.get<LeaveTypeOption[]>(
    "/api/common-codes/LEAVE_TYPE"
  );

  return response.data;
}

export async function createLeaveRequest(
  payload: LeaveRequestCreate
): Promise<LeaveRequestResponse> {
  const response = await apiClient.post<LeaveRequestResponse>(
    "/api/leaves",
    payload
  );

  return response.data;
}

export async function getLeaveBalance(
  year: number
): Promise<LeaveBalance> {
  const response = await apiClient.get<LeaveBalance>(
    "/api/leaves/balance",
    {
      params: {
        year,
      },
    }
  );

  return response.data;
}

export async function getLeaveRequests(): Promise<LeaveRequestListItem[]> {
  const response = await apiClient.get<LeaveRequestListItem[]>(
    "/api/leaves"
  );

  return response.data;
}
