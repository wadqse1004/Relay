import { useRef, useState, type FormEvent, type KeyboardEvent } from "react";

const MAX_MESSAGE_LENGTH = 4000;

type MessageComposerProps = {
  channelName: string;
  disabled: boolean;
  disabledReason?: string;
  ariaLabel?: string;
  placeholderText?: string;
  submitLabel?: string;
  onSend: (content: string) => Promise<void>;
};

export default function MessageComposer({
  channelName,
  disabled,
  disabledReason,
  ariaLabel = "메시지 입력",
  placeholderText,
  submitLabel = "전송",
  onSend,
}: MessageComposerProps) {
  const [content, setContent] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const isComposingRef = useRef(false);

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

    setErrorMessage("");
    setIsSending(true);

    try {
      await onSend(trimmed);
      setContent("");
    } catch (error) {
      const msg =
        error instanceof Error && error.message
          ? error.message
          : "메시지 전송에 실패했습니다.";
      setErrorMessage(msg);
      // 실패 시 사용자가 입력한 content를 그대로 보존
    } finally {
      setIsSending(false);
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void submitMessage();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== "Enter" || event.shiftKey) {
      return;
    }

    // 한글 등 IME 조합 중 Enter 입력 시 오동작 방지
    if (
      isComposingRef.current ||
      event.nativeEvent.isComposing ||
      event.keyCode === 229
    ) {
      return;
    }

    event.preventDefault();
    void submitMessage();
  };

  const charCount = content.length;
  const isOverLimit = charCount > MAX_MESSAGE_LENGTH;
  const defaultPlaceholder =
    placeholderText ??
    `#${channelName}에 메시지 보내기 (Enter 전송, Shift+Enter 줄바꿈)`;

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

      <div className="chat-composer-input-row">
        <textarea
          aria-label={ariaLabel}
          value={content}
          onChange={(event) => {
            setContent(event.target.value);
            if (errorMessage) {
              setErrorMessage("");
            }
          }}
          onCompositionStart={() => {
            isComposingRef.current = true;
          }}
          onCompositionEnd={() => {
            isComposingRef.current = false;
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

      <div className="chat-composer-footer">
        <span className="chat-composer-hint">
          Enter로 전송 · Shift + Enter로 줄바꿈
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
