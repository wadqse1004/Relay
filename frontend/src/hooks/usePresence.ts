import { useContext } from "react";

import { PresenceContext } from "../contexts/PresenceContext";

export function usePresence() {
  return useContext(PresenceContext);
}
