import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";

import { usePresence } from "../../hooks/usePresence";
import type { MessageItem as ChatMessage } from "../../types/chat";
import {
  DEFAULT_REACTION_EMOJIS,
  formatMessageTime,
} from "../../utils/chatMessages";
import PresenceIndicator from "../PresenceIndicator";

const MAX_MESSAGE_LENGTH = 4000;
const MENTION_TOKEN_REGEX = /(^|\s)(@[A-Za-z0-9가-힣_-]+)/g;

function renderSafeContentWithMentions(content: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let lastIndex = 0;
  let keyIdx = 0;

  for (const match of content.matchAll(MENTION_TOKEN_REGEX)) {
    const fullMatch = match[0];
    const leadingSpace = match[1] ?? "";
    const mentionToken = match[2] ?? "";
    const matchIndex = match.index ?? 0;
    const tokenStart = matchIndex + leadingSpace.length;

    if (tokenStart > lastIndex) {
      nodes.push(content.slice(lastIndex, tokenStart));
    }

    nodes.push(
      <span key={`mention-${keyIdx++}`} className="chat-mention-highlight">
        {mentionToken}
      </span>
    );
    lastIndex = matchIndex + fullMatch.length;
  }

  if (lastIndex < content.length) {
    nodes.push(content.slice(lastIndex));
  }

  return nodes.length > 0 ? nodes : [content];
}

type MessageItemProps = {
  message: ChatMessage;
  isOwn: boolean;
  isReadOnly?: boolean;
  isThreadReply?: boolean;
  isThreadParentPreview?: boolean;
  isHighlighted?: boolean;
  onEdit?: (messageId: number, content: string) => Promise<void>;
  onDelete?: (messageId: number) => Promise<void>;
  onToggleReaction?: (
    messageId: number,
    emoji: string,
    currentlyReacted: boolean
  ) => Promise<void>;
  onOpenThread?: (message: ChatMessage) => void;
};

