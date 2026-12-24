import axios from "axios";
import { useEffect, useState, type FormEvent } from "react";

import { createChannel } from "../../api/chat";
import type { ChannelItem } from "../../types/chat";
import type { IssueUserOption } from "../../types/issue";

type ChannelCreateModalProps = {
  currentUserId: number;
  users: IssueUserOption[];
  onClose: () => void;
  onCreated: (channel: ChannelItem) => void;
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

export default function ChannelCreateModal({
  currentUserId,
  users,
  onClose,
  onCreated,
}: ChannelCreateModalProps) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [channelType, setChannelType] = useState<"PUBLIC" | "PRIVATE">(
    "PUBLIC"
  );
  const [selectedMemberIds, setSelectedMemberIds] = useState<number[]>([]);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");

  const inviteCandidates = users.filter(
    (u) => u.is_active && u.id !== currentUserId
  );

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isSubmitting) {
        onClose();
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [isSubmitting, onClose]);

  const toggleMember = (userId: number) => {
    setSelectedMemberIds((prev) =>
      prev.includes(userId)
        ? prev.filter((id) => id !== userId)
        : [...prev, userId]
    );
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) {
      return;
    }

    const trimmedName = name.trim();
    if (!trimmedName) {
      setErrorMessage("채널 이름을 입력해주세요.");
      return;
    }

    setErrorMessage("");
    setIsSubmitting(true);

    try {
      const created = await createChannel({
        name: trimmedName,
        description: description.trim() || null,
        channel_type: channelType,
        member_ids: selectedMemberIds,
      });
      onCreated(created);
    } catch (error) {
      setErrorMessage(extractErrorMessage(error, "채널 생성에 실패했습니다."));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      className="chat-modal-backdrop"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget && !isSubmitting) {
          onClose();
        }
      }}
    >
      <div
        className="chat-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="channel-create-modal-title"
      >
        <div className="chat-modal-header">
          <h2 id="channel-create-modal-title">새 채널 만들기</h2>
          <button
            type="button"
            className="chat-icon-button"
            aria-label="닫기"
            disabled={isSubmitting}
            onClick={onClose}
          >
            ×
          </button>
        </div>

        <form className="chat-modal-form" onSubmit={handleSubmit}>
          <label className="chat-field">
            <span>채널 이름</span>
            <input
              type="text"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="예: 개발팀-공지"
              maxLength={100}
              required
              autoFocus
            />
          </label>

          <label className="chat-field">
            <span>설명 (선택)</span>
            <textarea
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="채널의 목적이나 주제를 입력하세요."
              maxLength={500}
              rows={3}
            />
          </label>

          <fieldset className="chat-radio-fieldset">
            <legend>채널 유형</legend>
            <div className="chat-radio-group">
              <label className="chat-radio-option">
                <input
                  type="radio"
                  name="channelType"
                  value="PUBLIC"
                  checked={channelType === "PUBLIC"}
                  onChange={() => setChannelType("PUBLIC")}
                />
                <span>공개 (PUBLIC) — 누구나 탐색 및 참여 가능</span>
              </label>
              <label className="chat-radio-option">
                <input
                  type="radio"
                  name="channelType"
                  value="PRIVATE"
                  checked={channelType === "PRIVATE"}
                  onChange={() => setChannelType("PRIVATE")}
                />
                <span>비공개 (PRIVATE) — 초대된 멤버만 접근 가능</span>
              </label>
            </div>
          </fieldset>

          {inviteCandidates.length > 0 && (
            <div className="chat-field">
              <span>초기 멤버 초대 (선택)</span>
              <div className="chat-member-checkbox-list">
                {inviteCandidates.map((candidate) => (
                  <label
                    key={candidate.id}
                    className="chat-member-checkbox-item"
                  >
                    <input
                      type="checkbox"
                      checked={selectedMemberIds.includes(candidate.id)}
                      onChange={() => toggleMember(candidate.id)}
                    />
                    <span>
                      {candidate.name} ({candidate.employee_no})
                    </span>
                  </label>
                ))}
              </div>
            </div>
          )}

          {errorMessage && (
            <div className="chat-inline-error" role="alert">
              {errorMessage}
            </div>
          )}

          <div className="chat-modal-actions">
            <button
              type="button"
              className="chat-secondary-button"
              disabled={isSubmitting}
              onClick={onClose}
            >
              취소
            </button>
            <button
              type="submit"
              className="chat-primary-button"
              disabled={isSubmitting}
            >
              {isSubmitting ? "생성 중..." : "채널 생성"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
