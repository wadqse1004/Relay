import type { NotificationItem } from "./notification";

export type NotificationSoundId = "classic" | "soft" | "digital";

export type ToastDurationSeconds = 3 | 5 | 10;

export type NotificationSettings = {
  soundEnabled: boolean;
  soundId: NotificationSoundId;
  volume: number;
  toastEnabled: boolean;
  toastDurationSeconds: ToastDurationSeconds;
};

export type NotificationSoundOption = {
  id: NotificationSoundId;
  label: string;
  description: string;
  src: string;
  durationLabel: string;
};

export type NotificationSoundFailureReason =
  | "disabled"
  | "muted"
  | "cooldown"
  | "duplicate"
  | "already-playing"
  | "autoplay-blocked"
  | "playback-error"
  | "unsupported";

export type NotificationSoundPlayResult = {
  played: boolean;
  reason?: NotificationSoundFailureReason;
};

export type NotificationToastEntry = {
  notification: NotificationItem;
  durationMs: number;
  remainingMs: number;
  isPaused: boolean;
  isExiting: boolean;
};
