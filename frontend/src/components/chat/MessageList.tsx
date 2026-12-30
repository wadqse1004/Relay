import { Fragment, useLayoutEffect, useRef } from "react";

import type { MessageItem as ChatMessage } from "../../types/chat";
import {
  formatMessageDateKey,
  formatMessageDateLabel,
} from "../../utils/chatMessages";
import MessageItem from "./MessageItem";

const NEAR_BOTTOM_THRESHOLD_PX = 80;

type MessageListProps = {
  messages: ChatMessage[];
  currentUserId: number;
  isReadOnly?: boolean;
  isLoading: boolean;
  isLoadingOlder: boolean;
  hasMore: boolean;
  errorMessage: string;
  scrollToBottomTrigger: number;
  pendingNewCount?: number;
  highlightedMessageId?: number | null;
  onLoadOlder: () => Promise<void>;
  onNearBottomChange?: (isNearBottom: boolean) => void;
  onJumpToLatest?: () => void;
  onEditMessage?: (messageId: number, content: string) => Promise<void>;
  onDeleteMessage?: (messageId: number) => Promise<void>;
  onToggleReaction?: (
    messageId: number,
    emoji: string,
    currentlyReacted: boolean
  ) => Promise<void>;
  onOpenThread?: (message: ChatMessage) => void;
};

export default function MessageList({
  messages,
  currentUserId,
  isReadOnly = false,
  isLoading,
  isLoadingOlder,
  hasMore,
  errorMessage,
  scrollToBottomTrigger,
  pendingNewCount = 0,
  highlightedMessageId = null,
  onLoadOlder,
  onNearBottomChange,
  onJumpToLatest,
  onEditMessage,
  onDeleteMessage,
  onToggleReaction,
  onOpenThread,
}: MessageListProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const prependScrollAnchorRef = useRef<{
    scrollHeight: number;
    scrollTop: number;
  } | null>(null);
  const lastScrollBottomTriggerRef = useRef(0);
  const lastReportedNearBottomRef = useRef<boolean | null>(null);

  useLayoutEffect(() => {
    const el = containerRef.current;
    if (!el) {
      return;
    }

    if (prependScrollAnchorRef.current) {
      const { scrollHeight: prevHeight, scrollTop: prevTop } =
        prependScrollAnchorRef.current;
      const heightDiff = el.scrollHeight - prevHeight;
      el.scrollTop = prevTop + heightDiff;
      prependScrollAnchorRef.current = null;
      return;
    }

    if (scrollToBottomTrigger !== lastScrollBottomTriggerRef.current) {
      lastScrollBottomTriggerRef.current = scrollToBottomTrigger;
      el.scrollTop = el.scrollHeight;
      if (lastReportedNearBottomRef.current !== true) {
        lastReportedNearBottomRef.current = true;
        onNearBottomChange?.(true);
      }
    }
  }, [messages, scrollToBottomTrigger, onNearBottomChange]);

  useLayoutEffect(() => {
    const el = containerRef.current;
    if (!el || highlightedMessageId == null) {
      return;
    }
    const target = el.querySelector<HTMLElement>(
      `[data-message-id="${highlightedMessageId}"]`
    );
    if (target && typeof target.scrollIntoView === "function") {
      target.scrollIntoView({ block: "center", behavior: "smooth" });
    }
  }, [highlightedMessageId, messages]);

  const handleScroll = () => {
    const el = containerRef.current;
    if (!el || prependScrollAnchorRef.current) {
      return;
    }
    const distanceFromBottom =
      el.scrollHeight - el.scrollTop - el.clientHeight;
    const isNearBottom = distanceFromBottom <= NEAR_BOTTOM_THRESHOLD_PX;
    if (lastReportedNearBottomRef.current !== isNearBottom) {
      lastReportedNearBottomRef.current = isNearBottom;
      onNearBottomChange?.(isNearBottom);
    }
  };

  const handleLoadOlderClick = async () => {
    const el = containerRef.current;
    if (el) {
      prependScrollAnchorRef.current = {
        scrollHeight: el.scrollHeight,
        scrollTop: el.scrollTop,
      };
    }

    try {
      await onLoadOlder();
    } catch {
      prependScrollAnchorRef.current = null;
    }
  };

  return (
    <div className="chat-message-list-wrapper">
      <div
        className="chat-message-list"
        ref={containerRef}
        onScroll={handleScroll}
        role="log"
        aria-live="polite"
        aria-label="채널 메시지 목록"
      >
        {hasMore && !isLoading && (
          <div className="chat-load-older-wrapper">
            <button
              type="button"
              className="chat-secondary-button"
              disabled={isLoadingOlder}
              onClick={() => void handleLoadOlderClick()}
            >
              {isLoadingOlder ? "불러오는 중..." : "이전 메시지 더 보기"}
            </button>
          </div>
        )}

        {errorMessage && (
          <div className="chat-inline-error" role="alert">
            {errorMessage}
          </div>
        )}

        {isLoading ? (
          <div className="chat-message-empty">
            메시지를 불러오는 중입니다...
          </div>
        ) : messages.length === 0 ? (
          <div className="chat-message-empty">
            아직 메시지가 없습니다. 첫 메시지를 보내보세요.
          </div>
        ) : (
          <div className="chat-messages-stack">
            {messages.map((message, index) => {
              const currentDateKey = formatMessageDateKey(message.created_at);
              const prevDateKey =
                index > 0
                  ? formatMessageDateKey(messages[index - 1].created_at)
                  : null;
              const showDateDivider = currentDateKey !== prevDateKey;

              return (
                <Fragment key={message.id}>
                  {showDateDivider && (
                    <div className="chat-date-divider" role="separator">
                      <span>{formatMessageDateLabel(message.created_at)}</span>
                    </div>
                  )}
                  <MessageItem
                    message={message}
                    isOwn={message.sender_id === currentUserId}
                    isReadOnly={isReadOnly}
                    isHighlighted={highlightedMessageId === message.id}
                    onEdit={onEditMessage}
                    onDelete={onDeleteMessage}
                    onToggleReaction={onToggleReaction}
                    onOpenThread={onOpenThread}
                  />
                </Fragment>
              );
            })}
          </div>
        )}
      </div>

      {pendingNewCount > 0 && !isLoading && (
        <button
          type="button"
          className="chat-new-messages-pill"
          onClick={() => onJumpToLatest?.()}
        >
          새 메시지 {pendingNewCount > 99 ? "99+" : pendingNewCount}건 · 최신으로 이동 ↓
        </button>
      )}
    </div>
  );
}
