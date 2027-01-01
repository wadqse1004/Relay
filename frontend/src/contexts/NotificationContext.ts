import { createContext } from "react";

import type { NotificationItem } from "../types/notification";
import type {
  NotificationSettings,
  NotificationSoundId,
  NotificationSoundPlayResult,
  NotificationToastEntry,
} from "../types/notificationUx";

export type NotificationContextValue = {
  notifications: NotificationItem[];
  unreadCount: number;
  isLoading: boolean;
  errorMessage: string;
  isMarkingAll: boolean;
  refresh: () => Promise<void>;
  markAsRead: (notification: NotificationItem) => Promise<boolean>;
  markAllAsRead: () => Promise<boolean>;
  settings: NotificationSettings;
  updateSettings: (patch: Partial<NotificationSettings>) => void;
  resetSettings: () => void;
  isSettingsOpen: boolean;
  openSettings: () => void;
  closeSettings: () => void;
  previewSound: (
    soundId: NotificationSoundId,
    volume: number
  ) => Promise<NotificationSoundPlayResult>;
  autoplayNotice: string;
  clearAutoplayNotice: () => void;
  toasts: NotificationToastEntry[];
  dismissToast: (notificationId: number) => void;
  pauseToast: (notificationId: number) => void;
  resumeToast: (notificationId: number) => void;
  clickToast: (notification: NotificationItem) => Promise<void>;
};

export const NotificationContext =
  createContext<NotificationContextValue | null>(null);
