import axios from "axios";
import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
  type KeyboardEvent,
} from "react";

import {
  createIssueComment,
  getIssue,
  getIssueComments,
  getIssueHistories,
  updateIssue,
} from "../api/issue";
import { searchMentionTargets } from "../api/mention";
import { useAuth } from "../hooks/useAuth";
import type {
  IssueCommentItem,
  IssueCommonCodeOption,
  IssueDetailResponse,
  IssueHistoryItem,
  IssuePriorityCode,
  IssueStatusCode,
  IssueUpdateRequest,
  IssueUserOption,
} from "../types/issue";
import type {
  MentionTargetItem,
  MentionTargetType,
} from "../types/mention";
import {
  extractUniqueMentionInputs,
  insertTrackedMention,
  reconcileTrackedMentions,
  type TrackedMention,
} from "../utils/mentionTracker";

type IssueDetailPanelProps = {
  issueId: number;
  statusOptions: IssueCommonCodeOption[];
  priorityOptions: IssueCommonCodeOption[];
  users: IssueUserOption[];
  excludedByCurrentFilter?: boolean;
  onIssueUpdated?: (updated: IssueDetailResponse) => Promise<void> | void;
  onClose: () => void;
};

type MentionTrigger = {
  start: number;
  end: number;
  query: string;
};

const HISTORY_ACTION_LABELS: Record<string, string> = {
  CREATE: "이슈 등록",
  ASSIGN: "담당자 배정",
  STATUS_CHANGE: "상태 변경",
  PRIORITY_CHANGE: "우선순위 변경",
  UPDATE: "정보 수정",
};

const MENTION_TYPE_LABELS: Record<MentionTargetType, string> = {
  USER: "USER",
  DEPARTMENT: "DEPARTMENT",
  ALL: "ALL",
};

const ALLOWED_STATUS_TRANSITIONS: Record<IssueStatusCode, IssueStatusCode[]> = {
  OPEN: ["IN_PROGRESS", "HOLD", "CLOSED"],
  IN_PROGRESS: ["OPEN", "IN_REVIEW", "RESOLVED", "HOLD"],
  IN_REVIEW: ["IN_PROGRESS", "RESOLVED", "HOLD"],
  RESOLVED: ["CLOSED", "IN_PROGRESS", "OPEN"],
  HOLD: ["OPEN", "IN_PROGRESS", "CLOSED"],
  CLOSED: ["OPEN"],
};

function findMentionTrigger(
  value: string,
  cursorPosition: number
): MentionTrigger | null {
  const beforeCursor = value.slice(0, cursorPosition);
  const match = beforeCursor.match(/(?:^|\s)@([^\s@]*)$/);

  if (!match) {
    return null;
  }

  const query = match[1];
  const start = cursorPosition - query.length - 1;

  return {
    start,
    end: cursorPosition,
    query,
  };
}

function getMentionKey(
  targetType: MentionTargetType,
  targetId: number | null
): string {
  return `${targetType}:${targetId ?? "ALL"}`;
}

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

