import axios from "axios";
import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";

import {
  createIssue,
  getIssueApplications,
  getIssues,
  getIssueUsers,
} from "../api/issue";
import IssueDetailPanel from "../components/IssueDetailPanel";
import type {
  IssueApplicationOption,
  IssueCreateRequest,
  IssueListFilters,
  IssueListItem,
  IssuePriorityCode,
  IssueStatusCode,
  IssueTypeCode,
  IssueUserOption,
} from "../types/issue";

// TODO: JWT 기반 로그인 사용자 정보 연동 전 임시 하드코딩
// LeavePage.tsx와 동일하게 기본 테스트 사원(홍길동, id=3)을 사용
const CURRENT_REPORTER_ID = 3;

// 공통코드 조회 API 미도입 단계이므로 백엔드 common_codes.code 값 기준 상수 정의
const ISSUE_TYPE_OPTIONS: { code: IssueTypeCode; name: string }[] = [
  { code: "BUG", name: "버그" },
  { code: "IMPROVEMENT", name: "개선" },
  { code: "FEATURE", name: "기능 요청" },
  { code: "INQUIRY", name: "문의" },
];

const ISSUE_STATUS_OPTIONS: { code: IssueStatusCode; name: string }[] = [
  { code: "OPEN", name: "접수" },
  { code: "IN_PROGRESS", name: "진행중" },
  { code: "IN_REVIEW", name: "검토중" },
  { code: "RESOLVED", name: "해결" },
  { code: "CLOSED", name: "종료" },
  { code: "HOLD", name: "보류" },
];

const ISSUE_PRIORITY_OPTIONS: { code: IssuePriorityCode; name: string }[] = [
  { code: "LOW", name: "낮음" },
  { code: "MEDIUM", name: "보통" },
  { code: "HIGH", name: "높음" },
  { code: "URGENT", name: "긴급" },
];

function extractErrorMessage(
  error: unknown,
  fallbackMessage: string
): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;

    if (typeof detail === "string" && detail.trim().length > 0) {
      return detail;
    }
  }

  return fallbackMessage;
}

function formatDateTime(value: string): string {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return value;
  }

  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  const hours = String(date.getHours()).padStart(2, "0");
  const minutes = String(date.getMinutes()).padStart(2, "0");

  return `${year}-${month}-${day} ${hours}:${minutes}`;
}

