import type { MentionInput } from "./mention";

export type IssueTypeCode =
  | "BUG"
  | "IMPROVEMENT"
  | "FEATURE"
  | "INQUIRY";

export type IssueStatusCode =
  | "OPEN"
  | "IN_PROGRESS"
  | "IN_REVIEW"
  | "RESOLVED"
  | "CLOSED"
  | "HOLD";

export type IssuePriorityCode =
  | "LOW"
  | "MEDIUM"
  | "HIGH"
  | "URGENT";

export type IssueCommonCodeOption = {
  id: number;
  code: string;
  name: string;
  description?: string | null;
  sort_order: number;
  is_active: boolean;
};

export type IssueUpdateRequest = {
  status?: IssueStatusCode;
  priority?: IssuePriorityCode;
  assignee_id?: number | null;
};

export type IssueCreateRequest = {
  application_id: number;
  issue_type: IssueTypeCode;
  priority: IssuePriorityCode;
  title: string;
  description: string;
  assignee_id?: number | null;
  due_date?: string | null;
};

export type IssueListFilters = {
  status?: IssueStatusCode;
  issue_type?: IssueTypeCode;
  priority?: IssuePriorityCode;
  assignee_id?: number;
  reporter_id?: number;
  application_id?: number;
};

export type IssueListItem = {
  id: number;
  issue_no: string;

  application_id: number;
  application_code: string;
  application_name: string;

  issue_type_id: number;
  issue_type_code: IssueTypeCode;
  issue_type_name: string;

  status_id: number;
  status_code: IssueStatusCode;
  status_name: string;

  priority_id: number;
  priority_code: IssuePriorityCode;
  priority_name: string;

  title: string;

  reporter_id: number;
  reporter_name: string;

  assignee_id: number | null;
  assignee_name: string | null;

  due_date: string | null;
  resolved_at: string | null;
  closed_at: string | null;

  is_active: boolean;
  created_at: string;
  updated_at: string;
};

export type IssueDetailResponse = IssueListItem & {
  description: string;
  created_by: number | null;
  updated_by: number | null;
};

export type IssueCommentCreateRequest = {
  content: string;
  is_internal?: boolean;
  mentions?: MentionInput[];
};

export type IssueCommentItem = {
  id: number;
  issue_id: number;
  author_id: number;
  author_name: string;
  content: string;
  is_internal: boolean;
  is_active: boolean;
  mentioned_user_ids?: number[];
  created_at: string;
  updated_at: string;
};

export type IssueHistoryItem = {
  id: number;
  issue_id: number;
  actor_id: number | null;
  actor_name: string | null;
  action: string;
  field_name: string | null;
  before_value: string | null;
  after_value: string | null;
  comment: string | null;
  created_at: string;
};

export type IssueUserOption = {
  id: number;
  employee_no: string;
  email: string;
  name: string;
  is_active: boolean;
};

export type IssueApplicationOption = {
  id: number;
  code: string;
  name: string;
  description: string | null;
  is_active: boolean;
};
