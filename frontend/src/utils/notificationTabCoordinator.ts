const TAB_REGISTRY_PREFIX = "relay:notif-tabs:";
const CLAIMED_NOTIF_PREFIX = "relay:notif-claimed:";
const COORD_CHANNEL_PREFIX = "relay:notif-coord:";

export const DEFAULT_TAB_STALE_MS = 8000;
export const DEFAULT_HEARTBEAT_MS = 2500;
export const DEFAULT_YIELD_DELAY_MS = 120;
export const DEFAULT_CLAIM_TTL_MS = 5 * 60 * 1000;
const MAX_CLAIMED_RECORDS = 200;
const MAX_HANDLED_LOCAL_IDS = 500;

export type TabDescriptor = {
  tabId: string;
  startedAt: number;
  updatedAt: number;
  focused: boolean;
  visible: boolean;
};

type ClaimRecord = {
  id: number;
  claimedAt: number;
  tabId: string;
};

export interface LockManagerLike {
  request<T>(name: string, callback: () => Promise<T> | T): Promise<T>;
}

export type NotificationTabCoordinatorOptions = {
  tabId?: string;
  now?: () => number;
  sleep?: (ms: number) => Promise<void>;
  getFocused?: () => boolean;
  getVisible?: () => boolean;
  locks?: LockManagerLike | null;
  staleMs?: number;
  heartbeatMs?: number;
  yieldDelayMs?: number;
  claimTtlMs?: number;
};

