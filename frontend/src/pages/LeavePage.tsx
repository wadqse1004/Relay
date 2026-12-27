import axios from "axios";
import { useEffect, useState, type FormEvent } from "react";

import { getIssueUsers } from "../api/issue";
import {
  createLeaveRequest,
  getLeaveBalance,
  getLeaveRequests,
  getLeaveTypes,
} from "../api/leave";
import { useAuth } from "../hooks/useAuth";
import type { IssueUserOption } from "../types/issue";
import type {
  LeaveBalance,
  LeaveRequestCreate,
  LeaveRequestListItem,
  LeaveTypeOption,
} from "../types/leave";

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

export default function LeavePage() {
  const { user } = useAuth();
  const currentUserId = user?.id ?? null;
  const year = new Date().getFullYear();

  const [balance, setBalance] = useState<LeaveBalance | null>(null);
  const [balanceNotice, setBalanceNotice] = useState("");
  const [leaveRequests, setLeaveRequests] = useState<LeaveRequestListItem[]>([]);
  const [leaveTypes, setLeaveTypes] = useState<LeaveTypeOption[]>([]);
  const [approverOptions, setApproverOptions] = useState<IssueUserOption[]>([]);

  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [successMessage, setSuccessMessage] = useState("");

  const [leaveTypeId, setLeaveTypeId] = useState<number | null>(null);
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [days, setDays] = useState(1);
  const [reason, setReason] = useState("");

  const [approver1, setApprover1] = useState<number | "">("");
  const [approver2, setApprover2] = useState<number | "">("");

  useEffect(() => {
    if (currentUserId === null) {
      return;
    }

    let cancelled = false;

    const loadInitialData = async () => {
      try {
        const [balanceResult, requestData, leaveTypeData, userList] =
          await Promise.all([
            getLeaveBalance(year)
              .then((data) => ({ ok: true as const, data }))
              .catch((error: unknown) => ({ ok: false as const, error })),
            getLeaveRequests(),
            getLeaveTypes(),
            getIssueUsers(),
          ]);

        if (cancelled) {
          return;
        }

        if (balanceResult.ok) {
          setBalance(balanceResult.data);
          setBalanceNotice("");
        } else if (
          axios.isAxiosError(balanceResult.error) &&
          balanceResult.error.response?.status === 404
        ) {
          setBalance(null);
          setBalanceNotice("등록된 당해 연차 잔액 정보가 없습니다.");
        } else {
          setBalance(null);
          setErrorMessage("연차 정보를 불러오지 못했습니다.");
        }

        setLeaveRequests(requestData);
        setLeaveTypes(leaveTypeData);

        if (leaveTypeData.length > 0) {
          setLeaveTypeId(leaveTypeData[0].id);
        }

        const activeCandidates = userList.filter(
          (candidate) => candidate.is_active && candidate.id !== currentUserId
        );
        setApproverOptions(activeCandidates);

        if (activeCandidates.length >= 1) {
          setApprover1(activeCandidates[0].id);
        }
        if (activeCandidates.length >= 2) {
          setApprover2(activeCandidates[1].id);
        } else if (activeCandidates.length === 1) {
          setApprover2("");
        }
      } catch (error) {
        if (!cancelled) {
          setErrorMessage(
            extractErrorMessage(error, "연차 정보를 불러오지 못했습니다.")
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    };

    void loadInitialData();

    return () => {
      cancelled = true;
    };
  }, [currentUserId, year]);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) {
      return;
    }

    setErrorMessage("");
    setSuccessMessage("");

    if (leaveTypeId === null) {
      setErrorMessage("휴가 유형을 선택해주세요.");
      return;
    }

    if (approver1 === "" || approver2 === "") {
      setErrorMessage("1차 및 2차 결재자를 모두 선택해주세요.");
      return;
    }

    if (approver1 === approver2) {
      setErrorMessage("1차 결재자와 2차 결재자는 다르게 선택해주세요.");
      return;
    }

    setIsSubmitting(true);
    try {
      const payload: LeaveRequestCreate = {
        leave_type_id: leaveTypeId,
        start_date: startDate,
        end_date: endDate,
        days,
        reason: reason || undefined,
        approver_ids: [approver1, approver2],
      };

      await createLeaveRequest(payload);

      setSuccessMessage("연차 신청이 완료되었습니다.");

      setStartDate("");
      setEndDate("");
      setDays(1);
      setReason("");

      const [updatedBalance, updatedRequests] = await Promise.all([
        getLeaveBalance(year).catch(() => null),
        getLeaveRequests(),
      ]);

      if (updatedBalance) {
        setBalance(updatedBalance);
      }
      setLeaveRequests(updatedRequests);
    } catch (error) {
      setErrorMessage(
        extractErrorMessage(error, "연차 신청에 실패했습니다.")
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="leave-page">
      <div className="leave-page-header">
        <div>
          <h1>전자결재 · 연차</h1>

          <p>연차 사용 현황을 확인하고 휴가를 신청할 수 있습니다.</p>
        </div>
      </div>

      {isLoading && (
        <div className="leave-message">연차 정보를 불러오는 중입니다.</div>
      )}

      {!isLoading && balanceNotice && (
        <div className="leave-message">{balanceNotice}</div>
      )}

      {balance && (
        <div className="leave-balance-grid">
          <div className="leave-balance-card">
            <span>총 연차</span>
            <strong>{balance.total_days}</strong>
            <small>일</small>
          </div>

          <div className="leave-balance-card">
            <span>사용 연차</span>
            <strong>{balance.used_days}</strong>
            <small>일</small>
          </div>

          <div className="leave-balance-card">
            <span>잔여 연차</span>
            <strong>{balance.remaining_days}</strong>
            <small>일</small>
          </div>
        </div>
      )}

      <div className="leave-request-card">
        <h2>연차 신청</h2>

        <form className="leave-request-form" onSubmit={handleSubmit}>
          <label>
            <span>휴가 유형</span>

            <select
              value={leaveTypeId ?? ""}
              onChange={(event) =>
                setLeaveTypeId(
                  event.target.value ? Number(event.target.value) : null
                )
              }
              disabled={isLoading || leaveTypes.length === 0}
              required
            >
              {leaveTypes.length === 0 ? (
                <option value="">휴가 유형 불러오는 중...</option>
              ) : (
                leaveTypes.map((type) => (
                  <option key={type.id} value={type.id}>
                    {type.name}
                  </option>
                ))
              )}
            </select>
          </label>

          <div className="leave-form-row">
            <label>
              <span>시작일</span>

              <input
                type="date"
                value={startDate}
                onChange={(event) => setStartDate(event.target.value)}
                required
              />
            </label>

            <label>
              <span>종료일</span>

              <input
                type="date"
                value={endDate}
                onChange={(event) => setEndDate(event.target.value)}
                required
              />
            </label>
          </div>

          <label>
            <span>사용 일수</span>

            <input
              type="number"
              min="0.5"
              step="0.5"
              value={days}
              onChange={(event) => setDays(Number(event.target.value))}
              required
            />
          </label>

          <label>
            <span>사유</span>

            <textarea
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder="휴가 사유를 입력하세요."
              rows={4}
            />
          </label>

          <div className="leave-form-row">
            <label>
              <span>1차 결재자</span>

              <select
                value={approver1}
                onChange={(event) =>
                  setApprover1(
                    event.target.value ? Number(event.target.value) : ""
                  )
                }
                disabled={isLoading || approverOptions.length === 0}
              >
                {approverOptions.map((candidate) => (
                  <option key={candidate.id} value={candidate.id}>
                    {candidate.name} ({candidate.employee_no})
                  </option>
                ))}
              </select>
            </label>

            <label>
              <span>2차 결재자</span>

              <select
                value={approver2}
                onChange={(event) =>
                  setApprover2(
                    event.target.value ? Number(event.target.value) : ""
                  )
                }
                disabled={isLoading || approverOptions.length === 0}
              >
                {approverOptions.map((candidate) => (
                  <option key={candidate.id} value={candidate.id}>
                    {candidate.name} ({candidate.employee_no})
                  </option>
                ))}
              </select>
            </label>
          </div>

          {errorMessage && (
            <div className="leave-error" role="alert">
              {errorMessage}
            </div>
          )}

          {successMessage && (
            <div className="leave-success" role="status">
              {successMessage}
            </div>
          )}

          <button
            type="submit"
            className="leave-submit-button"
            disabled={isSubmitting || isLoading}
          >
            {isSubmitting ? "신청 중..." : "신청하기"}
          </button>
        </form>
      </div>

      <div className="leave-history-card">
        <h2>내 연차 신청 내역</h2>

        {leaveRequests.length === 0 ? (
          <p className="leave-empty">아직 신청 내역이 없습니다.</p>
        ) : (
          <div className="leave-history-table">
            <div className="leave-history-head">
              <span>기간</span>
              <span>일수</span>
              <span>사유</span>
              <span>상태</span>
            </div>

            {leaveRequests.map((item) => (
              <div className="leave-history-row" key={item.id}>
                <span>
                  {item.start_date}

                  {item.start_date !== item.end_date &&
                    ` ~ ${item.end_date}`}
                </span>

                <span>{item.days}일</span>

                <span>{item.reason || "-"}</span>

                <span
                  className={`leave-status ${item.status_code.toLowerCase()}`}
                >
                  {item.status_name}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
