import { beforeEach, describe, expect, it } from "vitest";

import {
  NotificationTabCoordinator,
  selectPreferredRepresentative,
  type LockManagerLike,
  type TabDescriptor,
} from "./notificationTabCoordinator";

function createInProcessLockManager(): LockManagerLike {
  const tails = new Map<string, Promise<unknown>>();
  return {
    async request<T>(name: string, callback: () => Promise<T> | T): Promise<T> {
      const prev = tails.get(name) ?? Promise.resolve();
      let release!: () => void;
      const current = new Promise<void>((resolve) => {
        release = resolve;
      });
      tails.set(name, prev.then(() => current));

      await prev;
      try {
        return await callback();
      } finally {
        release();
      }
    },
  };
}

describe("NotificationTabCoordinator", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("prioritizes focused > visible > hidden tabs deterministically", () => {
    const tabs: TabDescriptor[] = [
      { tabId: "hidden-1", startedAt: 1, updatedAt: 100, focused: false, visible: false },
      { tabId: "visible-1", startedAt: 2, updatedAt: 100, focused: false, visible: true },
      { tabId: "focused-1", startedAt: 3, updatedAt: 100, focused: true, visible: true },
    ];

    expect(selectPreferredRepresentative(tabs)?.tabId).toBe("focused-1");

    const withoutFocused = tabs.filter((t) => !t.focused);
    expect(selectPreferredRepresentative(withoutFocused)?.tabId).toBe("visible-1");
  });

  it("elects the focused tab and ensures only one tab claims a concurrent notification", async () => {
    const locks = createInProcessLockManager();
    const focusedTab = new NotificationTabCoordinator(2, {
      tabId: "tab-focused",
      getFocused: () => true,
      getVisible: () => true,
      locks,
      yieldDelayMs: 25,
    });
    const backgroundTab = new NotificationTabCoordinator(2, {
      tabId: "tab-bg",
      getFocused: () => false,
      getVisible: () => true,
      locks,
      yieldDelayMs: 25,
    });

    const [bgClaim, focusedClaim] = await Promise.all([
      backgroundTab.claimNotification(9001),
      focusedTab.claimNotification(9001),
    ]);

    expect(focusedClaim).toBe(true);
    expect(bgClaim).toBe(false);

    // After representative tab closes, remaining tab takes over the next notification.
    focusedTab.dispose();

    const nextClaim = await backgroundTab.claimNotification(9002);
    expect(nextClaim).toBe(true);

    backgroundTab.dispose();
  });

  it("prunes stale crashed tabs and supports unlocked fallback gracefully", async () => {
    let clock = 1000;
    const crashedTab = new NotificationTabCoordinator(2, {
      tabId: "tab-crashed",
      now: () => clock,
      getFocused: () => true,
      getVisible: () => true,
      locks: null,
      staleMs: 5000,
    });

    // Advance clock past staleMs without calling dispose (simulating SIGKILL / crash)
    clock += 9000;

    const healthyTab = new NotificationTabCoordinator(2, {
      tabId: "tab-healthy",
      now: () => clock,
      getFocused: () => false,
      getVisible: () => true,
      locks: null,
      staleMs: 5000,
    });

    expect(healthyTab.isPreferredRepresentative()).toBe(true);
    expect(await healthyTab.claimNotification(9003)).toBe(true);
    // Duplicate claim in same tab returns false
    expect(await healthyTab.claimNotification(9003)).toBe(false);

    healthyTab.dispose();
    crashedTab.dispose();
  });
});