export default function MessageItem({
  message,
  isOwn,
  isReadOnly = false,
  isThreadReply = false,
  isThreadParentPreview = false,
  isHighlighted = false,
  onEdit,
  onDelete,
  onToggleReaction,
  onOpenThread,
}: MessageItemProps) {
  const [isEditing, setIsEditing] = useState(false);
  const [editDraft, setEditDraft] = useState(message.content);
  const [isSavingEdit, setIsSavingEdit] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [isReactionPickerOpen, setIsReactionPickerOpen] = useState(false);
  const [pendingEmoji, setPendingEmoji] = useState<string | null>(null);
  const [actionError, setActionError] = useState("");
  const isComposingRef = useRef(false);
  const { getUserPresence } = usePresence();
  const senderPresence = getUserPresence(message.sender_id);

  // 메시지가 삭제 상태가 되면 열려 있던 편집/삭제/리액션 UI 즉시 정리
  const effectiveIsEditing = isEditing && !message.is_deleted;
  const effectiveConfirmingDelete = confirmingDelete && !message.is_deleted;
  const effectivePickerOpen = isReactionPickerOpen && !message.is_deleted;

  useEffect(() => {
    if (!effectivePickerOpen) {
      return;
    }
    const handleKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape") {
        setIsReactionPickerOpen(false);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [effectivePickerOpen]);

  const reactions = message.is_deleted ? [] : (message.reactions ?? []);
  const replyCount = message.reply_count ?? 0;

  const canModify = isOwn && !message.is_deleted && !isReadOnly;
  const canReact = !message.is_deleted && !isReadOnly && Boolean(onToggleReaction);
  const showThreadButton =
    !isThreadReply &&
    !isThreadParentPreview &&
    Boolean(onOpenThread) &&
    (!message.is_deleted || replyCount > 0);

  const handleStartEdit = () => {
    setEditDraft(message.content);
    setActionError("");
    setConfirmingDelete(false);
    setIsReactionPickerOpen(false);
    setIsEditing(true);
  };

  const handleCancelEdit = () => {
    setIsEditing(false);
    setEditDraft(message.content);
    setActionError("");
  };

  const handleSaveEdit = async () => {
    if (!onEdit || isSavingEdit) {
      return;
    }
    const trimmed = editDraft.trim();
    if (!trimmed) {
      setActionError("메시지 내용을 입력해주세요.");
      return;
    }
    if (trimmed.length > MAX_MESSAGE_LENGTH) {
      setActionError(
        `메시지는 최대 ${MAX_MESSAGE_LENGTH}자까지 입력할 수 있습니다.`
      );
      return;
    }

    setActionError("");
    setIsSavingEdit(true);
    try {
      await onEdit(message.id, trimmed);
      setIsEditing(false);
    } catch (error) {
      setActionError(
        error instanceof Error && error.message
          ? error.message
          : "메시지 수정에 실패했습니다."
      );
      // 실패 시 사용자가 수정 중이던 editDraft 그대로 보존
    } finally {
      setIsSavingEdit(false);
    }
  };

  const handleEditKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      handleCancelEdit();
      return;
    }
    if (event.key === "Enter" && !event.shiftKey) {
      if (
        isComposingRef.current ||
        event.nativeEvent.isComposing ||
        event.keyCode === 229
      ) {
        return;
      }
      event.preventDefault();
      void handleSaveEdit();
    }
  };

  const handleConfirmDelete = async () => {
    if (!onDelete || isDeleting) {
      return;
    }
    setActionError("");
    setIsDeleting(true);
    try {
      await onDelete(message.id);
      setConfirmingDelete(false);
    } catch (error) {
      setActionError(
        error instanceof Error && error.message
          ? error.message
          : "메시지 삭제에 실패했습니다."
      );
    } finally {
      setIsDeleting(false);
    }
  };

  const handleReactionClick = async (emoji: string) => {
    if (!onToggleReaction || !canReact || pendingEmoji !== null) {
      return;
    }
    const existing = reactions.find((r) => r.emoji === emoji);
    const currentlyReacted = Boolean(existing?.reacted_by_me);

    setActionError("");
    setPendingEmoji(emoji);
    setIsReactionPickerOpen(false);
    try {
      await onToggleReaction(message.id, emoji, currentlyReacted);
    } catch (error) {
      setActionError(
        error instanceof Error && error.message
          ? error.message
          : "리액션 처리에 실패했습니다."
      );
    } finally {
      setPendingEmoji(null);
    }
  };

  return (
    <article
      className={`chat-message-item ${isOwn ? "own" : "other"} ${
        message.is_deleted ? "deleted" : ""
      } ${isThreadParentPreview ? "thread-parent-preview" : ""} ${
        isHighlighted ? "highlighted" : ""
      }`}
      data-message-id={message.id}
    >
      <div className="chat-message-bubble">
        <div className="chat-message-meta">
          <strong className="chat-message-sender">
            <PresenceIndicator
              status={senderPresence.status}
              lastSeenAt={senderPresence.last_seen_at}
              size="sm"
            />
            {message.sender_name}
            {isOwn && <span className="chat-message-self-tag">나</span>}
          </strong>
          <div className="chat-message-meta-right">
            <span className="chat-message-time">
              {formatMessageTime(message.created_at)}
            </span>
            {message.is_edited && !message.is_deleted && (
              <span className="chat-message-edited">(수정됨)</span>
            )}
          </div>
        </div>

        {message.is_deleted ? (
          <p className="chat-message-deleted">삭제된 메시지입니다.</p>
        ) : effectiveIsEditing ? (
          <div className="chat-message-edit-box">
            <textarea
              aria-label="메시지 수정 입력"
              value={editDraft}
              onChange={(event) => {
                setEditDraft(event.target.value);
                if (actionError) {
                  setActionError("");
                }
              }}
              onCompositionStart={() => {
                isComposingRef.current = true;
              }}
              onCompositionEnd={() => {
                isComposingRef.current = false;
              }}
              onKeyDown={handleEditKeyDown}
              rows={2}
              disabled={isSavingEdit}
            />
            <div className="chat-message-edit-actions">
              <button
                type="button"
                className="chat-primary-button small"
                disabled={isSavingEdit}
                onClick={() => void handleSaveEdit()}
              >
                {isSavingEdit ? "저장 중..." : "저장"}
              </button>
              <button
                type="button"
                className="chat-secondary-button small"
                disabled={isSavingEdit}
                onClick={handleCancelEdit}
              >
                취소
              </button>
            </div>
          </div>
        ) : (
          /* XSS 방지를 위해 React 텍스트 노드 + 안전한 멘션 하이라이트만 렌더링 */
          <p className="chat-message-content">
            {renderSafeContentWithMentions(message.content)}
          </p>
        )}

        {actionError && (
          <div className="chat-inline-error chat-message-error" role="alert">
            {actionError}
          </div>
        )}

        {reactions.length > 0 && (
          <div className="chat-reaction-list" aria-label="메시지 리액션 목록">
            {reactions.map((reaction) => (
              <button
                key={reaction.emoji}
                type="button"
                className={`chat-reaction-chip ${
                  reaction.reacted_by_me ? "reacted" : ""
                }`}
                aria-pressed={reaction.reacted_by_me}
                aria-label={`${reaction.emoji} 리액션 ${reaction.count}개`}
                disabled={!canReact || pendingEmoji !== null}
                onClick={() => void handleReactionClick(reaction.emoji)}
              >
                <span aria-hidden="true">{reaction.emoji}</span>
                <span className="chat-reaction-count">{reaction.count}</span>
              </button>
            ))}
          </div>
        )}

        {!effectiveIsEditing && (canReact || showThreadButton || canModify) && (
          <div className="chat-message-actions">
            {canReact && (
              <div className="chat-reaction-picker-anchor">
                <button
                  type="button"
                  className="chat-action-button"
                  aria-label="리액션 추가"
                  aria-expanded={effectivePickerOpen}
                  disabled={pendingEmoji !== null}
                  onClick={() => setIsReactionPickerOpen((prev) => !prev)}
                >
                  😊 리액션
                </button>
                {effectivePickerOpen && (
                  <div
                    className="chat-reaction-picker"
                    role="menu"
                    aria-label="이모지 선택"
                  >
                    {DEFAULT_REACTION_EMOJIS.map((emoji) => (
                      <button
                        key={emoji}
                        type="button"
                        className="chat-reaction-option"
                        role="menuitem"
                        aria-label={`이모지 ${emoji}`}
                        onClick={() => void handleReactionClick(emoji)}
                      >
                        {emoji}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {showThreadButton && onOpenThread && (
              <button
                type="button"
                className={`chat-action-button ${
                  replyCount > 0 ? "has-replies" : ""
                }`}
                onClick={() => onOpenThread(message)}
              >
                {replyCount > 0
                  ? message.is_deleted
                    ? `답글 ${replyCount}개 보기`
                    : `답글 ${replyCount}개`
                  : "답글"}
              </button>
            )}

            {canModify && onEdit && (
              <button
                type="button"
                className="chat-action-button"
                onClick={handleStartEdit}
              >
                수정
              </button>
            )}

            {canModify && onDelete && (
              effectiveConfirmingDelete ? (
                <span className="chat-confirm-group">
                  <button
                    type="button"
                    className="chat-danger-button small"
                    disabled={isDeleting}
                    onClick={() => void handleConfirmDelete()}
                  >
                    {isDeleting ? "삭제 중..." : "삭제 확인"}
                  </button>
                  <button
                    type="button"
                    className="chat-secondary-button small"
                    disabled={isDeleting}
                    onClick={() => setConfirmingDelete(false)}
                  >
                    취소
                  </button>
                </span>
              ) : (
                <button
                  type="button"
                  className="chat-action-button danger"
                  onClick={() => {
                    setConfirmingDelete(true);
                    setIsReactionPickerOpen(false);
                    setActionError("");
                  }}
                >
                  삭제
                </button>
              )
            )}
          </div>
        )}
      </div>
    </article>
  );
}
