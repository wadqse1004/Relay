import type {
  NotificationSettings,
  NotificationSoundId,
  NotificationSoundOption,
  ToastDurationSeconds,
} from "../types/notificationUx";

export const NOTIFICATION_SETTINGS_KEY_PREFIX =
  "relay:notification-settings:";
const SETTINGS_SYNC_CHANNEL_NAME = "relay:notification-settings-sync";

export const ALLOWED_TOAST_DURATIONS: readonly ToastDurationSeconds[] = [
  3, 5, 10,
];

export const NOTIFICATION_SOUND_OPTIONS: readonly NotificationSoundOption[] = [
  {
    id: "classic",
    label: "Relay Classic",
    description: "경쾌하고 명확한 기본 상승형 3음 차임",
    src: "/sounds/relay-classic.wav",
    durationLabel: "0.38초",
  },
  {
    id: "soft",
    label: "Relay Soft",
    description: "사무실에서 반복 청취해도 부담이 적은 부드러운 음색",
    src: "/sounds/relay-soft.wav",
    durationLabel: "0.50초",
  },
  {
    id: "digital",
    label: "Relay Digital",
    description: "짧고 선명하게 구분되는 전자음",
    src: "/sounds/relay-digital.wav",
    durationLabel: "0.28초",
  },
];

const VALID_SOUND_IDS = new Set<string>(
  NOTIFICATION_SOUND_OPTIONS.map((option) => option.id)
);

export const DEFAULT_NOTIFICATION_SETTINGS: NotificationSettings = {
  soundEnabled: true,
  soundId: "classic",
  volume: 60,
  toastEnabled: true,
  toastDurationSeconds: 5,
};

export function getNotificationSoundOption(
  soundId: NotificationSoundId
): NotificationSoundOption {
  return (
    NOTIFICATION_SOUND_OPTIONS.find((option) => option.id === soundId) ??
    NOTIFICATION_SOUND_OPTIONS[0]
  );
}

export function getNotificationSettingsStorageKey(userId: number): string {
  return `${NOTIFICATION_SETTINGS_KEY_PREFIX}${userId}`;
}

export function sanitizeNotificationSettings(
  raw: unknown
): NotificationSettings {
  if (!raw || typeof raw !== "object") {
    return { ...DEFAULT_NOTIFICATION_SETTINGS };
  }

  const candidate = raw as Record<string, unknown>;

  const soundEnabled =
    typeof candidate.soundEnabled === "boolean"
      ? candidate.soundEnabled
      : DEFAULT_NOTIFICATION_SETTINGS.soundEnabled;

  const soundId: NotificationSoundId =
    typeof candidate.soundId === "string" && VALID_SOUND_IDS.has(candidate.soundId)
      ? (candidate.soundId as NotificationSoundId)
      : DEFAULT_NOTIFICATION_SETTINGS.soundId;

  let volume = DEFAULT_NOTIFICATION_SETTINGS.volume;
  if (typeof candidate.volume === "number" && Number.isFinite(candidate.volume)) {
    volume = Math.max(0, Math.min(100, Math.round(candidate.volume)));
  }

  const toastEnabled =
    typeof candidate.toastEnabled === "boolean"
      ? candidate.toastEnabled
      : DEFAULT_NOTIFICATION_SETTINGS.toastEnabled;

  const toastDurationSeconds: ToastDurationSeconds =
    typeof candidate.toastDurationSeconds === "number" &&
    (ALLOWED_TOAST_DURATIONS as readonly number[]).includes(
      candidate.toastDurationSeconds
    )
      ? (candidate.toastDurationSeconds as ToastDurationSeconds)
      : DEFAULT_NOTIFICATION_SETTINGS.toastDurationSeconds;

  return {
    soundEnabled,
    soundId,
    volume,
    toastEnabled,
    toastDurationSeconds,
  };
}

export function loadNotificationSettings(userId: number): NotificationSettings {
  if (typeof window === "undefined") {
    return { ...DEFAULT_NOTIFICATION_SETTINGS };
  }

  try {
    const raw = window.localStorage.getItem(
      getNotificationSettingsStorageKey(userId)
    );
    if (!raw) {
      return { ...DEFAULT_NOTIFICATION_SETTINGS };
    }
    const parsed: unknown = JSON.parse(raw);
    return sanitizeNotificationSettings(parsed);
  } catch {
    return { ...DEFAULT_NOTIFICATION_SETTINGS };
  }
}

export function saveNotificationSettings(
  userId: number,
  settings: NotificationSettings
): NotificationSettings {
  const sanitized = sanitizeNotificationSettings(settings);

  if (typeof window === "undefined") {
    return sanitized;
  }

  try {
    window.localStorage.setItem(
      getNotificationSettingsStorageKey(userId),
      JSON.stringify(sanitized)
    );
  } catch {
    // localStorage quota/disabled errors must not break notification UX
  }

  if (typeof BroadcastChannel !== "undefined") {
    try {
      const channel = new BroadcastChannel(SETTINGS_SYNC_CHANNEL_NAME);
      channel.postMessage({ userId, settings: sanitized });
      channel.close();
    } catch {
      // BroadcastChannel is optional acceleration on top of storage events
    }
  }

  return sanitized;
}

export function resetNotificationSettings(
  userId: number
): NotificationSettings {
  return saveNotificationSettings(userId, DEFAULT_NOTIFICATION_SETTINGS);
}

export function subscribeNotificationSettingsSync(
  userId: number,
  onChange: (settings: NotificationSettings) => void
): () => void {
  if (typeof window === "undefined") {
    return () => undefined;
  }

  const storageKey = getNotificationSettingsStorageKey(userId);

  const handleStorage = (event: StorageEvent) => {
    if (event.key !== storageKey) {
      return;
    }

    if (!event.newValue) {
      onChange({ ...DEFAULT_NOTIFICATION_SETTINGS });
      return;
    }

    try {
      onChange(sanitizeNotificationSettings(JSON.parse(event.newValue)));
    } catch {
      onChange({ ...DEFAULT_NOTIFICATION_SETTINGS });
    }
  };

  window.addEventListener("storage", handleStorage);

  let channel: BroadcastChannel | null = null;
  if (typeof BroadcastChannel !== "undefined") {
    try {
      channel = new BroadcastChannel(SETTINGS_SYNC_CHANNEL_NAME);
      channel.onmessage = (event: MessageEvent) => {
        const payload = event.data as
          | { userId?: number; settings?: unknown }
          | undefined;
        if (payload && payload.userId === userId) {
          onChange(sanitizeNotificationSettings(payload.settings));
        }
      };
    } catch {
      channel = null;
    }
  }

  return () => {
    window.removeEventListener("storage", handleStorage);
    if (channel) {
      try {
        channel.close();
      } catch {
        // ignore close errors
      }
    }
  };
}