export default function IssueDetailPanel({
  issueId,
  statusOptions,
  priorityOptions,
  users,
  excludedByCurrentFilter = false,
  onIssueUpdated,
  onClose,
}: IssueDetailPanelProps) {
  const { user } = useAuth();
  const userRoles = user?.roles ?? [];

  const canManageIssue = userRoles.some(
    (role) =>
      role === "DEVELOPER" || role === "MANAGER" || role === "SYSTEM_ADMIN"
  );
  const canReopenClosed = userRoles.some(
    (role) => role === "MANAGER" || role === "SYSTEM_ADMIN"
  );
  const canAccessInternal = canManageIssue;

  const [detail, setDetail] = useState<IssueDetailResponse | null>(null);
  const [comments, setComments] = useState<IssueCommentItem[]>([]);
  const [histories, setHistories] = useState<IssueHistoryItem[]>([]);

  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState("");

  // Issue update form state
  const [editStatus, setEditStatus] = useState<IssueStatusCode>("OPEN");
  const [editAssigneeId, setEditAssigneeId] = useState<string>("");
  const [editPriority, setEditPriority] = useState<IssuePriorityCode>("MEDIUM");
  const [isUpdatingIssue, setIsUpdatingIssue] = useState(false);
  const [updateErrorMessage, setUpdateErrorMessage] = useState("");
  const [updateSuccessMessage, setUpdateSuccessMessage] = useState("");

  const [commentInput, setCommentInput] = useState("");
  const [isInternalComment, setIsInternalComment] = useState(false);
  const [isSubmittingComment, setIsSubmittingComment] = useState(false);
  const [commentErrorMessage, setCommentErrorMessage] = useState("");
  const [commentSuccessMessage, setCommentSuccessMessage] = useState("");

  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const [mentionTrigger, setMentionTrigger] = useState<MentionTrigger | null>(
    null
  );
  const [mentionSuggestions, setMentionSuggestions] = useState<
    MentionTargetItem[]
  >([]);
  const [isLoadingMentions, setIsLoadingMentions] = useState(false);
  const [activeMentionIndex, setActiveMentionIndex] = useState(0);
  const [trackedMentions, setTrackedMentions] = useState<TrackedMention[]>([]);

  useEffect(() => {
    let cancelled = false;

    const loadDetailBundle = async () => {
      try {
        const [detailData, commentData, historyData] = await Promise.all([
          getIssue(issueId),
          getIssueComments(issueId),
          getIssueHistories(issueId),
        ]);

        if (!cancelled) {
          setDetail(detailData);
          setEditStatus(detailData.status_code);
          setEditAssigneeId(
            detailData.assignee_id !== null
              ? String(detailData.assignee_id)
              : ""
          );
          setEditPriority(detailData.priority_code);
          setComments(commentData);
          setHistories(historyData);
          setErrorMessage("");
        }
      } catch (error) {
        if (!cancelled) {
          setErrorMessage(
            extractErrorMessage(
              error,
              "이슈 상세 정보를 불러오지 못했습니다."
            )
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    };

    void loadDetailBundle();

    return () => {
      cancelled = true;
    };
  }, [issueId]);

  const mentionQuery = mentionTrigger?.query ?? null;

  useEffect(() => {
    if (mentionQuery === null) {
      return;
    }

    let cancelled = false;

    const loadMentionTargets = async () => {
      try {
        const items = await searchMentionTargets(mentionQuery, 10);

        if (!cancelled) {
          setMentionSuggestions(items);
          setActiveMentionIndex(0);
        }
      } catch {
        if (!cancelled) {
          setMentionSuggestions([]);
        }
      } finally {
        if (!cancelled) {
          setIsLoadingMentions(false);
        }
      }
    };

    void loadMentionTargets();

    return () => {
      cancelled = true;
    };
  }, [mentionQuery]);

  const availableStatusOptions = (() => {
    if (!detail) {
      return statusOptions;
    }

    const currentCode = detail.status_code;
    const allowedNext = ALLOWED_STATUS_TRANSITIONS[currentCode] ?? [];
    const allowedSet = new Set<string>([
      currentCode,
      ...allowedNext.filter(
        (target) =>
          !(currentCode === "CLOSED" && target === "OPEN" && !canReopenClosed)
      ),
    ]);

    return statusOptions.filter((opt) => allowedSet.has(opt.code));
  })();

  const hasIssueChanges = (() => {
    if (!detail) {
      return false;
    }

    const currentAssigneeStr =
      detail.assignee_id !== null ? String(detail.assignee_id) : "";

    return (
      editStatus !== detail.status_code ||
      editAssigneeId !== currentAssigneeStr ||
      editPriority !== detail.priority_code
    );
  })();

  const handleIssueUpdateSubmit = async (
    event: FormEvent<HTMLFormElement>
  ) => {
    event.preventDefault();

    if (!detail || !canManageIssue || isUpdatingIssue || !hasIssueChanges) {
      return;
    }

    setUpdateErrorMessage("");
    setUpdateSuccessMessage("");

    const payload: IssueUpdateRequest = {};

    if (editStatus !== detail.status_code) {
      payload.status = editStatus;
    }

    const nextAssigneeId = editAssigneeId ? Number(editAssigneeId) : null;
    if (nextAssigneeId !== detail.assignee_id) {
      payload.assignee_id = nextAssigneeId;
    }

    if (editPriority !== detail.priority_code) {
      payload.priority = editPriority;
    }

    setIsUpdatingIssue(true);

    try {
      const updated = await updateIssue(detail.id, payload);
      setDetail(updated);
      setEditStatus(updated.status_code);
      setEditAssigneeId(
        updated.assignee_id !== null ? String(updated.assignee_id) : ""
      );
      setEditPriority(updated.priority_code);
      setUpdateSuccessMessage("이슈 정보가 수정되었습니다.");

      const updatedHistories = await getIssueHistories(detail.id);
      setHistories(updatedHistories);

      await onIssueUpdated?.(updated);
    } catch (error) {
      setUpdateErrorMessage(
        extractErrorMessage(error, "이슈 수정에 실패했습니다.")
      );
    } finally {
      setIsUpdatingIssue(false);
    }
  };

  const handleCommentChange = (event: ChangeEvent<HTMLTextAreaElement>) => {
    const nextValue = event.target.value;
    const cursorPos = event.target.selectionStart ?? nextValue.length;

    setTrackedMentions((prev) =>
      reconcileTrackedMentions(commentInput, nextValue, prev)
    );
    setCommentInput(nextValue);

    const trigger = findMentionTrigger(nextValue, cursorPos);
    setMentionTrigger(trigger);

    if (trigger !== null) {
      setIsLoadingMentions(true);
      setActiveMentionIndex(0);
    } else {
      setMentionSuggestions([]);
      setIsLoadingMentions(false);
    }
  };

  const handleSelectMention = (target: MentionTargetItem) => {
    if (!mentionTrigger) {
      return;
    }

    const { nextText, nextMentions, nextCursorPos } = insertTrackedMention(
      commentInput,
      trackedMentions,
      mentionTrigger.start,
      mentionTrigger.end,
      target
    );

    setCommentInput(nextText);
    setTrackedMentions(nextMentions);
    setMentionTrigger(null);
    setMentionSuggestions([]);
    setIsLoadingMentions(false);
    setActiveMentionIndex(0);

    requestAnimationFrame(() => {
      const textarea = textareaRef.current;
      if (textarea) {
        textarea.focus();
        textarea.setSelectionRange(nextCursorPos, nextCursorPos);
      }
    });
  };

  const handleRemoveTrackedMention = (mentionId: string) => {
    setTrackedMentions((prev) => prev.filter((item) => item.id !== mentionId));
  };

  const handleCommentKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (mentionTrigger === null) {
      return;
    }

    if (event.key === "Escape") {
      event.preventDefault();
      setMentionTrigger(null);
      setMentionSuggestions([]);
      setIsLoadingMentions(false);
      return;
    }

    if (mentionSuggestions.length === 0) {
      return;
    }

    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveMentionIndex((prev) => (prev + 1) % mentionSuggestions.length);
      return;
    }

    if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveMentionIndex(
        (prev) =>
          (prev - 1 + mentionSuggestions.length) % mentionSuggestions.length
      );
      return;
    }

    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      const chosen =
        mentionSuggestions[activeMentionIndex] ?? mentionSuggestions[0];
      if (chosen) {
        handleSelectMention(chosen);
      }
    }
  };

  const handleCommentSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    if (isSubmittingComment) {
      return;
    }

    setCommentErrorMessage("");
    setCommentSuccessMessage("");

    const trimmed = commentInput.trim();

    if (!trimmed) {
      setCommentErrorMessage("댓글 내용을 입력해주세요.");
      return;
    }

    const activeMentions = extractUniqueMentionInputs(trackedMentions);

    setIsSubmittingComment(true);

    try {
      await createIssueComment(issueId, {
        content: trimmed,
        is_internal: canAccessInternal ? isInternalComment : false,
        mentions: activeMentions,
      });

      setCommentInput("");
      setIsInternalComment(false);
      setTrackedMentions([]);
      setMentionTrigger(null);
      setMentionSuggestions([]);
      setCommentSuccessMessage("댓글이 등록되었습니다.");

      const updatedComments = await getIssueComments(issueId);
      setComments(updatedComments);
    } catch (error) {
      setCommentErrorMessage(
        extractErrorMessage(error, "댓글 등록에 실패했습니다.")
      );
    } finally {
      setIsSubmittingComment(false);
    }
  };

  return (
    <div className="issue-card issue-detail-panel">
      <div className="issue-detail-header">
        <div>
          <h2>이슈 상세</h2>
          {detail && (
            <span className="issue-detail-no">{detail.issue_no}</span>
          )}
        </div>

        <button
          type="button"
          className="issue-reset-button"
          onClick={onClose}
        >
          닫기
        </button>
      </div>

      {excludedByCurrentFilter && detail && (
        <div className="issue-message" role="status">
          변경된 조건으로 인해 현재 적용된 목록 필터 결과에서는 제외되었습니다.
        </div>
      )}

      {isLoading && (
        <div className="issue-message">이슈 상세 정보를 불러오는 중입니다.</div>
      )}

      {errorMessage && (
        <div className="issue-error" role="alert">
          {errorMessage}
        </div>
      )}

      {!isLoading && detail && (
        <>
          <div className="issue-detail-title-row">
            <h3>{detail.title}</h3>
            <div className="issue-detail-badges">
              <span
                className={`issue-badge type-${detail.issue_type_code.toLowerCase()}`}
              >
                {detail.issue_type_name}
              </span>
              <span
                className={`issue-badge status-${detail.status_code.toLowerCase()}`}
              >
                {detail.status_name}
              </span>
              <span
                className={`issue-badge priority-${detail.priority_code.toLowerCase()}`}
              >
                {detail.priority_name}
              </span>
            </div>
          </div>

          <div className="issue-detail-meta-grid">
            <div>
              <span>이슈 번호</span>
              <strong>{detail.issue_no}</strong>
            </div>
            <div>
              <span>프로그램</span>
              <strong>{detail.application_name}</strong>
            </div>
            <div>
              <span>유형</span>
              <strong>{detail.issue_type_name}</strong>
            </div>
            <div>
              <span>상태</span>
              <strong>{detail.status_name}</strong>
            </div>
            <div>
              <span>우선순위</span>
              <strong>{detail.priority_name}</strong>
            </div>
            <div>
              <span>등록자</span>
              <strong>{detail.reporter_name}</strong>
            </div>
            <div>
              <span>담당자</span>
              <strong>{detail.assignee_name ?? "미배정"}</strong>
            </div>
            <div>
              <span>완료 예정일</span>
              <strong>{detail.due_date ?? "-"}</strong>
            </div>
            <div>
              <span>해결일시</span>
              <strong>
                {detail.resolved_at ? formatDateTime(detail.resolved_at) : "-"}
              </strong>
            </div>
            <div>
              <span>종료일시</span>
              <strong>
                {detail.closed_at ? formatDateTime(detail.closed_at) : "-"}
              </strong>
            </div>
            <div>
              <span>등록일</span>
              <strong>{formatDateTime(detail.created_at)}</strong>
            </div>
            <div>
              <span>수정일</span>
              <strong>{formatDateTime(detail.updated_at)}</strong>
            </div>
          </div>

          {canManageIssue && (
            <form
              className="issue-manage-box"
              onSubmit={handleIssueUpdateSubmit}
            >
              <div className="issue-section-header">
                <h3>이슈 처리 (상태 · 담당자 · 우선순위)</h3>
              </div>

              <div className="issue-manage-grid">
                <label>
                  <span>상태 변경</span>
                  <select
                    aria-label="이슈 상태 변경"
                    value={editStatus}
                    onChange={(event) => {
                      setEditStatus(event.target.value as IssueStatusCode);
                      setUpdateSuccessMessage("");
                      setUpdateErrorMessage("");
                    }}
                    disabled={
                      isUpdatingIssue || availableStatusOptions.length === 0
                    }
                  >
                    {availableStatusOptions.map((opt) => (
                      <option key={opt.id} value={opt.code}>
                        {opt.name}
                      </option>
                    ))}
                  </select>
                </label>

                <label>
                  <span>담당자 배정</span>
                  <select
                    aria-label="이슈 담당자 변경"
                    value={editAssigneeId}
                    onChange={(event) => {
                      setEditAssigneeId(event.target.value);
                      setUpdateSuccessMessage("");
                      setUpdateErrorMessage("");
                    }}
                    disabled={isUpdatingIssue}
                  >
                    <option value="">미배정</option>
                    {users.map((candidate) => (
                      <option key={candidate.id} value={candidate.id}>
                        {candidate.name} ({candidate.employee_no})
                      </option>
                    ))}
                  </select>
                </label>

                <label>
                  <span>우선순위 변경</span>
                  <select
                    aria-label="이슈 우선순위 변경"
                    value={editPriority}
                    onChange={(event) => {
                      setEditPriority(event.target.value as IssuePriorityCode);
                      setUpdateSuccessMessage("");
                      setUpdateErrorMessage("");
                    }}
                    disabled={
                      isUpdatingIssue || priorityOptions.length === 0
                    }
                  >
                    {priorityOptions.map((opt) => (
                      <option key={opt.id} value={opt.code}>
                        {opt.name}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              {updateErrorMessage && (
                <div className="issue-error" role="alert">
                  {updateErrorMessage}
                </div>
              )}

              {updateSuccessMessage && (
                <div className="issue-success" role="status">
                  {updateSuccessMessage}
                </div>
              )}

              <div className="issue-form-actions">
                <button
                  type="submit"
                  className="issue-submit-button"
                  disabled={isUpdatingIssue || !hasIssueChanges}
                >
                  {isUpdatingIssue ? "저장 중..." : "변경 저장"}
                </button>
              </div>
            </form>
          )}

          <div className="issue-detail-description">
            <span>설명</span>
            <p>{detail.description}</p>
          </div>

          <div className="issue-detail-sections">
            <section className="issue-comments-section">
              <div className="issue-section-header">
                <h3>댓글</h3>
                <span className="issue-list-count">{comments.length}건</span>
              </div>

              {comments.length === 0 ? (
                <div className="issue-empty">등록된 댓글이 없습니다.</div>
              ) : (
                <ul className="issue-comment-list">
                  {comments.map((comment) => (
                    <li key={comment.id} className="issue-comment-item">
                      <div className="issue-comment-meta">
                        <div className="issue-comment-author">
                          <strong>{comment.author_name}</strong>
                          {comment.is_internal && (
                            <span className="issue-badge type-inquiry">
                              내부 메모
                            </span>
                          )}
                        </div>
                        <span className="issue-comment-date">
                          {formatDateTime(comment.created_at)}
                        </span>
                      </div>
                      <p className="issue-comment-content">{comment.content}</p>
                    </li>
                  ))}
                </ul>
              )}

              <form
                className="issue-comment-form"
                onSubmit={handleCommentSubmit}
              >
                <div className="mention-input-wrapper">
                  <label>
                    <span>새 댓글 (@ 입력으로 사용자·부서 멘션)</span>
                    <textarea
                      ref={textareaRef}
                      value={commentInput}
                      onChange={handleCommentChange}
                      onKeyDown={handleCommentKeyDown}
                      placeholder="댓글을 입력하세요. (@김개발, @EMR팀)"
                      rows={3}
                    />
                  </label>

                  {mentionTrigger !== null && (
                    <div
                      className="mention-dropdown"
                      role="listbox"
                      aria-label="멘션 대상 목록"
                    >
                      {isLoadingMentions ? (
                        <div className="mention-dropdown-empty">
                          멘션 대상을 검색하는 중입니다...
                        </div>
                      ) : mentionSuggestions.length === 0 ? (
                        <div className="mention-dropdown-empty">
                          일치하는 멘션 대상이 없습니다.
                        </div>
                      ) : (
                        mentionSuggestions.map((item, index) => (
                          <button
                            key={getMentionKey(
                              item.target_type,
                              item.target_id
                            )}
                            type="button"
                            role="option"
                            aria-selected={index === activeMentionIndex}
                            className={`mention-option ${
                              index === activeMentionIndex ? "active" : ""
                            }`}
                            onMouseDown={(event) => {
                              event.preventDefault();
                              handleSelectMention(item);
                            }}
                          >
                            <span
                              className={`mention-type-badge mention-type-${item.target_type.toLowerCase()}`}
                            >
                              {MENTION_TYPE_LABELS[item.target_type]}
                            </span>
                            <span className="mention-option-label">
                              @{item.label}
                            </span>
                            {item.department_name && (
                              <span className="mention-option-dept">
                                {item.department_name}
                              </span>
                            )}
                          </button>
                        ))
                      )}
                    </div>
                  )}
                </div>

                {canAccessInternal && (
                  <label className="issue-internal-toggle">
                    <input
                      type="checkbox"
                      checked={isInternalComment}
                      onChange={(event) =>
                        setIsInternalComment(event.target.checked)
                      }
                    />
                    <span>내부 메모 (개발자·관리자 전용)</span>
                  </label>
                )}

                {trackedMentions.length > 0 && (
                  <div className="mention-chip-list">
                    {trackedMentions.map((item) => (
                      <span key={item.id} className="mention-chip">
                        <span
                          className={`mention-type-badge mention-type-${item.target.target_type.toLowerCase()}`}
                        >
                          {MENTION_TYPE_LABELS[item.target.target_type]}
                        </span>
                        <span>@{item.target.label}</span>
                        {item.target.department_name && (
                          <span className="mention-chip-dept">
                            ({item.target.department_name})
                          </span>
                        )}
                        <button
                          type="button"
                          className="mention-chip-remove"
                          aria-label={`@${item.target.label} 멘션 해제`}
                          onClick={() => handleRemoveTrackedMention(item.id)}
                        >
                          ×
                        </button>
                      </span>
                    ))}
                  </div>
                )}

                {commentErrorMessage && (
                  <div className="issue-error" role="alert">
                    {commentErrorMessage}
                  </div>
                )}

                {commentSuccessMessage && (
                  <div className="issue-success" role="status">
                    {commentSuccessMessage}
                  </div>
                )}

                <div className="issue-form-actions">
                  <button
                    type="submit"
                    className="issue-submit-button"
                    disabled={isSubmittingComment}
                  >
                    {isSubmittingComment ? "등록 중..." : "댓글 등록"}
                  </button>
                </div>
              </form>
            </section>

            <section className="issue-history-section">
              <div className="issue-section-header">
                <h3>변경 이력</h3>
                <span className="issue-list-count">{histories.length}건</span>
              </div>

              {histories.length === 0 ? (
                <div className="issue-empty">기록된 이력이 없습니다.</div>
              ) : (
                <ul className="issue-history-list">
                  {histories.map((history) => (
                    <li key={history.id} className="issue-history-item">
                      <div className="issue-history-top">
                        <span className="issue-badge status-open">
                          {history.action}
                        </span>
                        <span className="issue-history-label">
                          {HISTORY_ACTION_LABELS[history.action] ??
                            history.action}
                        </span>
                        <span className="issue-history-actor">
                          {history.actor_name ?? "시스템"}
                        </span>
                        <span className="issue-history-date">
                          {formatDateTime(history.created_at)}
                        </span>
                      </div>

                      {(history.before_value || history.after_value) && (
                        <div className="issue-history-change">
                          <span>{history.before_value ?? "-"}</span>
                          <span>→</span>
                          <strong>{history.after_value ?? "-"}</strong>
                        </div>
                      )}

                      {history.comment && (
                        <p className="issue-history-comment">
                          {history.comment}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </>
      )}
    </div>
  );
}
