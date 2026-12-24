import axios from "axios";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";

import {
  createIssue,
  getIssueApplications,
  getIssueCommonCodes,
  getIssues,
  getIssueUsers,
} from "../api/issue";
import IssueDetailPanel from "../components/IssueDetailPanel";
import type {
  IssueApplicationOption,
  IssueCommonCodeOption,
  IssueCreateRequest,
  IssueListFilters,
  IssueListItem,
  IssuePriorityCode,
  IssueStatusCode,
  IssueTypeCode,
  IssueUserOption,
} from "../types/issue";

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
  const [issueTypeOptions, setIssueTypeOptions] = useState<
    IssueCommonCodeOption[]
  >([]);
  const [issueStatusOptions, setIssueStatusOptions] = useState<
    IssueCommonCodeOption[]
  >([]);
  const [issuePriorityOptions, setIssuePriorityOptions] = useState<
    IssueCommonCodeOption[]
  >([]);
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

  const buildCurrentFilters = useCallback(
    (): IssueListFilters => ({
      status: statusFilter || undefined,
      issue_type: typeFilter || undefined,
      priority: priorityFilter || undefined,
      assignee_id: assigneeFilter ? Number(assigneeFilter) : undefined,
    }),
    [statusFilter, typeFilter, priorityFilter, assigneeFilter]
  );

  useEffect(() => {
    let cancelled = false;

    const loadReferenceOptions = async () => {
      try {
        const [appList, userList, typeCodes, statusCodes, priorityCodes] =
          await Promise.all([
            getIssueApplications(),
            getIssueUsers(),
            getIssueCommonCodes("ISSUE_TYPE"),
            getIssueCommonCodes("ISSUE_STATUS"),
            getIssueCommonCodes("ISSUE_PRIORITY"),
          ]);

        if (!cancelled) {
          setApplications(appList);
          setUsers(userList.filter((u) => u.is_active));
          setIssueTypeOptions(typeCodes);
          setIssueStatusOptions(statusCodes);
          setIssuePriorityOptions(priorityCodes);

          if (appList.length > 0) {
            setApplicationId((prev) => prev || String(appList[0].id));
          }
          if (typeCodes.length > 0) {
            setIssueType(
              (prev) =>
                (typeCodes.some((c) => c.code === prev)
                  ? prev
                  : typeCodes[0].code) as IssueTypeCode
            );
          }
          if (priorityCodes.length > 0) {
            setPriority(
              (prev) =>
                (priorityCodes.some((c) => c.code === prev)
                  ? prev
                  : priorityCodes[0].code) as IssuePriorityCode
            );
          }
        }
      } catch (error) {
        if (!cancelled) {
          setOptionsErrorMessage(
            extractErrorMessage(
              error,
              "프로그램, 사용자 및 공통코드 목록을 불러오지 못했습니다."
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
        const data = await getIssues(buildCurrentFilters());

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
  }, [buildCurrentFilters]);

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

  const handleIssueUpdated = useCallback(async () => {
    try {
      const refreshed = await getIssues(buildCurrentFilters());
      setIssues(refreshed);
      setListErrorMessage("");
    } catch (error) {
      setListErrorMessage(
        extractErrorMessage(error, "이슈 목록을 갱신하지 못했습니다.")
      );
    }
  }, [buildCurrentFilters]);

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

  const isSelectedIssueVisibleInList =
    selectedIssueId === null ||
    issues.some((item) => item.id === selectedIssueId);

  return (
    <div className="issue-page">
      <div className="issue-page-header">
        <div>
          <h1>이슈 관리</h1>
          <p>
            사내 프로그램 버그, 개선 및 기능 요청을 등록하고 상태·담당자·우선순위를
            관리할 수 있습니다.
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
                disabled={isLoadingOptions || issueTypeOptions.length === 0}
              >
                {issueTypeOptions.map((option) => (
                  <option key={option.id} value={option.code}>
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
                disabled={isLoadingOptions || issuePriorityOptions.length === 0}
              >
                {issuePriorityOptions.map((option) => (
                  <option key={option.id} value={option.code}>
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
              {issueStatusOptions.map((option) => (
                <option key={option.id} value={option.code}>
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
              {issueTypeOptions.map((option) => (
                <option key={option.id} value={option.code}>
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
              {issuePriorityOptions.map((option) => (
                <option key={option.id} value={option.code}>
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
          statusOptions={issueStatusOptions}
          priorityOptions={issuePriorityOptions}
          users={users}
          excludedByCurrentFilter={
            hasActiveFilter && !isLoadingList && !isSelectedIssueVisibleInList
          }
          onIssueUpdated={handleIssueUpdated}
          onClose={() => handleSelectIssue(null)}
        />
      )}
    </div>
  );
}
