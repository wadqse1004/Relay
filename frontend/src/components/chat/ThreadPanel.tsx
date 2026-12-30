import { useEffect } from "react";

import type { MessageItem as ChatMessage } from "../../types/chat";
import type { MentionInput } from "../../types/mention";
import MessageComposer from "./MessageComposer";
import MessageItem from "./MessageItem";

type ThreadPanelProps = {
  channelName: string;
  parentMessage: ChatMessage;
  replies: ChatMessage[];
  currentUserId: number;
  isChannelReadOnly: boolean;
  isLoading: boolean;
  isLoadingOlder: boolean;
  hasMore: boolean;
  errorMessage: string;
  highlightedReplyId?: number | null;
  onClose: () => void;
  onLoadOlder: () => Promise<void>;
  onSendReply: (content: string, mentions?: MentionInput[]) => Promise<void>;
  onEditMessage: (messageId: number, content: string) => Promise<void>;
  onDeleteMessage: (messageId: number) => Promise<void>;
  onToggleReaction: (
    messageId: number,
    emoji: string,
    currentlyReacted: boolean
  ) => Promise<void>;
};

export default function ThreadPanel({
  channelName,
  parentMessage,
  replies,
  currentUserId,
  isChannelReadOnly,
  isLoading,
  isLoadingOlder,
  hasMore,
  errorMessage,
  highlightedReplyId = null,
  onClose,
  onLoadOlder,
  onSendReply,
  onEditMessage,
  onDeleteMessage,
  onToggleReaction,
}: ThreadPanelProps) {
  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [onClose]);

  const replyComposerDisabled = isChannelReadOnly || parentMessage.is_deleted;
  const replyDisabledReason = isChannelReadOnly
    ? "보관된 채널은 읽기 전용입니다. 답글을 작성할 수 없습니다."
    : parentMessage.is_deleted
      ? "삭제된 메시지에는 새 답글을 작성할 수 없습니다."
      : undefined;

  const activeReplyCount =
    parentMessage.reply_count ??
    replies.filter((item) => !item.is_deleted).length;

  return (
    <aside className="chat-thread-panel" aria-label="스레드 패널">
      <div className="chat-thread-panel-header">
        <div>
          <h3>스레드</h3>
          <span className="chat-thread-subtitle">#{channelName}</span>
        </div>
        <button
          type="button"
          className="chat-icon-button"
          aria-label="스레드 패널 닫기"
          onClick={onClose}
        >
          ×
        </button>
      </div>

      <div className="chat-thread-body">
        <div className="chat-thread-parent">
          <MessageItem
            message={parentMessage}
            isOwn={parentMessage.sender_id === currentUserId}
            isReadOnly={isChannelReadOnly}
            isThreadParentPreview
            onEdit={onEditMessage}
            onDelete={onDeleteMessage}
            onToggleReaction={onToggleReaction}
          />
        </div>

        <div className="chat-thread-divider" role="separator">
          <span>답글 {activeReplyCount}개</span>
        </div>

        {hasMore && !isLoading && (
          <div className="chat-load-older-wrapper">
            <button
              type="button"
              className="chat-secondary-button small"
              disabled={isLoadingOlder}
              onClick={() => void onLoadOlder()}
            >
              {isLoadingOlder ? "불러오는 중..." : "이전 답글 더 보기"}
            </button>
          </div>
        )}

        {errorMessage && (
          <div className="chat-inline-error" role="alert">
            {errorMessage}
          </div>
        )}

        {isLoading ? (
          <div className="chat-message-empty">답글을 불러오는 중입니다...</div>
        ) : replies.length === 0 ? (
          <div className="chat-thread-empty">
            아직 답글이 없습니다. 첫 답글을 남겨보세요.
          </div>
        ) : (
          <div className="chat-thread-replies-list" role="log" aria-label="스레드 답글 목록">
            {replies.map((reply) => (
              <MessageItem
                key={reply.id}
                message={reply}
                isOwn={reply.sender_id === currentUserId}
                isReadOnly={isChannelReadOnly}
                isThreadReply
                isHighlighted={highlightedReplyId === reply.id}
                onEdit={onEditMessage}
                onDelete={onDeleteMessage}
                onToggleReaction={onToggleReaction}
              />
            ))}
          </div>
        )}
      </div>

      <div className="chat-thread-composer-wrapper">
        <MessageComposer
          key={`thread-${parentMessage.id}`}
          channelId={parentMessage.channel_id}
          channelName={channelName}
          disabled={replyComposerDisabled}
          disabledReason={replyDisabledReason}
          ariaLabel="스레드 답글 입력"
          placeholderText="스레드에 답글 보내기 (@ 멘션, Enter 전송, Shift+Enter 줄바꿈)"
          submitLabel="답글"
          onSend={onSendReply}
        />
      </div>
    </aside>
  );
}
