import { apiClient } from "./client";
import type {
  IssueApplicationOption,
  IssueCommentCreateRequest,
  IssueCommentItem,
  IssueCommonCodeOption,
  IssueCreateRequest,
  IssueDetailResponse,
  IssueHistoryItem,
  IssueListFilters,
  IssueListItem,
  IssueUpdateRequest,
  IssueUserOption,
} from "../types/issue";

export async function createIssue(
  payload: IssueCreateRequest
): Promise<IssueDetailResponse> {
  const response = await apiClient.post<IssueDetailResponse>(
    "/api/issues",
    payload
  );

  return response.data;
}

export async function getIssues(
  filters?: IssueListFilters
): Promise<IssueListItem[]> {
  const params: Record<string, string | number> = {};

  if (filters?.status) {
    params.status = filters.status;
  }

  if (filters?.issue_type) {
    params.issue_type = filters.issue_type;
  }

  if (filters?.priority) {
    params.priority = filters.priority;
  }

  if (filters?.assignee_id !== undefined) {
    params.assignee_id = filters.assignee_id;
  }

  if (filters?.reporter_id !== undefined) {
    params.reporter_id = filters.reporter_id;
  }

  if (filters?.application_id !== undefined) {
    params.application_id = filters.application_id;
  }

  const response = await apiClient.get<IssueListItem[]>(
    "/api/issues",
    { params }
  );

  return response.data;
}

export async function getIssue(
  issueId: number
): Promise<IssueDetailResponse> {
  const response = await apiClient.get<IssueDetailResponse>(
    `/api/issues/${issueId}`
  );

  return response.data;
}

export async function updateIssue(
  issueId: number,
  payload: IssueUpdateRequest
): Promise<IssueDetailResponse> {
  const response = await apiClient.patch<IssueDetailResponse>(
    `/api/issues/${issueId}`,
    payload
  );

  return response.data;
}

export async function getIssueCommonCodes(
  groupCode: "ISSUE_TYPE" | "ISSUE_STATUS" | "ISSUE_PRIORITY"
): Promise<IssueCommonCodeOption[]> {
  const response = await apiClient.get<IssueCommonCodeOption[]>(
    `/api/common-codes/${groupCode}`
  );

  return response.data;
}

export async function getIssueComments(
  issueId: number
): Promise<IssueCommentItem[]> {
  const response = await apiClient.get<IssueCommentItem[]>(
    `/api/issues/${issueId}/comments`
  );

  return response.data;
}

export async function createIssueComment(
  issueId: number,
  payload: IssueCommentCreateRequest
): Promise<IssueCommentItem> {
  const response = await apiClient.post<IssueCommentItem>(
    `/api/issues/${issueId}/comments`,
    payload
  );

  return response.data;
}

export async function getIssueHistories(
  issueId: number
): Promise<IssueHistoryItem[]> {
  const response = await apiClient.get<IssueHistoryItem[]>(
    `/api/issues/${issueId}/histories`
  );

  return response.data;
}

export async function getIssueUsers(): Promise<IssueUserOption[]> {
  const response = await apiClient.get<IssueUserOption[]>("/api/users");

  return response.data;
}

export async function getIssueApplications(): Promise<
  IssueApplicationOption[]
> {
  const response = await apiClient.get<IssueApplicationOption[]>(
    "/api/applications"
  );

  return response.data;
}