function generateTabId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `tab-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function defaultSleep(ms: number): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, ms);
  });
}

function defaultGetFocused(): boolean {
  if (typeof document === "undefined") {
    return true;
  }
  try {
    return document.hasFocus();
  } catch {
    return false;
  }
}

function defaultGetVisible(): boolean {
  if (typeof document === "undefined") {
    return true;
  }
  return document.visibilityState === "visible";
}

function getDefaultLocks(): LockManagerLike | null {
  if (
    typeof navigator !== "undefined" &&
    navigator.locks &&
    typeof navigator.locks.request === "function"
  ) {
    return navigator.locks;
  }
  return null;
}

export function getTabPriorityScore(tab: TabDescriptor): number {
  if (tab.focused && tab.visible) {
    return 3;
  }
  if (tab.visible) {
    return 2;
  }
  return 1;
}

export function selectPreferredRepresentative(
  tabs: TabDescriptor[]
): TabDescriptor | null {
  if (tabs.length === 0) {
    return null;
  }

  return [...tabs].sort((a, b) => {
    const scoreDiff = getTabPriorityScore(b) - getTabPriorityScore(a);
    if (scoreDiff !== 0) {
      return scoreDiff;
    }
    if (a.startedAt !== b.startedAt) {
      return a.startedAt - b.startedAt;
    }
    return a.tabId.localeCompare(b.tabId);
  })[0];
}

export class NotificationTabCoordinator {
  public readonly userId: number;
  public readonly tabId: string;

  private readonly now: () => number;
  private readonly sleep: (ms: number) => Promise<void>;
  private readonly getFocused: () => boolean;
  private readonly getVisible: () => boolean;
  private readonly locks: LockManagerLike | null;
  private readonly staleMs: number;
  private readonly heartbeatMs: number;
  private readonly yieldDelayMs: number;
  private readonly claimTtlMs: number;
  private readonly startedAt: number;

  private readonly handledLocalIds = new Set<number>();
  private readonly peerClaimedIds = new Set<number>();
  private heartbeatTimer: ReturnType<typeof setInterval> | null = null;
  private broadcastChannel: BroadcastChannel | null = null;
  private disposed = false;

  private readonly handleFocus = () => {
    this.updateHeartbeat();
  };

  private readonly handleBlur = () => {
    this.updateHeartbeat();
  };

  private readonly handleVisibilityChange = () => {
    this.updateHeartbeat();
  };

  private readonly handleBeforeUnload = () => {
    this.unregisterTab();
  };

  constructor(
    userId: number,
    options: NotificationTabCoordinatorOptions = {}
  ) {
    this.userId = userId;
    this.tabId = options.tabId ?? generateTabId();
    this.now = options.now ?? (() => Date.now());
    this.sleep = options.sleep ?? defaultSleep;
    this.getFocused = options.getFocused ?? defaultGetFocused;
    this.getVisible = options.getVisible ?? defaultGetVisible;
    this.locks = options.locks !== undefined ? options.locks : getDefaultLocks();
    this.staleMs = options.staleMs ?? DEFAULT_TAB_STALE_MS;
    this.heartbeatMs = options.heartbeatMs ?? DEFAULT_HEARTBEAT_MS;
    this.yieldDelayMs = options.yieldDelayMs ?? DEFAULT_YIELD_DELAY_MS;
    this.claimTtlMs = options.claimTtlMs ?? DEFAULT_CLAIM_TTL_MS;
    this.startedAt = this.now();

    this.start();
  }

  private get tabsStorageKey(): string {
    return `${TAB_REGISTRY_PREFIX}${this.userId}`;
  }

  private get claimedStorageKey(): string {
    return `${CLAIMED_NOTIF_PREFIX}${this.userId}`;
  }

  private get coordChannelName(): string {
    return `${COORD_CHANNEL_PREFIX}${this.userId}`;
  }

  private start(): void {
    this.updateHeartbeat();

    if (typeof window !== "undefined") {
      window.addEventListener("focus", this.handleFocus);
      window.addEventListener("blur", this.handleBlur);
      window.addEventListener("beforeunload", this.handleBeforeUnload);
      if (typeof document !== "undefined") {
        document.addEventListener("visibilitychange", this.handleVisibilityChange);
      }

      this.heartbeatTimer = setInterval(() => {
        if (!this.disposed) {
          this.updateHeartbeat();
        }
      }, this.heartbeatMs);
    }

    if (typeof BroadcastChannel !== "undefined") {
      try {
        this.broadcastChannel = new BroadcastChannel(this.coordChannelName);
        this.broadcastChannel.onmessage = (event: MessageEvent) => {
          const payload = event.data as
            | { type?: string; notificationId?: number; tabId?: string }
            | undefined;
          if (
            payload?.type === "claimed" &&
            typeof payload.notificationId === "number" &&
            payload.tabId !== this.tabId
          ) {
            this.rememberPeerClaim(payload.notificationId);
          }
        };
      } catch {
        this.broadcastChannel = null;
      }
    }
  }

  private rememberLocalId(notificationId: number): void {
    this.handledLocalIds.add(notificationId);
    while (this.handledLocalIds.size > MAX_HANDLED_LOCAL_IDS) {
      const oldest = this.handledLocalIds.values().next().value;
      if (oldest === undefined) {
        break;
      }
      this.handledLocalIds.delete(oldest);
    }
  }

  private rememberPeerClaim(notificationId: number): void {
    this.peerClaimedIds.add(notificationId);
    while (this.peerClaimedIds.size > MAX_HANDLED_LOCAL_IDS) {
      const oldest = this.peerClaimedIds.values().next().value;
      if (oldest === undefined) {
        break;
      }
      this.peerClaimedIds.delete(oldest);
    }
  }

  private readLiveTabs(): TabDescriptor[] {
    if (typeof window === "undefined") {
      return [];
    }

    try {
      const raw = window.localStorage.getItem(this.tabsStorageKey);
      if (!raw) {
        return [];
      }
      const parsed: unknown = JSON.parse(raw);
      if (!Array.isArray(parsed)) {
        return [];
      }

      const cutoff = this.now() - this.staleMs;
      return parsed.filter(
        (entry): entry is TabDescriptor =>
          Boolean(entry) &&
          typeof entry === "object" &&
          typeof (entry as TabDescriptor).tabId === "string" &&
          typeof (entry as TabDescriptor).updatedAt === "number" &&
          (entry as TabDescriptor).updatedAt >= cutoff
      );
    } catch {
      return [];
    }
  }

  private writeLiveTabs(tabs: TabDescriptor[]): void {
    if (typeof window === "undefined") {
      return;
    }

    try {
      if (tabs.length === 0) {
        window.localStorage.removeItem(this.tabsStorageKey);
      } else {
        window.localStorage.setItem(this.tabsStorageKey, JSON.stringify(tabs));
      }
    } catch {
      // ignore storage failure
    }
  }

  public updateHeartbeat(): void {
    if (this.disposed) {
      return;
    }

    const currentTabs = this.readLiveTabs().filter(
      (tab) => tab.tabId !== this.tabId
    );
    currentTabs.push({
      tabId: this.tabId,
      startedAt: this.startedAt,
      updatedAt: this.now(),
      focused: this.getFocused(),
      visible: this.getVisible(),
    });
    this.writeLiveTabs(currentTabs);
  }

  private unregisterTab(): void {
    const remaining = this.readLiveTabs().filter(
      (tab) => tab.tabId !== this.tabId
    );
    this.writeLiveTabs(remaining);
  }

  private readClaimedRecords(): ClaimRecord[] {
    if (typeof window === "undefined") {
      return [];
    }

    try {
      const raw = window.localStorage.getItem(this.claimedStorageKey);
      if (!raw) {
        return [];
      }
      const parsed: unknown = JSON.parse(raw);
      if (!Array.isArray(parsed)) {
        return [];
      }
      const cutoff = this.now() - this.claimTtlMs;
      return parsed.filter(
        (record): record is ClaimRecord =>
          Boolean(record) &&
          typeof record === "object" &&
          typeof (record as ClaimRecord).id === "number" &&
          typeof (record as ClaimRecord).claimedAt === "number" &&
          (record as ClaimRecord).claimedAt >= cutoff
      );
    } catch {
      return [];
    }
  }

  private writeClaimedRecords(records: ClaimRecord[]): void {
    if (typeof window === "undefined") {
      return;
    }
    try {
      const trimmed = records.slice(-MAX_CLAIMED_RECORDS);
      window.localStorage.setItem(
        this.claimedStorageKey,
        JSON.stringify(trimmed)
      );
    } catch {
      // ignore storage failure
    }
  }

  private tryClaimRecord(notificationId: number): boolean {
    if (this.peerClaimedIds.has(notificationId)) {
      return false;
    }

    const records = this.readClaimedRecords();
    if (records.some((record) => record.id === notificationId)) {
      return false;
    }

    records.push({
      id: notificationId,
      claimedAt: this.now(),
      tabId: this.tabId,
    });
    this.writeClaimedRecords(records);

    if (this.broadcastChannel) {
      try {
        this.broadcastChannel.postMessage({
          type: "claimed",
          notificationId,
          tabId: this.tabId,
        });
      } catch {
        // ignore broadcast errors
      }
    }

    return true;
  }

  private async runWithCrossTabLock<T>(
    lockName: string,
    task: () => Promise<T> | T
  ): Promise<T> {
    if (this.locks) {
      try {
        return await this.locks.request(lockName, task);
      } catch {
        // Fall through to unlocked fallback if Web Locks throws in restricted context
      }
    }
    return await task();
  }

  public isPreferredRepresentative(): boolean {
    this.updateHeartbeat();
    const liveTabs = this.readLiveTabs();
    const preferred = selectPreferredRepresentative(liveTabs);
    return !preferred || preferred.tabId === this.tabId;
  }

  public async claimNotification(notificationId: number): Promise<boolean> {
    if (this.disposed) {
      return false;
    }

    if (
      this.handledLocalIds.has(notificationId) ||
      this.peerClaimedIds.has(notificationId)
    ) {
      return false;
    }

    this.rememberLocalId(notificationId);

    // Yield briefly when another tab has strictly higher representative priority
    // (focused > visible > fallback) so the preferred tab claims first.
    if (!this.isPreferredRepresentative()) {
      await this.sleep(this.yieldDelayMs);
      if (this.disposed || this.peerClaimedIds.has(notificationId)) {
        return false;
      }
    }

    const lockName = `relay-notif-claim-${this.userId}-${notificationId}`;
    return this.runWithCrossTabLock(lockName, () => {
      if (this.disposed) {
        return false;
      }
      return this.tryClaimRecord(notificationId);
    });
  }

  public dispose(): void {
    if (this.disposed) {
      return;
    }
    this.disposed = true;

    if (this.heartbeatTimer !== null) {
      clearInterval(this.heartbeatTimer);
      this.heartbeatTimer = null;
    }

    if (typeof window !== "undefined") {
      window.removeEventListener("focus", this.handleFocus);
      window.removeEventListener("blur", this.handleBlur);
      window.removeEventListener("beforeunload", this.handleBeforeUnload);
      if (typeof document !== "undefined") {
        document.removeEventListener(
          "visibilitychange",
          this.handleVisibilityChange
        );
      }
    }

    this.unregisterTab();

    if (this.broadcastChannel) {
      try {
        this.broadcastChannel.close();
      } catch {
        // ignore close errors
      }
      this.broadcastChannel = null;
    }

    this.handledLocalIds.clear();
    this.peerClaimedIds.clear();
  }
}
