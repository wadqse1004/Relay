import axios from "axios";
import { useEffect, useMemo, useState } from "react";

import { getUserDirectory } from "../api/user";
import PresenceIndicator from "../components/PresenceIndicator";
import { useAuth } from "../hooks/useAuth";
import { usePresence } from "../hooks/usePresence";
import type { PresenceStatus } from "../types/presence";
import type { UserDirectoryItem } from "../types/user";
import {
  formatExactDateTime,
  formatPresenceActivityText,
} from "../utils/presenceState";

type StatusFilter = "ALL" | PresenceStatus;

const ROLE_LABELS: Record<string, string> = {
  SYSTEM_ADMIN: "시스템 관리자",
  MANAGER: "관리자",
  DEVELOPER: "개발자",
  EMPLOYEE: "직원",
};

function extractErrorMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === "string" && detail.trim().length > 0) {
      return detail;
    }
  }
  return fallback;
}

export default function UsersPage() {
  const { user: currentUser } = useAuth();
  const { getUserPresence, isAvailable } = usePresence();

  const [users, setUsers] = useState<UserDirectoryItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL");

  useEffect(() => {
    let cancelled = false;

    const loadUsers = async () => {
      try {
        const list = await getUserDirectory();
        if (!cancelled) {
          setUsers(list);
          setErrorMessage("");
        }
      } catch (error) {
        if (!cancelled) {
          setErrorMessage(
            extractErrorMessage(error, "사용자 목록을 불러오지 못했습니다.")
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    };

    void loadUsers();

    return () => {
      cancelled = true;
    };
  }, []);

  const enrichedUsers = useMemo(
    () =>
      users.map((item) => ({
        ...item,
        presence: getUserPresence(item.id),
      })),
    [users, getUserPresence]
  );

  const counts = useMemo(() => {
    let online = 0;
    let offline = 0;
    let unknown = 0;
    for (const item of enrichedUsers) {
      if (item.presence.status === "ONLINE") {
        online += 1;
      } else if (item.presence.status === "OFFLINE") {
        offline += 1;
      } else {
        unknown += 1;
      }
    }
    return {
      total: enrichedUsers.length,
      online,
      offline,
      unknown,
    };
  }, [enrichedUsers]);

  const filteredUsers = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return enrichedUsers.filter((item) => {
      if (statusFilter !== "ALL" && item.presence.status !== statusFilter) {
        return false;
      }
      if (!q) {
        return true;
      }
      const nameMatch = item.name.toLowerCase().includes(q);
      const deptMatch = (item.department_name ?? "").toLowerCase().includes(q);
      const empNoMatch = item.employee_no.toLowerCase().includes(q);
      return nameMatch || deptMatch || empNoMatch;
    });
  }, [enrichedUsers, searchQuery, statusFilter]);

  return (
    <div className="users-page">
      <div className="users-page-header">
        <div>
          <h1>사용자 목록</h1>
          <p>
            사내 활성 구성원의 부서, 역할 및 실시간 접속 상태를 확인할 수
            있습니다.
          </p>
        </div>
      </div>

      {!isAvailable && !isLoading && (
        <div className="users-notice-banner" role="status">
          실시간 접속 상태 저장소에 일시적으로 연결할 수 없어 현재 접속 상태를
          &apos;상태 확인 불가&apos;로 표시하고 있습니다.
        </div>
      )}

      <div className="users-summary-grid" aria-label="사용자 접속 현황 요약">
        <div className="users-summary-card">
          <span>전체 활성 사용자</span>
          <strong data-testid="users-count-total">{counts.total}</strong>
          <small>명</small>
        </div>
        <div className="users-summary-card online">
          <span>온라인</span>
          <strong data-testid="users-count-online">{counts.online}</strong>
          <small>명</small>
        </div>
        <div className="users-summary-card offline">
          <span>오프라인</span>
          <strong data-testid="users-count-offline">{counts.offline}</strong>
          <small>명</small>
        </div>
        {counts.unknown > 0 && (
          <div className="users-summary-card unknown">
            <span>상태 확인 불가</span>
            <strong data-testid="users-count-unknown">{counts.unknown}</strong>
            <small>명</small>
          </div>
        )}
      </div>

      <div className="users-card">
        <div className="users-toolbar">
          <input
            type="search"
            className="users-search-input"
            aria-label="사용자 이름 또는 부서 검색"
            placeholder="이름, 사번 또는 부서로 검색..."
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
          />

          <div
            className="users-filter-group"
            role="group"
            aria-label="접속 상태 필터"
          >
            {(
              [
                { value: "ALL", label: "전체" },
                { value: "ONLINE", label: "온라인" },
                { value: "OFFLINE", label: "오프라인" },
                { value: "UNKNOWN", label: "확인 불가" },
              ] as const
            ).map((option) => (
              <button
                key={option.value}
                type="button"
                className={`users-filter-button ${
                  statusFilter === option.value ? "active" : ""
                }`}
                aria-pressed={statusFilter === option.value}
                onClick={() => setStatusFilter(option.value)}
              >
                {option.label}
              </button>
            ))}
          </div>
        </div>

        {errorMessage && (
          <div className="users-error" role="alert">
            {errorMessage}
          </div>
        )}

        {isLoading ? (
          <div className="users-state-message" role="status">
            사용자 목록을 불러오는 중입니다.
          </div>
        ) : filteredUsers.length === 0 ? (
          <div className="users-state-message">
            조건에 일치하는 사용자가 없습니다.
          </div>
        ) : (
          <div className="users-table-wrapper">
            <table className="users-table">
              <thead>
                <tr>
                  <th>이름</th>
                  <th>사번</th>
                  <th>부서</th>
                  <th>역할</th>
                  <th>접속 상태</th>
                  <th>마지막 접속 시간</th>
                </tr>
              </thead>
              <tbody>
                {filteredUsers.map((item) => {
                  const isSelf = currentUser?.id === item.id;
                  const activityText = formatPresenceActivityText(
                    item.presence.status,
                    item.presence.last_seen_at
                  );
                  const exactTimestamp =
                    item.presence.status === "OFFLINE"
                      ? formatExactDateTime(item.presence.last_seen_at)
                      : null;

                  return (
                    <tr key={item.id} data-directory-user-id={item.id}>
                      <td>
                        <div className="users-name-cell">
                          <strong>{item.name}</strong>
                          {isSelf && (
                            <span className="users-self-badge">나</span>
                          )}
                        </div>
                      </td>
                      <td className="users-empno-cell">{item.employee_no}</td>
                      <td>{item.department_name ?? "-"}</td>
                      <td>
                        <div className="users-role-list">
                          {item.roles.length > 0 ? (
                            item.roles.map((role) => (
                              <span
                                key={role}
                                className={`users-role-badge role-${role.toLowerCase()}`}
                              >
                                {ROLE_LABELS[role] ?? role}
                              </span>
                            ))
                          ) : (
                            <span>-</span>
                          )}
                        </div>
                      </td>
                      <td>
                        <PresenceIndicator
                          status={item.presence.status}
                          lastSeenAt={item.presence.last_seen_at}
                          showLabel
                          size="sm"
                        />
                      </td>
                      <td
                        className={`users-last-seen-cell status-${item.presence.status.toLowerCase()}`}
                        title={
                          exactTimestamp
                            ? `마지막 접속: ${exactTimestamp}`
                            : activityText
                        }
                      >
                        {activityText}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
