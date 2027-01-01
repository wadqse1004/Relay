import { describe, expect, it, vi } from "vitest";

import { DEFAULT_NOTIFICATION_SETTINGS } from "./notificationSettings";
import {
  NotificationSoundManager,
  type PlayableAudio,
} from "./notificationSound";

type MockAudioInstance = PlayableAudio & {
  playMock: ReturnType<typeof vi.fn>;
  pauseMock: ReturnType<typeof vi.fn>;
  triggerEnded: () => void;
};

function createMockAudioFactory(
  playImpl?: () => Promise<void> | void
): {
  factory: (src: string) => PlayableAudio;
  created: MockAudioInstance[];
} {
  const created: MockAudioInstance[] = [];

  const factory = (src: string): PlayableAudio => {
    const listeners = new Map<string, Set<() => void>>();
    const playMock = vi.fn(() => (playImpl ? playImpl() : Promise.resolve()));
    const pauseMock = vi.fn(() => {
      instance.paused = true;
    });

    const instance: MockAudioInstance = {
      src,
      volume: 1,
      currentTime: 0,
      paused: false,
      ended: false,
      play: playMock,
      pause: pauseMock,
      playMock,
      pauseMock,
      addEventListener(type, listener) {
        if (!listeners.has(type)) {
          listeners.set(type, new Set());
        }
        if (typeof listener === "function") {
          listeners.get(type)!.add(listener as () => void);
        }
      },
      triggerEnded() {
        instance.ended = true;
        for (const fn of listeners.get("ended") ?? []) {
          fn();
        }
      },
    };
    created.push(instance);
    return instance;
  };

  return { factory, created };
}

describe("NotificationSoundManager (mocked Audio)", () => {
  it("plays the selected sound asset with mapped volume", async () => {
    const { factory, created } = createMockAudioFactory();
    const manager = new NotificationSoundManager({
      audioFactory: factory,
      now: () => 5000,
    });

    const result = await manager.playForNotification(101, {
      ...DEFAULT_NOTIFICATION_SETTINGS,
      soundId: "soft",
      volume: 70,
    });

    expect(result).toEqual({ played: true });
    expect(created).toHaveLength(1);
    expect(created[0].src).toBe("/sounds/relay-soft.wav");
    expect(created[0].volume).toBeCloseTo(0.7, 5);
    expect(created[0].playMock).toHaveBeenCalledTimes(1);
  });

  it("skips playback when sound is disabled or volume is 0", async () => {
    const { factory, created } = createMockAudioFactory();
    const manager = new NotificationSoundManager({ audioFactory: factory });

    const disabled = await manager.playForNotification(102, {
      ...DEFAULT_NOTIFICATION_SETTINGS,
      soundEnabled: false,
    });
    expect(disabled).toEqual({ played: false, reason: "disabled" });

    const muted = await manager.playForNotification(103, {
      ...DEFAULT_NOTIFICATION_SETTINGS,
      volume: 0,
    });
    expect(muted).toEqual({ played: false, reason: "muted" });
    expect(created).toHaveLength(0);
  });

  it("enforces cooldown and deduplicates identical notification IDs", async () => {
    let clock = 10_000;
    const { factory, created } = createMockAudioFactory();
    const manager = new NotificationSoundManager({
      audioFactory: factory,
      cooldownMs: 1000,
      now: () => clock,
    });

    const first = await manager.playForNotification(201, DEFAULT_NOTIFICATION_SETTINGS);
    expect(first.played).toBe(true);
    created[0].triggerEnded();

    // Same notification ID is always deduplicated
    clock += 2000;
    const dup = await manager.playForNotification(201, DEFAULT_NOTIFICATION_SETTINGS);
    expect(dup).toEqual({ played: false, reason: "duplicate" });

    // Distinct notification within cooldown window is suppressed
    const second = await manager.playForNotification(202, DEFAULT_NOTIFICATION_SETTINGS);
    expect(second.played).toBe(true);
    created[1].triggerEnded();

    clock += 400;
    const cooled = await manager.playForNotification(203, DEFAULT_NOTIFICATION_SETTINGS);
    expect(cooled).toEqual({ played: false, reason: "cooldown" });

    // After cooldown expires, new notification plays
    clock += 700;
    const fourth = await manager.playForNotification(204, DEFAULT_NOTIFICATION_SETTINGS);
    expect(fourth.played).toBe(true);
    expect(created).toHaveLength(3);
  });

  it("handles browser autoplay NotAllowedError cleanly without unhandled rejection", async () => {
    const blockedError = new DOMException(
      "play() failed because the user didn't interact with the document first.",
      "NotAllowedError"
    );
    const { factory } = createMockAudioFactory(() =>
      Promise.reject(blockedError)
    );
    const manager = new NotificationSoundManager({ audioFactory: factory });

    const result = await manager.playForNotification(
      301,
      DEFAULT_NOTIFICATION_SETTINGS
    );
    expect(result).toEqual({ played: false, reason: "autoplay-blocked" });
  });

  it("previews sound independently of cooldown and cleans up on reset", async () => {
    const { factory, created } = createMockAudioFactory();
    const manager = new NotificationSoundManager({
      audioFactory: factory,
      now: () => 5000,
    });

    const preview1 = await manager.previewSound("digital", 50);
    expect(preview1).toEqual({ played: true });
    expect(created[0].src).toBe("/sounds/relay-digital.wav");

    const preview2 = await manager.previewSound("classic", 80);
    expect(preview2).toEqual({ played: true });
    expect(created[0].pauseMock).toHaveBeenCalledTimes(1);
    expect(created[1].src).toBe("/sounds/relay-classic.wav");

    manager.reset();
    expect(created[1].pauseMock).toHaveBeenCalledTimes(1);
  });
});
