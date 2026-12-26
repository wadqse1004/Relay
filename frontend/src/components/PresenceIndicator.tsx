import type { PresenceStatus } from "../types/presence";
import {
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
      {showLastSeen && status === "OFFLINE" && (
        <span className="presence-last-seen">
          마지막 접속: {lastSeenText}
        </span>
      )}
    </span>
  );
}
