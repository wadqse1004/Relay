import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  DEFAULT_NOTIFICATION_SETTINGS,
  getNotificationSettingsStorageKey,
  loadNotificationSettings,
  resetNotificationSettings,
  sanitizeNotificationSettings,
  saveNotificationSettings,
  subscribeNotificationSettingsSync,
} from "./notificationSettings";

describe("notificationSettings", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("returns default settings when storage is empty", () => {
    expect(loadNotificationSettings(2)).toEqual(DEFAULT_NOTIFICATION_SETTINGS);
  });

  it("persists and isolates settings per user ID", () => {
    saveNotificationSettings(2, {
      soundEnabled: false,
      soundId: "digital",
      volume: 85,
      toastEnabled: true,
      toastDurationSeconds: 10,
    });
    saveNotificationSettings(3, {
      soundEnabled: true,
      soundId: "soft",
      volume: 30,
      toastEnabled: false,
      toastDurationSeconds: 3,
    });

    expect(loadNotificationSettings(2)).toEqual({
      soundEnabled: false,
      soundId: "digital",
      volume: 85,
      toastEnabled: true,
      toastDurationSeconds: 10,
    });
    expect(loadNotificationSettings(3)).toEqual({
      soundEnabled: true,
      soundId: "soft",
      volume: 30,
      toastEnabled: false,
      toastDurationSeconds: 3,
    });
  });

  it("recovers safely from corrupted JSON and out-of-range values", () => {
    window.localStorage.setItem(
      getNotificationSettingsStorageKey(2),
      "{corrupted-json"
    );
    expect(loadNotificationSettings(2)).toEqual(DEFAULT_NOTIFICATION_SETTINGS);

    expect(
      sanitizeNotificationSettings({
        soundEnabled: "yes",
        soundId: "unknown-tone",
        volume: 999,
        toastEnabled: 1,
        toastDurationSeconds: 99,
      })
    ).toEqual({
      soundEnabled: true,
      soundId: "classic",
      volume: 100,
      toastEnabled: true,
      toastDurationSeconds: 5,
    });

    expect(sanitizeNotificationSettings({ volume: -20 }).volume).toBe(0);
    expect(sanitizeNotificationSettings({ volume: Number.NaN }).volume).toBe(
      DEFAULT_NOTIFICATION_SETTINGS.volume
    );
  });

  it("resets user settings back to defaults", () => {
    saveNotificationSettings(2, {
      soundEnabled: false,
      soundId: "soft",
      volume: 15,
      toastEnabled: false,
      toastDurationSeconds: 3,
    });

    const restored = resetNotificationSettings(2);
    expect(restored).toEqual(DEFAULT_NOTIFICATION_SETTINGS);
    expect(loadNotificationSettings(2)).toEqual(DEFAULT_NOTIFICATION_SETTINGS);
  });

  it("syncs settings updates across tabs via storage events for matching user only", () => {
    const onChange = vi.fn();
    const unsubscribe = subscribeNotificationSettingsSync(2, onChange);

    // Other user's key should be ignored
    window.dispatchEvent(
      new StorageEvent("storage", {
        key: getNotificationSettingsStorageKey(3),
        newValue: JSON.stringify({ ...DEFAULT_NOTIFICATION_SETTINGS, volume: 10 }),
      })
    );
    expect(onChange).not.toHaveBeenCalled();

    // Matching user's key should propagate sanitized settings
    window.dispatchEvent(
      new StorageEvent("storage", {
        key: getNotificationSettingsStorageKey(2),
        newValue: JSON.stringify({
          soundEnabled: true,
          soundId: "digital",
          volume: 75,
          toastEnabled: true,
          toastDurationSeconds: 3,
        }),
      })
    );

    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith({
      soundEnabled: true,
      soundId: "digital",
      volume: 75,
      toastEnabled: true,
      toastDurationSeconds: 3,
    });

    unsubscribe();
  });
});
