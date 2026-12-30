import type { PresenceStatus } from "../types/presence";
import {
  formatExactDateTime,
  formatLastSeen,
  getPresenceAriaLabel,
  getPresenceLabel,
} from "../utils/presenceState";

type PresenceIndicatorProps = {
  status: PresenceStatus;
  lastSeenAt?: string | null;
  showLabel?: boolean;
  showLastSeen?: boolean;
  size?: "sm" | "md";
};

export default function PresenceIndicator({
  status,
  lastSeenAt = null,
  showLabel = false,
  showLastSeen = false,
  size = "md",
}: PresenceIndicatorProps) {
  const statusClass = status.toLowerCase();
  const ariaLabel = getPresenceAriaLabel(status, lastSeenAt);
  const label = getPresenceLabel(status);
  const lastSeenText =
    status === "OFFLINE" ? formatLastSeen(lastSeenAt) : null;
  const exactLastSeen =
    status === "OFFLINE" ? formatExactDateTime(lastSeenAt) : null;

  return (
    <span
      className={`presence-indicator ${statusClass} size-${size}`}
      role="status"
      aria-label={ariaLabel}
      title={ariaLabel}
      data-presence-status={status}
    >
      <span className={`presence-dot ${statusClass}`} aria-hidden="true" />
      {showLabel && <span className="presence-label">{label}</span>}
      {showLastSeen && status === "ONLINE" && (
        <span className="presence-last-seen online-text">현재 접속 중</span>
      )}
      {showLastSeen && status === "OFFLINE" && (
        <span
          className="presence-last-seen"
          title={exactLastSeen ? `마지막 접속: ${exactLastSeen}` : "접속 기록 없음"}
        >
          마지막 접속: {lastSeenText}
        </span>
      )}
      {showLastSeen && status === "UNKNOWN" && (
        <span className="presence-last-seen unknown-text">
          접속 상태 확인 불가
        </span>
      )}
    </span>
  );
}
