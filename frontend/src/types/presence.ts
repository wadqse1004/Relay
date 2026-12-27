export type PresenceStatus = "ONLINE" | "OFFLINE" | "UNKNOWN";

export type ServerPresenceStatus = "ONLINE" | "OFFLINE";

export type UserPresence = {
  user_id: number;
  status: PresenceStatus;
  last_seen_at: string | null;
  updated_at?: string | null;
  revision?: number | null;
  generation?: number | null;
};

export type PresenceSnapshotItem = {
  user_id: number;
  status: ServerPresenceStatus;
  last_seen_at: string | null;
  revision?: number | null;
  generation?: number | null;
};

export type PresenceSnapshotResponse = {
  items: PresenceSnapshotItem[];
  server_time: string;
  generation?: number | null;
};

export type PresenceUpdatedEvent = {
  user_id: number;
  status: ServerPresenceStatus;
  last_seen_at: string | null;
  updated_at?: string | null;
  revision?: number | null;
  generation?: number | null;
};

export type PresenceStatusNoticeEvent = {
  available: boolean;
  scope?: string;
};
