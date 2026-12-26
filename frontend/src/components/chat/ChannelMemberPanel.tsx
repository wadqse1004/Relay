import axios from "axios";
import { useState, type FormEvent } from "react";

import { addChannelMember, removeChannelMember } from "../../api/chat";
import { usePresence } from "../../hooks/usePresence";
import PresenceIndicator from "../PresenceIndicator";
import type {
  ChannelItem,
  ChannelMemberItem,
} from "../../types/chat";
import type { IssueUserOption } from "../../types/issue";

type ChannelMemberPanelProps = {
  channel: ChannelItem;
  members: ChannelMemberItem[];
  allUsers: IssueUserOption[];
  currentUserId: number;
  isLoading: boolean;
  onMembersChanged: () => Promise<void>;
  onLeftChannel: (channelArchived: boolean) => Promise<void>;
  onClose: () => void;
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

const ROLE_LABELS: Record<string, string> = {
  OWNER: "소유자",
  ADMIN: "관리자",
  MEMBER: "멤버",
};

export default function ChannelMemberPanel({
  channel,
  members,
  allUsers,
  currentUserId,
  isLoading,
  onMembersChanged,
  onLeftChannel,
  onClose,
}: ChannelMemberPanelProps) {
  const [selectedInviteUserId, setSelectedInviteUserId] = useState<string>("");
  const [selectedInviteRole, setSelectedInviteRole] = useState<
    "MEMBER" | "ADMIN"
  >("MEMBER");
  const [isInviting, setIsInviting] = useState(false);
  const [confirmKickUserId, setConfirmKickUserId] = useState<number | null>(
    null
  );
  const [removingUserId, setRemovingUserId] = useState<number | null>(null);
  const [confirmSelfLeave, setConfirmSelfLeave] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [successMessage, setSuccessMessage] = useState("");
  const { getUserPresence } = usePresence();

  const myRole = channel.my_role;
  const canInvite =
    !channel.is_archived && (myRole === "OWNER" || myRole === "ADMIN");

  const existingMemberIds = new Set(members.map((m) => m.user_id));
  const invitableUsers = allUsers.filter(
    (u) => u.is_active && !existingMemberIds.has(u.id)
  );

  const canKickMember = (member: ChannelMemberItem): boolean => {
    if (channel.is_archived || member.user_id === currentUserId) {
      return false;
    }
    if (myRole === "OWNER") {
      return member.role !== "OWNER";
    }
    if (myRole === "ADMIN") {
      return member.role === "MEMBER";
    }
    return false;
  };

  const handleInviteSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedInviteUserId || isInviting) {
      return;
    }

    setErrorMessage("");
    setSuccessMessage("");
    setIsInviting(true);

    try {
      await addChannelMember(channel.id, {
        user_id: Number(selectedInviteUserId),
        role: myRole === "OWNER" ? selectedInviteRole : "MEMBER",
      });
      setSelectedInviteUserId("");
      setSelectedInviteRole("MEMBER");
      setSuccessMessage("멤버를 초대했습니다.");
      await onMembersChanged();
    } catch (error) {
      setErrorMessage(extractErrorMessage(error, "멤버 초대에 실패했습니다."));
    } finally {
      setIsInviting(false);
    }
  };

  const handleKick = async (userId: number) => {
    if (removingUserId !== null) {
      return;
    }
    setErrorMessage("");
    setSuccessMessage("");
    setRemovingUserId(userId);
    setConfirmKickUserId(null);

    try {
      await removeChannelMember(channel.id, userId);
      setSuccessMessage("멤버를 채널에서 내보냈습니다.");
      await onMembersChanged();
    } catch (error) {
      setErrorMessage(
        extractErrorMessage(error, "멤버 내보내기에 실패했습니다.")
      );
    } finally {
      setRemovingUserId(null);
    }
  };

  const handleSelfLeave = async () => {
    if (removingUserId !== null) {
      return;
    }
    setErrorMessage("");
    setSuccessMessage("");
    setRemovingUserId(currentUserId);
    setConfirmSelfLeave(false);

    try {
      const res = await removeChannelMember(channel.id, currentUserId);
      await onLeftChannel(res.channel_archived);
    } catch (error) {
      setErrorMessage(extractErrorMessage(error, "채널 탈퇴에 실패했습니다."));
    } finally {
      setRemovingUserId(null);
    }
  };

  return (
    <aside className="chat-member-panel" aria-label="채널 멤버 패널">
      <div className="chat-member-panel-header">
        <h3>멤버 ({members.length})</h3>
        <button
          type="button"
          className="chat-icon-button"
          aria-label="멤버 패널 닫기"
          onClick={onClose}
        >
          ×
        </button>
      </div>

      {channel.is_archived && (
        <div className="chat-member-notice">
          보관된 채널은 읽기 전용이며 멤버 변경이 불가합니다.
        </div>
      )}

      {canInvite && (
        <form className="chat-member-invite-form" onSubmit={handleInviteSubmit}>
          <label className="chat-field">
            <span>멤버 초대</span>
            <select
              aria-label="초대할 사용자 선택"
              value={selectedInviteUserId}
              onChange={(event) => setSelectedInviteUserId(event.target.value)}
              disabled={isInviting || invitableUsers.length === 0}
            >
              <option value="">
                {invitableUsers.length === 0
                  ? "초대 가능한 사용자 없음"
                  : "사용자 선택..."}
              </option>
              {invitableUsers.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name} ({u.employee_no})
                </option>
              ))}
            </select>
          </label>

          {myRole === "OWNER" && (
            <label className="chat-field">
              <span>역할</span>
              <select
                aria-label="초대 역할 선택"
                value={selectedInviteRole}
                onChange={(event) =>
                  setSelectedInviteRole(
                    event.target.value as "MEMBER" | "ADMIN"
                  )
                }
                disabled={isInviting}
              >
                <option value="MEMBER">멤버 (MEMBER)</option>
                <option value="ADMIN">관리자 (ADMIN)</option>
              </select>
            </label>
          )}

          <button
            type="submit"
            className="chat-primary-button"
            disabled={isInviting || !selectedInviteUserId}
          >
            {isInviting ? "초대 중..." : "초대"}
          </button>
        </form>
      )}

      {errorMessage && (
        <div className="chat-inline-error" role="alert">
          {errorMessage}
        </div>
      )}

      {successMessage && (
        <div className="chat-inline-success" role="status">
          {successMessage}
        </div>
      )}

      <div className="chat-member-list-container">
        {isLoading ? (
          <div className="chat-sidebar-state">멤버 목록 불러오는 중...</div>
        ) : (
          <ul className="chat-member-list">
            {members.map((member) => {
              const isSelf = member.user_id === currentUserId;
              const showKick = canKickMember(member);
              const memberPresence = getUserPresence(member.user_id);

              return (
                <li
                  key={member.id}
                  className="chat-member-row"
                  data-member-user-id={member.user_id}
                >
                  <div className="chat-member-info">
                    <div className="chat-member-name-row">
                      <PresenceIndicator
                        status={memberPresence.status}
                        lastSeenAt={memberPresence.last_seen_at}
                        size="sm"
                      />
                      <strong>
                        {member.user_name}
                        {isSelf && " (나)"}
                      </strong>
                      <span className="chat-badge role">
                        {ROLE_LABELS[member.role] ?? member.role}
                      </span>
                    </div>
                    <span className="chat-member-sub">
                      {member.employee_no}
                      {member.department_name
                        ? ` · ${member.department_name}`
                        : ""}
                    </span>
                    {memberPresence.status === "OFFLINE" && (
                      <div className="chat-member-last-seen">
                        <PresenceIndicator
                          status={memberPresence.status}
                          lastSeenAt={memberPresence.last_seen_at}
                          showLastSeen
                          size="sm"
                        />
                      </div>
                    )}
                  </div>

                  {showKick && (
                    <div className="chat-member-row-actions">
                      {confirmKickUserId === member.user_id ? (
                        <div className="chat-confirm-group">
                          <button
                            type="button"
                            className="chat-danger-button small"
                            disabled={removingUserId !== null}
                            onClick={() => void handleKick(member.user_id)}
                          >
                            확인
                          </button>
                          <button
                            type="button"
                            className="chat-secondary-button small"
                            disabled={removingUserId !== null}
                            onClick={() => setConfirmKickUserId(null)}
                          >
                            취소
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          className="chat-secondary-button small"
                          disabled={removingUserId !== null}
                          onClick={() => setConfirmKickUserId(member.user_id)}
                        >
                          내보내기
                        </button>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {!channel.is_archived && channel.is_member && (
        <div className="chat-member-panel-footer">
          {confirmSelfLeave ? (
            <div className="chat-confirm-group full">
              <button
                type="button"
                className="chat-danger-button"
                disabled={removingUserId !== null}
                onClick={() => void handleSelfLeave()}
              >
                {removingUserId === currentUserId ? "탈퇴 중..." : "채널 탈퇴 확인"}
              </button>
              <button
                type="button"
                className="chat-secondary-button"
                disabled={removingUserId !== null}
                onClick={() => setConfirmSelfLeave(false)}
              >
                취소
              </button>
            </div>
          ) : (
            <button
              type="button"
              className="chat-secondary-button full"
              onClick={() => setConfirmSelfLeave(true)}
            >
              채널 나가기
            </button>
          )}
        </div>
      )}
    </aside>
  );
}
