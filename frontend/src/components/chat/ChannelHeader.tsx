import { useState } from "react";

import type { ChannelItem } from "../../types/chat";

type ChannelHeaderProps = {
  channel: ChannelItem;
  isMemberPanelOpen: boolean;
  isLeaving: boolean;
  onToggleMemberPanel: () => void;
  onLeaveChannel: () => Promise<void>;
};

const ROLE_LABELS: Record<string, string> = {
  OWNER: "소유자",
  ADMIN: "관리자",
  MEMBER: "멤버",
};

export default function ChannelHeader({
  channel,
  isMemberPanelOpen,
  isLeaving,
  onToggleMemberPanel,
  onLeaveChannel,
}: ChannelHeaderProps) {
  const [confirmingLeave, setConfirmingLeave] = useState(false);

  const isPrivate = channel.channel_type === "PRIVATE";

  const handleConfirmLeave = async () => {
    setConfirmingLeave(false);
    await onLeaveChannel();
  };

  return (
    <header className="chat-channel-header">
      <div className="chat-channel-header-info">
        <div className="chat-channel-title-row">
          <span className="chat-channel-header-prefix" aria-hidden="true">
            {isPrivate ? "🔒" : "#"}
          </span>
          <h1>{channel.name}</h1>
          <span
            className={`chat-badge ${isPrivate ? "private" : "public"}`}
          >
            {isPrivate ? "비공개" : "공개"}
          </span>
          {channel.my_role && (
            <span className="chat-badge role">
              {ROLE_LABELS[channel.my_role] ?? channel.my_role}
            </span>
          )}
          {channel.is_archived && (
            <span className="chat-badge archived">보관됨 (읽기 전용)</span>
          )}
        </div>

        {channel.description && (
          <p className="chat-channel-description">{channel.description}</p>
        )}
      </div>

      <div className="chat-channel-header-actions">
        <button
          type="button"
          className={`chat-secondary-button ${isMemberPanelOpen ? "active" : ""}`}
          onClick={onToggleMemberPanel}
          aria-expanded={isMemberPanelOpen}
        >
          멤버 ({channel.member_count})
        </button>

        {!channel.is_archived && channel.is_member && (
          confirmingLeave ? (
            <div className="chat-confirm-group">
              <button
                type="button"
                className="chat-danger-button"
                disabled={isLeaving}
                onClick={() => void handleConfirmLeave()}
              >
                {isLeaving ? "처리 중..." : "탈퇴 확인"}
              </button>
              <button
                type="button"
                className="chat-secondary-button"
                disabled={isLeaving}
                onClick={() => setConfirmingLeave(false)}
              >
                취소
              </button>
            </div>
          ) : (
            <button
              type="button"
              className="chat-secondary-button"
              onClick={() => setConfirmingLeave(true)}
            >
              나가기
            </button>
          )
        )}
      </div>
    </header>
  );
}
