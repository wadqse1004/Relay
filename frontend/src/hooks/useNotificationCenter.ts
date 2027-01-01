import { useContext } from "react";

import { NotificationContext } from "../contexts/NotificationContext";

export function useNotificationCenter() {
  const context = useContext(NotificationContext);
  if (!context) {
    throw new Error(
      "useNotificationCenter must be used within NotificationProvider"
    );
  }
  return context;
}
