import { io, type Socket } from "socket.io-client";

import { API_BASE_URL } from "./client";
import type { NotificationItem } from "../types/notification";

export type NotificationListener = (notification: NotificationItem) => void;

const SOCKET_SERVER_URL = import.meta.env.VITE_SOCKET_URL || API_BASE_URL;
const NOTIFICATION_NEW_EVENT = "notification:new";

// React StrictMode / HMR 환경에서 중복 연결과 중복 리스너를 방지하기 위한 싱글톤 관리
let socketInstance: Socket | null = null;
let connectedUserId: number | null = null;
const registeredListeners = new Set<NotificationListener>();

function ensureSocket(userId: number): Socket {
  if (socketInstance && connectedUserId === userId) {
    return socketInstance;
  }

  if (socketInstance) {
    socketInstance.removeAllListeners(NOTIFICATION_NEW_EVENT);
    socketInstance.disconnect();
    socketInstance = null;
  }

  // TODO: JWT Socket 인증 연동 전 임시 auth.user_id 전달 방식
  const socket = io(SOCKET_SERVER_URL, {
    autoConnect: false,
    transports: ["websocket", "polling"],
    auth: {
      user_id: userId,
    },
  });

  registeredListeners.forEach((listener) => {
    socket.on(NOTIFICATION_NEW_EVENT, listener);
  });

  socketInstance = socket;
  connectedUserId = userId;

  return socket;
}

export function connectNotificationSocket(userId: number): Socket {
  const socket = ensureSocket(userId);

  if (!socket.connected && !socket.active) {
    socket.connect();
  }

  return socket;
}

export function disconnectNotificationSocket(): void {
  if (!socketInstance) {
    return;
  }

  socketInstance.removeAllListeners(NOTIFICATION_NEW_EVENT);
  socketInstance.disconnect();
  socketInstance = null;
  connectedUserId = null;
}

export function onNotification(listener: NotificationListener): () => void {
  if (!registeredListeners.has(listener)) {
    registeredListeners.add(listener);

    if (socketInstance) {
      socketInstance.on(NOTIFICATION_NEW_EVENT, listener);
    }
  }

  return () => {
    offNotification(listener);
  };
}

export function offNotification(listener: NotificationListener): void {
  if (registeredListeners.delete(listener) && socketInstance) {
    socketInstance.off(NOTIFICATION_NEW_EVENT, listener);
  }
}

export function getNotificationSocket(): Socket | null {
  return socketInstance;
}
