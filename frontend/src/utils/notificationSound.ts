import type {
  NotificationSettings,
  NotificationSoundId,
  NotificationSoundPlayResult,
} from "../types/notificationUx";
import { getNotificationSoundOption } from "./notificationSettings";

export const DEFAULT_SOUND_COOLDOWN_MS = 1000;
const MAX_PLAYED_NOTIFICATION_IDS = 500;

export interface PlayableAudio {
  src: string;
  volume: number;
  currentTime: number;
  paused?: boolean;
  ended?: boolean;
  play: () => Promise<void> | void;
  pause: () => void;
  addEventListener?: (
    type: string,
    listener: EventListenerOrEventListenerObject
  ) => void;
  removeEventListener?: (
    type: string,
    listener: EventListenerOrEventListenerObject
  ) => void;
}

export type AudioFactory = (src: string) => PlayableAudio;

export type NotificationSoundManagerOptions = {
  cooldownMs?: number;
  now?: () => number;
  audioFactory?: AudioFactory;
};

function defaultAudioFactory(src: string): PlayableAudio {
  const audio = new Audio(src);
  audio.preload = "auto";
  return audio;
}

function isAutoplayBlockedError(error: unknown): boolean {
  if (!error || typeof error !== "object") {
    return false;
  }
  const name = (error as { name?: unknown }).name;
  return name === "NotAllowedError";
}

export class NotificationSoundManager {
  private readonly cooldownMs: number;
  private readonly now: () => number;
  private readonly audioFactory: AudioFactory;

  private readonly playedNotificationIds = new Set<number>();
  private lastPlayedAt = -Infinity;
  private activeAudio: PlayableAudio | null = null;
  private activeSoundId: NotificationSoundId | null = null;
  private isActivePlaying = false;
  private hasUserInteraction = false;
  private unlockCleanup: (() => void) | null = null;

  constructor(options: NotificationSoundManagerOptions = {}) {
    this.cooldownMs = options.cooldownMs ?? DEFAULT_SOUND_COOLDOWN_MS;
    this.now = options.now ?? (() => Date.now());
    this.audioFactory = options.audioFactory ?? defaultAudioFactory;
  }

  public armAutoplayUnlock(): () => void {
    if (typeof window === "undefined") {
      return () => undefined;
    }

    if (this.hasUserInteraction) {
      return () => undefined;
    }

    if (this.unlockCleanup) {
      return this.unlockCleanup;
    }

    const markUnlocked = () => {
      this.hasUserInteraction = true;
      if (this.unlockCleanup) {
        this.unlockCleanup();
        this.unlockCleanup = null;
      }
    };

    window.addEventListener("pointerdown", markUnlocked, { passive: true });
    window.addEventListener("keydown", markUnlocked, { passive: true });

    this.unlockCleanup = () => {
      window.removeEventListener("pointerdown", markUnlocked);
      window.removeEventListener("keydown", markUnlocked);
    };

    return this.unlockCleanup;
  }

  public getHasUserInteraction(): boolean {
    return this.hasUserInteraction;
  }

  private rememberNotificationId(notificationId: number): void {
    this.playedNotificationIds.add(notificationId);
    while (this.playedNotificationIds.size > MAX_PLAYED_NOTIFICATION_IDS) {
      const oldest = this.playedNotificationIds.values().next().value;
      if (oldest === undefined) {
        break;
      }
      this.playedNotificationIds.delete(oldest);
    }
  }

  private isAudioCurrentlyPlaying(): boolean {
    if (!this.activeAudio) {
      return false;
    }
    if (this.activeAudio.ended === true || this.activeAudio.paused === true) {
      this.isActivePlaying = false;
      return false;
    }
    return this.isActivePlaying;
  }

  private async playSource(
    soundId: NotificationSoundId,
    volumePercent: number,
    options: { stopPrevious: boolean }
  ): Promise<NotificationSoundPlayResult> {
    if (
      typeof Audio === "undefined" &&
      this.audioFactory === defaultAudioFactory
    ) {
      return { played: false, reason: "unsupported" };
    }

    const clampedVolume = Math.max(0, Math.min(100, Math.round(volumePercent)));
    if (clampedVolume <= 0) {
      return { played: false, reason: "muted" };
    }

    if (options.stopPrevious) {
      this.stopAll();
    }

    const soundOption = getNotificationSoundOption(soundId);
    let audio: PlayableAudio;
    try {
      audio = this.audioFactory(soundOption.src);
    } catch {
      return { played: false, reason: "playback-error" };
    }

    audio.volume = clampedVolume / 100;
    try {
      audio.currentTime = 0;
    } catch {
      // ignore if media not yet seekable
    }

    const markFinished = () => {
      if (this.activeAudio === audio) {
        this.isActivePlaying = false;
      }
    };

    audio.addEventListener?.("ended", markFinished);
    audio.addEventListener?.("pause", markFinished);
    audio.addEventListener?.("error", markFinished);

    this.activeAudio = audio;
    this.activeSoundId = soundId;
    this.isActivePlaying = true;

    try {
      const result = audio.play();
      if (result && typeof (result as Promise<void>).then === "function") {
        await result;
      }
      return { played: true };
    } catch (error) {
      markFinished();
      if (isAutoplayBlockedError(error)) {
        return { played: false, reason: "autoplay-blocked" };
      }
      return { played: false, reason: "playback-error" };
    }
  }

  public async playForNotification(
    notificationId: number,
    settings: NotificationSettings
  ): Promise<NotificationSoundPlayResult> {
    if (!settings.soundEnabled) {
      return { played: false, reason: "disabled" };
    }

    if (settings.volume <= 0) {
      return { played: false, reason: "muted" };
    }

    if (this.playedNotificationIds.has(notificationId)) {
      return { played: false, reason: "duplicate" };
    }

    const currentTime = this.now();
    if (currentTime - this.lastPlayedAt < this.cooldownMs) {
      this.rememberNotificationId(notificationId);
      return { played: false, reason: "cooldown" };
    }

    if (
      this.isAudioCurrentlyPlaying() &&
      this.activeSoundId === settings.soundId
    ) {
      this.rememberNotificationId(notificationId);
      return { played: false, reason: "already-playing" };
    }

    this.rememberNotificationId(notificationId);
    const playResult = await this.playSource(
      settings.soundId,
      settings.volume,
      { stopPrevious: true }
    );

    if (playResult.played) {
      this.lastPlayedAt = this.now();
    }

    return playResult;
  }

  public async previewSound(
    soundId: NotificationSoundId,
    volumePercent: number
  ): Promise<NotificationSoundPlayResult> {
    this.hasUserInteraction = true;
    return this.playSource(soundId, volumePercent, { stopPrevious: true });
  }

  public stopAll(): void {
    if (this.activeAudio) {
      try {
        this.activeAudio.pause();
        this.activeAudio.currentTime = 0;
      } catch {
        // ignore audio teardown errors
      }
    }
    this.activeAudio = null;
    this.activeSoundId = null;
    this.isActivePlaying = false;
  }

  public reset(): void {
    this.stopAll();
    this.playedNotificationIds.clear();
    this.lastPlayedAt = -Infinity;
  }
}

export const notificationSoundManager = new NotificationSoundManager();
