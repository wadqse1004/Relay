import type { ChannelItem } from "../../types/chat";

type ChannelSidebarProps = {
  channels: ChannelItem[];
  selectedChannelId: number | null;
  isLoading: boolean;
  errorMessage: string;
  onSelectChannel: (channelId: number) => void;
  onOpenCreateModal: () => void;
  onOpenBrowseModal: () => void;
};

export default function ChannelSidebar({
  channels,
  selectedChannelId,
  isLoading,
  errorMessage,
  onSelectChannel,
  onOpenCreateModal,
  onOpenBrowseModal,
}: ChannelSidebarProps) {
  return (
    <aside className="chat-channel-sidebar" aria-label="참여 중인 채널 목록">
      <div className="chat-sidebar-header">
        <h2>채널</h2>
        <div className="chat-sidebar-actions">
          <button
            type="button"
            className="chat-secondary-button"
            onClick={onOpenBrowseModal}
          >
            탐색
          </button>
          <button
            type="button"
            className="chat-primary-button"
            onClick={onOpenCreateModal}
          >
            + 새 채널
          </button>
        </div>
      </div>

      {errorMessage && (
        <div className="chat-inline-error" role="alert">
          {errorMessage}
        </div>
      )}

      <div className="chat-channel-list-container">
        {isLoading ? (
          <div className="chat-sidebar-state">채널 목록을 불러오는 중...</div>
        ) : channels.length === 0 ? (
          <div className="chat-sidebar-empty">
            <p>참여 중인 채널이 없습니다.</p>
            <p className="chat-sidebar-empty-hint">
              새 채널을 만들거나 공개 채널을 탐색해 참여해보세요.
            </p>
          </div>
        ) : (
          <ul className="chat-channel-list">
            {channels.map((channel) => {
              const isSelected = channel.id === selectedChannelId;
              const isPrivate = channel.channel_type === "PRIVATE";

              return (
                <li key={channel.id}>
                  <button
                    type="button"
                    className={`chat-channel-item ${isSelected ? "selected" : ""}`}
                    aria-current={isSelected ? "true" : undefined}
                    onClick={() => onSelectChannel(channel.id)}
                  >
                    <span className="chat-channel-prefix" aria-hidden="true">
                      {isPrivate ? "🔒" : "#"}
                    </span>
                    <span className="chat-channel-item-name">
                      {channel.name}
                    </span>
                    {channel.is_archived && (
                      <span className="chat-badge archived">보관</span>
                    )}
                    <span className="chat-channel-member-count">
                      {channel.member_count}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </aside>
  );
}
