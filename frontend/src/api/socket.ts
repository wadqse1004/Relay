import { io, type Socket } from "socket.io-client";

import { API_BASE_URL, getAccessToken } from "./client";
import type {
  ChatChannelJoinAck,
  ChatChannelRemovedEvent,
  ChatReadUpdatedEvent,
  ChatUnreadUpdatedEvent,
  MessageItem,
  SocketConnectionStatus,
} from "../types/chat";
import type { NotificationItem } from "../types/notification";

export type NotificationListener = (notification: NotificationItem) => void;
export type SocketReconnectListener = () => void;
export type SocketStatusListener = (status: SocketConnectionStatus) => void;
export type ChatMessageListener = (message: MessageItem) => void;
export type ChatUnreadUpdatedListener = (event: ChatUnreadUpdatedEvent) => void;
export type ChatChannelRemovedListener = (
  event: ChatChannelRemovedEvent
) => void;
export type ChatReadUpdatedListener = (event: ChatReadUpdatedEvent) => void;

const SOCKET_SERVER_URL = import.meta.env.VITE_SOCKET_URL || API_BASE_URL;
const NOTIFICATION_NEW_EVENT = "notification:new";
const CHAT_CHANNEL_JOIN_EVENT = "chat:channel:join";
const CHAT_CHANNEL_LEAVE_EVENT = "chat:channel:leave";
const CHAT_MESSAGE_NEW_EVENT = "chat:message:new";
const CHAT_UNREAD_UPDATED_EVENT = "chat:unread:updated";
const CHAT_CHANNEL_REMOVED_EVENT = "chat:channel:removed";
const CHAT_READ_UPDATED_EVENT = "chat:read:updated";
const CHANNEL_JOIN_ACK_TIMEOUT_MS = 5000;

// React StrictMode / HMR 환경에서 중복 연결과 중복 리스너를 방지하기 위한 싱글톤 관리
// NotificationBell과 ChatPage가 동일한 JWT 인증 Socket 연결을 공유한다.
let socketInstance: Socket | null = null;
let connectedUserId: number | null = null;
let connectedToken: string | null = null;
let hasConnectedOnce = false;
let connectionStatus: SocketConnectionStatus = "disconnected";
let desiredChannelRoomId: number | null = null;

const registeredListeners = new Set<NotificationListener>();
const reconnectListeners = new Set<SocketReconnectListener>();
const statusListeners = new Set<SocketStatusListener>();
const chatMessageListeners = new Set<ChatMessageListener>();
const chatUnreadListeners = new Set<ChatUnreadUpdatedListener>();
const chatChannelRemovedListeners = new Set<ChatChannelRemovedListener>();
const chatReadListeners = new Set<ChatReadUpdatedListener>();

function setConnectionStatus(next: SocketConnectionStatus): void {
  if (connectionStatus === next) {
    return;
  }
  connectionStatus = next;
  statusListeners.forEach((listener) => {
    listener(next);
  });
}

function cleanupSocketInstance(): void {
  desiredChannelRoomId = null;

  if (!socketInstance) {
    setConnectionStatus("disconnected");
    return;
  }

  socketInstance.io.off("reconnect_attempt");
  socketInstance.removeAllListeners();
  socketInstance.disconnect();
  socketInstance = null;
  connectedUserId = null;
  connectedToken = null;
  hasConnectedOnce = false;
  setConnectionStatus("disconnected");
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
    setConnectionStatus("connected");

    // 연결 직후 현재 선택된 채팅 채널 Room 자동 join
    if (desiredChannelRoomId !== null) {
      socket.emit(
        CHAT_CHANNEL_JOIN_EVENT,
        { channel_id: desiredChannelRoomId },
        () => {
          // 서버 응답 ack는 재연결 복구 흐름에서 추가 검증한다.
        }
      );
    }

    if (hasConnectedOnce) {
      reconnectListeners.forEach((listener) => {
        listener();
      });
    } else {
      hasConnectedOnce = true;
    }
  });

  socket.on("disconnect", () => {
    if (getAccessToken() && socket.active) {
      setConnectionStatus("reconnecting");
    } else {
      setConnectionStatus("disconnected");
    }
  });

  socket.on("connect_error", () => {
    if (!getAccessToken()) {
      socket.disconnect();
      setConnectionStatus("disconnected");
    } else {
      setConnectionStatus("reconnecting");
    }
  });

  socket.io.on("reconnect_attempt", () => {
    if (getAccessToken()) {
      setConnectionStatus("reconnecting");
    }
  });

  registeredListeners.forEach((listener) => {
    socket.on(NOTIFICATION_NEW_EVENT, listener);
  });
  chatMessageListeners.forEach((listener) => {
    socket.on(CHAT_MESSAGE_NEW_EVENT, listener);
  });
  chatUnreadListeners.forEach((listener) => {
    socket.on(CHAT_UNREAD_UPDATED_EVENT, listener);
  });
  chatChannelRemovedListeners.forEach((listener) => {
    socket.on(CHAT_CHANNEL_REMOVED_EVENT, listener);
  });
  chatReadListeners.forEach((listener) => {
    socket.on(CHAT_READ_UPDATED_EVENT, listener);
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
    setConnectionStatus(hasConnectedOnce ? "reconnecting" : "connecting");
    socket.connect();
  } else if (socket.connected) {
    setConnectionStatus("connected");
  }

  return socket;
}