export default function IssuesPage() {
  const [applications, setApplications] = useState<IssueApplicationOption[]>(
    []
  );
  const [users, setUsers] = useState<IssueUserOption[]>([]);
  const [issues, setIssues] = useState<IssueListItem[]>([]);
  const [searchParams, setSearchParams] = useSearchParams();

  const rawIssueId = searchParams.get("issueId");
  const parsedIssueId =
    rawIssueId && /^\d+$/.test(rawIssueId) ? Number(rawIssueId) : null;
  const selectedIssueId =
    parsedIssueId !== null && parsedIssueId > 0 ? parsedIssueId : null;

  const handleSelectIssue = (issueId: number | null) => {
    if (issueId === null) {
      setSearchParams({});
      return;
    }

    setSearchParams({ issueId: String(issueId) });
  };

  const [isLoadingOptions, setIsLoadingOptions] = useState(true);
  const [isLoadingList, setIsLoadingList] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const [optionsErrorMessage, setOptionsErrorMessage] = useState("");
  const [listErrorMessage, setListErrorMessage] = useState("");
  const [formErrorMessage, setFormErrorMessage] = useState("");
  const [successMessage, setSuccessMessage] = useState("");

  // Create form state
  const [applicationId, setApplicationId] = useState<string>("");
  const [issueType, setIssueType] = useState<IssueTypeCode>("BUG");
  const [priority, setPriority] = useState<IssuePriorityCode>("MEDIUM");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [assigneeId, setAssigneeId] = useState<string>("");
  const [dueDate, setDueDate] = useState("");

  // List filter state
  const [statusFilter, setStatusFilter] = useState<"" | IssueStatusCode>("");
  const [typeFilter, setTypeFilter] = useState<"" | IssueTypeCode>("");
  const [priorityFilter, setPriorityFilter] = useState<"" | IssuePriorityCode>(
    ""
  );
  const [assigneeFilter, setAssigneeFilter] = useState<string>("");

  const buildCurrentFilters = (): IssueListFilters => ({
    status: statusFilter || undefined,
    issue_type: typeFilter || undefined,
    priority: priorityFilter || undefined,
    assignee_id: assigneeFilter ? Number(assigneeFilter) : undefined,
  });

  useEffect(() => {
    let cancelled = false;

    const loadReferenceOptions = async () => {
      try {
        const [appList, userList] = await Promise.all([
          getIssueApplications(),
          getIssueUsers(),
        ]);

        if (!cancelled) {
          setApplications(appList);
          setUsers(userList);

          if (appList.length > 0) {
            setApplicationId((prev) => prev || String(appList[0].id));
          }
        }
      } catch (error) {
        if (!cancelled) {
          setOptionsErrorMessage(
            extractErrorMessage(
              error,
              "프로그램 및 사용자 목록을 불러오지 못했습니다."
            )
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoadingOptions(false);
        }
      }
    };

    void loadReferenceOptions();

    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;

    const loadIssues = async () => {
      try {
        const data = await getIssues({
          status: statusFilter || undefined,
          issue_type: typeFilter || undefined,
          priority: priorityFilter || undefined,
          assignee_id: assigneeFilter ? Number(assigneeFilter) : undefined,
        });

        if (!cancelled) {
          setIssues(data);
          setListErrorMessage("");
        }
      } catch (error) {
        if (!cancelled) {
          setListErrorMessage(
            extractErrorMessage(error, "이슈 목록을 불러오지 못했습니다.")
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoadingList(false);
        }
      }
    };

    void loadIssues();

    return () => {
      cancelled = true;
    };
  }, [statusFilter, typeFilter, priorityFilter, assigneeFilter]);

  const hasActiveFilter = Boolean(
    statusFilter || typeFilter || priorityFilter || assigneeFilter
  );

  const handleResetFilters = () => {
    setIsLoadingList(true);
    setStatusFilter("");
    setTypeFilter("");
    setPriorityFilter("");
    setAssigneeFilter("");
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    setFormErrorMessage("");
    setSuccessMessage("");

    if (!applicationId) {
      setFormErrorMessage("대상 프로그램을 선택해주세요.");
      return;
    }

    if (!title.trim() || !description.trim()) {
      setFormErrorMessage("제목과 설명을 모두 입력해주세요.");
      return;
    }

    setIsSubmitting(true);

    try {
      const payload: IssueCreateRequest = {
        application_id: Number(applicationId),
        issue_type: issueType,
        priority,
        title: title.trim(),
        description: description.trim(),
        reporter_id: CURRENT_REPORTER_ID,
        assignee_id: assigneeId ? Number(assigneeId) : null,
        due_date: dueDate || null,
      };

      const created = await createIssue(payload);

      setSuccessMessage(`이슈가 등록되었습니다. (${created.issue_no})`);
      setTitle("");
      setDescription("");
      setAssigneeId("");
      setDueDate("");

      setIsLoadingList(true);
      const updatedIssues = await getIssues(buildCurrentFilters());
      setIssues(updatedIssues);
      setListErrorMessage("");
    } catch (error) {
      setFormErrorMessage(
        extractErrorMessage(error, "이슈 등록에 실패했습니다.")
      );
    } finally {
      setIsSubmitting(false);
      setIsLoadingList(false);
    }
  };

  return (
    <div className="issue-page">
      <div className="issue-page-header">
        <div>
          <h1>이슈 관리</h1>
          <p>
            사내 프로그램 버그, 개선 및 기능 요청을 등록하고 목록을 조회할 수
            있습니다.
          </p>
        </div>
      </div>

      {optionsErrorMessage && (
        <div className="issue-error" role="alert">
          {optionsErrorMessage}
        </div>
      )}

      <div className="issue-card">
        <h2>이슈 등록</h2>

        <form className="issue-form" onSubmit={handleSubmit}>
          <div className="issue-form-grid">
            <label>
              <span>프로그램</span>
              <select
                value={applicationId}
                onChange={(event) => setApplicationId(event.target.value)}
                disabled={isLoadingOptions || applications.length === 0}
                required
              >
                {applications.length === 0 ? (
                  <option value="">프로그램 불러오는 중...</option>
                ) : (
                  applications.map((app) => (
                    <option key={app.id} value={app.id}>
                      {app.name}
                    </option>
                  ))
                )}
              </select>
            </label>

            <label>
              <span>이슈 유형</span>
              <select
                value={issueType}
                onChange={(event) =>
                  setIssueType(event.target.value as IssueTypeCode)
                }
              >
                {ISSUE_TYPE_OPTIONS.map((option) => (
                  <option key={option.code} value={option.code}>
                    {option.name}
                  </option>
                ))}
              </select>
            </label>

            <label>
              <span>우선순위</span>
              <select
                value={priority}
                onChange={(event) =>
                  setPriority(event.target.value as IssuePriorityCode)
                }
              >
                {ISSUE_PRIORITY_OPTIONS.map((option) => (
                  <option key={option.code} value={option.code}>
                    {option.name}
                  </option>
                ))}
              </select>
            </label>

            <label>
              <span>담당자 (선택)</span>
              <select
                value={assigneeId}
                onChange={(event) => setAssigneeId(event.target.value)}
                disabled={isLoadingOptions}
              >
                <option value="">미배정</option>
                {users.map((user) => (
                  <option key={user.id} value={user.id}>
                    {user.name} ({user.employee_no})
                  </option>
                ))}
              </select>
            </label>

            <label>
              <span>완료 예정일 (선택)</span>
              <input
                type="date"
                value={dueDate}
                onChange={(event) => setDueDate(event.target.value)}
              />
            </label>
          </div>

          <label>
            <span>제목</span>
            <input
              type="text"
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="이슈 제목을 입력하세요."
              maxLength={200}
              required
            />
          </label>

          <label>
            <span>설명</span>
            <textarea
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="발생 현상, 재현 방법 또는 요청 내용을 입력하세요."
              rows={4}
              required
            />
          </label>

          {formErrorMessage && (
            <div className="issue-error" role="alert">
              {formErrorMessage}
            </div>
          )}

          {successMessage && (
            <div className="issue-success" role="status">
              {successMessage}
            </div>
          )}

          <div className="issue-form-actions">
            <button
              type="submit"
              className="issue-submit-button"
              disabled={isSubmitting || isLoadingOptions}
            >
              {isSubmitting ? "등록 중..." : "이슈 등록"}
            </button>
          </div>
        </form>
      </div>

      <div className="issue-card">
        <div className="issue-list-header">
          <div>
            <h2>이슈 목록</h2>
            <span className="issue-list-count">총 {issues.length}건</span>
          </div>

          {hasActiveFilter && (
            <button
              type="button"
              className="issue-reset-button"
              onClick={handleResetFilters}
            >
              필터 초기화
            </button>
          )}
        </div>

        <div className="issue-filter-bar">
          <label>
            <span>상태</span>
            <select
              aria-label="상태 필터"
              value={statusFilter}
              onChange={(event) => {
                setIsLoadingList(true);
                setStatusFilter(event.target.value as "" | IssueStatusCode);
              }}
            >
              <option value="">전체</option>
              {ISSUE_STATUS_OPTIONS.map((option) => (
                <option key={option.code} value={option.code}>
                  {option.name}
                </option>
              ))}
            </select>
          </label>

          <label>
            <span>유형</span>
            <select
              aria-label="유형 필터"
              value={typeFilter}
              onChange={(event) => {
                setIsLoadingList(true);
                setTypeFilter(event.target.value as "" | IssueTypeCode);
              }}
            >
              <option value="">전체</option>
              {ISSUE_TYPE_OPTIONS.map((option) => (
                <option key={option.code} value={option.code}>
                  {option.name}
                </option>
              ))}
            </select>
          </label>

          <label>
            <span>우선순위</span>
            <select
              aria-label="우선순위 필터"
              value={priorityFilter}
              onChange={(event) => {
                setIsLoadingList(true);
                setPriorityFilter(event.target.value as "" | IssuePriorityCode);
              }}
            >
              <option value="">전체</option>
              {ISSUE_PRIORITY_OPTIONS.map((option) => (
                <option key={option.code} value={option.code}>
                  {option.name}
                </option>
              ))}
            </select>
          </label>

          <label>
            <span>담당자</span>
            <select
              aria-label="담당자 필터"
              value={assigneeFilter}
              onChange={(event) => {
                setIsLoadingList(true);
                setAssigneeFilter(event.target.value);
              }}
            >
              <option value="">전체</option>
              {users.map((user) => (
                <option key={user.id} value={user.id}>
                  {user.name}
                </option>
              ))}
            </select>
          </label>
        </div>

        {listErrorMessage && (
          <div className="issue-error" role="alert">
            {listErrorMessage}
          </div>
        )}

        {isLoadingList ? (
          <div className="issue-message">이슈 목록을 불러오는 중입니다.</div>
        ) : issues.length === 0 ? (
          <div className="issue-empty">조건에 맞는 이슈가 없습니다.</div>
        ) : (
          <div className="issue-table-wrapper">
            <table className="issue-table">
              <thead>
                <tr>
                  <th>이슈 번호</th>
                  <th>유형</th>
                  <th>제목</th>
                  <th>상태</th>
                  <th>우선순위</th>
                  <th>프로그램</th>
                  <th>등록자</th>
                  <th>담당자</th>
                  <th>등록일</th>
                </tr>
              </thead>
              <tbody>
                {issues.map((issue) => (
                  <tr
                    key={issue.id}
                    className={`issue-table-row ${
                      selectedIssueId === issue.id ? "selected" : ""
                    }`}
                    onClick={() => handleSelectIssue(issue.id)}
                  >
                    <td className="issue-no-cell">{issue.issue_no}</td>
                    <td>
                      <span
                        className={`issue-badge type-${issue.issue_type_code.toLowerCase()}`}
                      >
                        {issue.issue_type_name}
                      </span>
                    </td>
                    <td className="issue-title-cell">{issue.title}</td>
                    <td>
                      <span
                        className={`issue-badge status-${issue.status_code.toLowerCase()}`}
                      >
                        {issue.status_name}
                      </span>
                    </td>
                    <td>
                      <span
                        className={`issue-badge priority-${issue.priority_code.toLowerCase()}`}
                      >
                        {issue.priority_name}
                      </span>
                    </td>
                    <td>{issue.application_name}</td>
                    <td>{issue.reporter_name}</td>
                    <td>{issue.assignee_name ?? "미배정"}</td>
                    <td className="issue-date-cell">
                      {formatDateTime(issue.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {selectedIssueId !== null && (
        <IssueDetailPanel
          key={selectedIssueId}
          issueId={selectedIssueId}
          currentUserId={CURRENT_REPORTER_ID}
          onClose={() => handleSelectIssue(null)}
        />
      )}
    </div>
  );
}
