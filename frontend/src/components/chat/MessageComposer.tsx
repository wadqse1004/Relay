import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";

import { getChannelMentionTargets } from "../../api/chat";
import type { MentionInput, MentionTargetItem } from "../../types/mention";
import {
  extractUniqueMentionInputs,
  insertTrackedMention,
  reconcileTrackedMentions,
  type TrackedMention,
} from "../../utils/mentionTracker";

const MAX_MESSAGE_LENGTH = 4000;

type ActiveMentionTrigger = {
  start: number;
  end: number;
  query: string;
};

function findActiveMentionTrigger(
  text: string,
  cursorPos: number
): ActiveMentionTrigger | null {
  const beforeCursor = text.slice(0, cursorPos);
  const atIndex = beforeCursor.lastIndexOf("@");
  if (atIndex === -1) {
    return null;
  }

  if (atIndex > 0 && !/\s/.test(beforeCursor[atIndex - 1])) {
    return null;
  }

  const query = beforeCursor.slice(atIndex + 1);
  if (/\s/.test(query)) {
    return null;
  }

  return {
    start: atIndex,
    end: cursorPos,
    query,
  };
}

function getMentionTypeLabel(targetType: MentionTargetItem["target_type"]): string {
  if (targetType === "ALL") {
    return "채널 전체";
  }
  if (targetType === "DEPARTMENT") {
    return "부서";
  }
  return "멤버";
}

type MessageComposerProps = {
  channelId?: number;
  channelName: string;
  disabled: boolean;
  disabledReason?: string;
  ariaLabel?: string;
  placeholderText?: string;
  submitLabel?: string;
  onSend: (content: string, mentions?: MentionInput[]) => Promise<void>;
};

