import { io, type Socket } from "socket.io-client";

import { API_BASE_URL, getAccessToken } from "./client";
import type { NotificationItem } from "../types/notification";

export type NotificationListener = (notification: NotificationItem) => void;
export type SocketReconnectListener = () => void;

const SOCKET_SERVER_URL = import.meta.env.VITE_SOCKET_URL || API_BASE_URL;
const NOTIFICATION_NEW_EVENT = "notification:new";

// React StrictMode / HMR 환경에서 중복 연결과 중복 리스너를 방지하기 위한 싱글톤 관리
let socketInstance: Socket | null = null;
let connectedUserId: number | null = null;
let connectedToken: string | null = null;
let hasConnectedOnce = false;

const registeredListeners = new Set<NotificationListener>();
const reconnectListeners = new Set<SocketReconnectListener>();

function cleanupSocketInstance(): void {
  if (!socketInstance) {
    return;
  }

  socketInstance.removeAllListeners();
  socketInstance.disconnect();
  socketInstance = null;
  connectedUserId = null;
  connectedToken = null;
  hasConnectedOnce = false;
}

function ensureSocket(userId: number, accessToken: string): Socket {
  if (
    socketInstance &&
    connectedUserId === userId &&
    connectedToken === accessToken
  ) {
    return socketInstance;
  }

  cleanupSocketInstance();

  const socket = io(SOCKET_SERVER_URL, {
    autoConnect: false,
    transports: ["websocket", "polling"],
    // 최초 연결 및 재연결 시 항상 현재 저장된 유효 Access Token 전달
    auth: (cb) => {
      const currentToken = getAccessToken();
      cb({ token: currentToken ?? "" });
    },
  });

  socket.on("connect", () => {
    if (hasConnectedOnce) {
      reconnectListeners.forEach((listener) => {
        listener();
      });
    } else {
      hasConnectedOnce = true;
    }
  });

  socket.on("connect_error", () => {
    if (!getAccessToken()) {
      socket.disconnect();
    }
  });

  registeredListeners.forEach((listener) => {
    socket.on(NOTIFICATION_NEW_EVENT, listener);
  });

  socketInstance = socket;
  connectedUserId = userId;
  connectedToken = accessToken;

  return socket;
}

export function connectNotificationSocket(
  userId: number,
  accessToken: string
): Socket {
  const socket = ensureSocket(userId, accessToken);

  if (!socket.connected && !socket.active) {
    socket.connect();
  }

  return socket;
}

export function disconnectNotificationSocket(): void {
  cleanupSocketInstance();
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

export function onSocketReconnect(
  listener: SocketReconnectListener
): () => void {
  reconnectListeners.add(listener);

  return () => {
    reconnectListeners.delete(listener);
  };
}

export function getNotificationSocket(): Socket | null {
  return socketInstance;
}
