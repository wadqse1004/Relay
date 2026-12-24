import type { MessageItem as ChatMessage } from "../../types/chat";
import { formatMessageTime } from "../../utils/chatMessages";

type MessageItemProps = {
  message: ChatMessage;
  isOwn: boolean;
};

export default function MessageItem({ message, isOwn }: MessageItemProps) {
  return (
    <article
      className={`chat-message-item ${isOwn ? "own" : "other"}`}
      data-message-id={message.id}
    >
      <div className="chat-message-bubble">
        <div className="chat-message-meta">
          <strong className="chat-message-sender">
            {message.sender_name}
            {isOwn && <span className="chat-message-self-tag">나</span>}
          </strong>
          <span className="chat-message-time">
            {formatMessageTime(message.created_at)}
          </span>
        </div>

        {/* XSS 방지를 위해 React 텍스트 노드로 안전하게 렌더링 */}
        <p className="chat-message-content">{message.content}</p>
      </div>
    </article>
  );
}