export default function MessageComposer({
  channelId,
  channelName,
  disabled,
  disabledReason,
  ariaLabel = "메시지 입력",
  placeholderText,
  submitLabel = "전송",
  onSend,
}: MessageComposerProps) {
  const [content, setContent] = useState("");
  const [trackedMentions, setTrackedMentions] = useState<TrackedMention[]>([]);
  const [mentionTrigger, setMentionTrigger] =
    useState<ActiveMentionTrigger | null>(null);
  const [mentionTargets, setMentionTargets] = useState<MentionTargetItem[]>([]);
  const [isLoadingMentions, setIsLoadingMentions] = useState(false);
  const [activeMentionIndex, setActiveMentionIndex] = useState(0);
  const [isSending, setIsSending] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");

  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const isComposingRef = useRef(false);
  const mentionFetchEpochRef = useRef(0);

  const isMentionOpen = Boolean(
    channelId !== undefined && !disabled && mentionTrigger !== null
  );

  useEffect(() => {
    if (!isMentionOpen || channelId === undefined || mentionTrigger === null) {
      return;
    }

    mentionFetchEpochRef.current += 1;
    const epoch = mentionFetchEpochRef.current;
    const query = mentionTrigger.query;

    const timer = window.setTimeout(() => {
      setIsLoadingMentions(true);
      void getChannelMentionTargets(channelId, query, 10)
        .then((items) => {
          if (epoch !== mentionFetchEpochRef.current) {
            return;
          }
          setMentionTargets(items);
          setActiveMentionIndex(0);
        })
        .catch(() => {
          if (epoch !== mentionFetchEpochRef.current) {
            return;
          }
          setMentionTargets([]);
        })
        .finally(() => {
          if (epoch === mentionFetchEpochRef.current) {
            setIsLoadingMentions(false);
          }
        });
    }, 80);

    return () => {
      window.clearTimeout(timer);
    };
  }, [isMentionOpen, channelId, mentionTrigger]);

  const handleSelectMention = (target: MentionTargetItem) => {
    if (!mentionTrigger) {
      return;
    }

    const { nextText, nextMentions, nextCursorPos } = insertTrackedMention(
      content,
      trackedMentions,
      mentionTrigger.start,
      mentionTrigger.end,
      target
    );

    setContent(nextText);
    setTrackedMentions(nextMentions);
    setMentionTrigger(null);
    setMentionTargets([]);
    setActiveMentionIndex(0);

    window.requestAnimationFrame(() => {
      const el = textareaRef.current;
      if (el) {
        el.focus();
        el.setSelectionRange(nextCursorPos, nextCursorPos);
      }
    });
  };

  const handleRemoveMentionChip = (mentionId: string) => {
    const target = trackedMentions.find((item) => item.id === mentionId);
    if (!target) {
      return;
    }

    const removeEnd =
      content[target.end] === " " ? target.end + 1 : target.end;
    const nextText =
      content.slice(0, target.start) + content.slice(removeEnd);
    const remaining = reconcileTrackedMentions(
      content,
      nextText,
      trackedMentions.filter((item) => item.id !== mentionId)
    );
    setContent(nextText);
    setTrackedMentions(remaining);
  };

  const submitMessage = async () => {
    if (disabled || isSending) {
      return;
    }

    const trimmed = content.trim();
    if (!trimmed) {
      setErrorMessage("메시지 내용을 입력해주세요.");
      return;
    }

    if (trimmed.length > MAX_MESSAGE_LENGTH) {
      setErrorMessage(
        `메시지는 최대 ${MAX_MESSAGE_LENGTH}자까지 입력할 수 있습니다.`
      );
      return;
    }

    const uniqueMentions = extractUniqueMentionInputs(trackedMentions);

    setErrorMessage("");
    setMentionTrigger(null);
    setMentionTargets([]);
    setIsSending(true);

    try {
      if (uniqueMentions.length > 0) {
        await onSend(trimmed, uniqueMentions);
      } else {
        await onSend(trimmed);
      }
      setContent("");
      setTrackedMentions([]);
    } catch (error) {
      const msg =
        error instanceof Error && error.message
          ? error.message
          : "메시지 전송에 실패했습니다.";
      setErrorMessage(msg);
      // 실패 시 사용자가 입력한 content와 trackedMentions를 그대로 보존
    } finally {
      setIsSending(false);
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void submitMessage();
  };

  const handleChange = (nextValue: string, cursorPos: number) => {
    const nextMentions = reconcileTrackedMentions(
      content,
      nextValue,
      trackedMentions
    );
    setContent(nextValue);
    setTrackedMentions(nextMentions);

    if (errorMessage) {
      setErrorMessage("");
    }

    if (channelId !== undefined && !isComposingRef.current) {
      const trigger = findActiveMentionTrigger(nextValue, cursorPos);
      setMentionTrigger(trigger);
      if (!trigger) {
        setMentionTargets([]);
      }
    }
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    // 한글 등 IME 조합 중 키 입력 오동작 방지
    if (
      isComposingRef.current ||
      event.nativeEvent.isComposing ||
      event.keyCode === 229
    ) {
      return;
    }

    if (isMentionOpen) {
      if (event.key === "Escape") {
        event.preventDefault();
        setMentionTrigger(null);
        setMentionTargets([]);
        return;
      }

      if (mentionTargets.length > 0) {
        if (event.key === "ArrowDown") {
          event.preventDefault();
          setActiveMentionIndex((prev) => (prev + 1) % mentionTargets.length);
          return;
        }
        if (event.key === "ArrowUp") {
          event.preventDefault();
          setActiveMentionIndex(
            (prev) => (prev - 1 + mentionTargets.length) % mentionTargets.length
          );
          return;
        }
        if (event.key === "Enter" || event.key === "Tab") {
          event.preventDefault();
          const chosen =
            mentionTargets[activeMentionIndex] ?? mentionTargets[0];
          if (chosen) {
            handleSelectMention(chosen);
          }
          return;
        }
      }
    }

    if (event.key !== "Enter" || event.shiftKey) {
      return;
    }

    event.preventDefault();
    void submitMessage();
  };

  const charCount = content.length;
  const isOverLimit = charCount > MAX_MESSAGE_LENGTH;
  const defaultPlaceholder =
    placeholderText ??
    `#${channelName}에 메시지 보내기 (@ 멘션, Enter 전송, Shift+Enter 줄바꿈)`;

  return (
    <form className="chat-composer" onSubmit={handleSubmit}>
      {disabled && disabledReason && (
        <div className="chat-composer-readonly" role="status">
          {disabledReason}
        </div>
      )}

      {errorMessage && (
        <div className="chat-inline-error" role="alert">
          {errorMessage}
        </div>
      )}

      {trackedMentions.length > 0 && (
        <div className="chat-mention-chips" aria-label="선택된 멘션 대상">
          {trackedMentions.map((item) => (
            <span key={item.id} className="chat-mention-chip">
              @{item.target.label}
              {item.target.department_name
                ? ` (${item.target.department_name})`
                : ""}
              <button
                type="button"
                className="chat-mention-chip-remove"
                aria-label={`${item.target.label} 멘션 제거`}
                onClick={() => handleRemoveMentionChip(item.id)}
              >
                ×
              </button>
            </span>
          ))}
        </div>
      )}

      <div className="chat-composer-input-anchor">
        {isMentionOpen && (
          <div
            className="chat-mention-dropdown"
            role="listbox"
            aria-label="채팅 멘션 대상 목록"
          >
            {isLoadingMentions ? (
              <div className="chat-mention-state">멘션 대상 검색 중...</div>
            ) : mentionTargets.length === 0 ? (
              <div className="chat-mention-state">
                일치하는 채널 멤버 또는 부서가 없습니다.
              </div>
            ) : (
              mentionTargets.map((target, idx) => (
                <button
                  key={`${target.target_type}-${target.target_id ?? "all"}`}
                  type="button"
                  role="option"
                  aria-selected={idx === activeMentionIndex}
                  className={`chat-mention-option ${
                    idx === activeMentionIndex ? "active" : ""
                  }`}
                  onMouseDown={(event) => {
                    event.preventDefault();
                    handleSelectMention(target);
                  }}
                >
                  <span className="chat-mention-option-main">
                    <strong>@{target.label}</strong>
                    {target.department_name && (
                      <small>{target.department_name}</small>
                    )}
                  </span>
                  <span
                    className={`chat-mention-type-badge ${target.target_type.toLowerCase()}`}
                  >
                    {getMentionTypeLabel(target.target_type)}
                  </span>
                </button>
              ))
            )}
          </div>
        )}

        <div className="chat-composer-input-row">
          <textarea
            ref={textareaRef}
            aria-label={ariaLabel}
            value={content}
            onChange={(event) =>
              handleChange(
                event.target.value,
                event.target.selectionStart ?? event.target.value.length
              )
            }
            onCompositionStart={() => {
              isComposingRef.current = true;
            }}
            onCompositionEnd={(event) => {
              isComposingRef.current = false;
              if (channelId !== undefined) {
                const targetEl = event.currentTarget;
                const trigger = findActiveMentionTrigger(
                  targetEl.value,
                  targetEl.selectionStart ?? targetEl.value.length
                );
                setMentionTrigger(trigger);
                if (!trigger) {
                  setMentionTargets([]);
                }
              }
            }}
            onKeyDown={handleKeyDown}
            placeholder={
              disabled
                ? disabledReason ?? "메시지를 입력할 수 없습니다."
                : defaultPlaceholder
            }
            rows={2}
            disabled={disabled || isSending}
          />

          <button
            type="submit"
            className="chat-primary-button chat-send-button"
            disabled={disabled || isSending || isOverLimit}
          >
            {isSending ? "전송 중..." : submitLabel}
          </button>
        </div>
      </div>

      <div className="chat-composer-footer">
        <span className="chat-composer-hint">
          @ 입력으로 멘션 · Enter로 전송 · Shift + Enter로 줄바꿈
        </span>
        <span
          className={`chat-char-count ${isOverLimit ? "over-limit" : ""}`}
        >
          {charCount} / {MAX_MESSAGE_LENGTH}
        </span>
      </div>
    </form>
  );
}