export function connectSharedSocket(
  userId: number,
  accessToken: string
): Socket {
  return connectNotificationSocket(userId, accessToken);
}

export function disconnectNotificationSocket(): void {
  cleanupSocketInstance();
}

export function getSocketConnectionStatus(): SocketConnectionStatus {
  return connectionStatus;
}

export function onSocketStatusChange(
  listener: SocketStatusListener
): () => void {
  statusListeners.add(listener);
  return () => {
    statusListeners.delete(listener);
  };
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

export function joinChatChannel(channelId: number): Promise<ChatChannelJoinAck> {
  desiredChannelRoomId = channelId;

  const socket = socketInstance;
  if (!socket || !socket.connected) {
    return Promise.resolve({ ok: true, channel_id: channelId });
  }

  return new Promise<ChatChannelJoinAck>((resolve) => {
    let settled = false;
    const timer = window.setTimeout(() => {
      if (!settled) {
        settled = true;
        resolve({
          ok: false,
          channel_id: channelId,
          error: "채널 Room 참여 응답 시간이 초과되었습니다.",
          code: "TIMEOUT",
        });
      }
    }, CHANNEL_JOIN_ACK_TIMEOUT_MS);

    socket.emit(
      CHAT_CHANNEL_JOIN_EVENT,
      { channel_id: channelId },
      (ack?: ChatChannelJoinAck) => {
        if (settled) {
          return;
        }
        settled = true;
        window.clearTimeout(timer);
        if (ack && typeof ack.ok === "boolean") {
          resolve(ack);
        } else {
          resolve({ ok: true, channel_id: channelId });
        }
      }
    );
  });
}

export function leaveChatChannel(channelId: number): void {
  if (desiredChannelRoomId === channelId) {
    desiredChannelRoomId = null;
  }

  if (socketInstance && socketInstance.connected) {
    socketInstance.emit(CHAT_CHANNEL_LEAVE_EVENT, { channel_id: channelId });
  }
}

export function onChatMessage(listener: ChatMessageListener): () => void {
  if (!chatMessageListeners.has(listener)) {
    chatMessageListeners.add(listener);
    if (socketInstance) {
      socketInstance.on(CHAT_MESSAGE_NEW_EVENT, listener);
    }
  }

  return () => {
    if (chatMessageListeners.delete(listener) && socketInstance) {
      socketInstance.off(CHAT_MESSAGE_NEW_EVENT, listener);
    }
  };
}

export function onChatUnreadUpdated(
  listener: ChatUnreadUpdatedListener
): () => void {
  if (!chatUnreadListeners.has(listener)) {
    chatUnreadListeners.add(listener);
    if (socketInstance) {
      socketInstance.on(CHAT_UNREAD_UPDATED_EVENT, listener);
    }
  }

  return () => {
    if (chatUnreadListeners.delete(listener) && socketInstance) {
      socketInstance.off(CHAT_UNREAD_UPDATED_EVENT, listener);
    }
  };
}

export function onChatChannelRemoved(
  listener: ChatChannelRemovedListener
): () => void {
  if (!chatChannelRemovedListeners.has(listener)) {
    chatChannelRemovedListeners.add(listener);
    if (socketInstance) {
      socketInstance.on(CHAT_CHANNEL_REMOVED_EVENT, listener);
    }
  }

  return () => {
    if (chatChannelRemovedListeners.delete(listener) && socketInstance) {
      socketInstance.off(CHAT_CHANNEL_REMOVED_EVENT, listener);
    }
  };
}

export function onChatReadUpdated(
  listener: ChatReadUpdatedListener
): () => void {
  if (!chatReadListeners.has(listener)) {
    chatReadListeners.add(listener);
    if (socketInstance) {
      socketInstance.on(CHAT_READ_UPDATED_EVENT, listener);
    }
  }

  return () => {
    if (chatReadListeners.delete(listener) && socketInstance) {
      socketInstance.off(CHAT_READ_UPDATED_EVENT, listener);
    }
  };
}
