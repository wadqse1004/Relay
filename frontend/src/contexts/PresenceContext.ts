import { createContext } from "react";

import type { UserPresence } from "../types/presence";

export type PresenceContextValue = {
  presenceByUserId: Record<number, UserPresence>;
  isAvailable: boolean;
  getUserPresence: (userId: number) => UserPresence;
  refreshPresence: () => Promise<void>;
};

export const DEFAULT_PRESENCE_CONTEXT: PresenceContextValue = {
  presenceByUserId: {},
  isAvailable: false,
  getUserPresence: (userId: number) => ({
    user_id: userId,
    status: "UNKNOWN",
    last_seen_at: null,
  }),
  refreshPresence: async () => {},
};

export const PresenceContext = createContext<PresenceContextValue>(
  DEFAULT_PRESENCE_CONTEXT
);
