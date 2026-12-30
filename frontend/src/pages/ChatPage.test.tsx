import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  ChannelItem,
  ChannelMemberItem,
  ChatChannelRemovedEvent,
  ChatMessageDeletedEvent,
  ChatMessageUpdatedEvent,
  ChatReactionUpdatedEvent,
  ChatReadUpdatedEvent,
  ChatThreadReplyNewEvent,
  ChatUnreadSyncEvent,
  ChatUnreadUpdatedEvent,
  MessageItem,
  MessageListResponse,
  SocketConnectionStatus,
} from "../types/chat";
import ChatPage from "./ChatPage";

const mockGetChannels = vi.fn();
const mockGetChannel = vi.fn();
const mockGetChannelMembers = vi.fn();
const mockGetChannelMessages = vi.fn();
const mockSendChannelMessage = vi.fn();
const mockUpdateChannelMessage = vi.fn();
const mockDeleteChannelMessage = vi.fn();
const mockGetThreadReplies = vi.fn();
const mockCreateThreadReply = vi.fn();
const mockAddMessageReaction = vi.fn();
const mockRemoveMessageReaction = vi.fn();
const mockUpdateChannelReadPosition = vi.fn();
const mockRemoveChannelMember = vi.fn();
const mockGetChannelMentionTargets = vi.fn();
const mockGetIssueUsers = vi.fn();

const mockConnectSharedSocket = vi.fn();
const mockDisconnectNotificationSocket = vi.fn();
const mockJoinChatChannel = vi.fn();
const mockLeaveChatChannel = vi.fn();

const chatMessageListeners = new Set<(message: MessageItem) => void>();
const chatMessageUpdatedListeners = new Set<(ev: ChatMessageUpdatedEvent) => void>();
const chatMessageDeletedListeners = new Set<(ev: ChatMessageDeletedEvent) => void>();
const chatThreadReplyListeners = new Set<(ev: ChatThreadReplyNewEvent) => void>();
const chatReactionListeners = new Set<(ev: ChatReactionUpdatedEvent) => void>();
const chatUnreadListeners = new Set<(event: ChatUnreadUpdatedEvent) => void>();
const chatUnreadSyncListeners = new Set<(event: ChatUnreadSyncEvent) => void>();
const chatRemovedListeners = new Set<(event: ChatChannelRemovedEvent) => void>();
const chatReadListeners = new Set<(event: ChatReadUpdatedEvent) => void>();
const reconnectListeners = new Set<() => void>();
const realtimeRecoveredListeners = new Set<() => void>();
const statusListeners = new Set<(status: SocketConnectionStatus) => void>();

let mockCurrentUser: {
  id: number;
  employee_no: string;
  name: string;
  email: string;
  department_id: number;
  department_name: string;
  roles: string[];
} | null = {
  id: 3,
  employee_no: "EMP0003",
  name: "홍길동",
  email: "employee@relay.local",
  department_id: 3,
  department_name: "EMR팀",
  roles: ["EMPLOYEE"],
};
let mockAccessToken: string | null = "mock-token";

vi.mock("../hooks/useAuth", () => ({
  useAuth: () => ({
    user: mockCurrentUser,
    accessToken: mockAccessToken,
    isAuthenticated: Boolean(mockCurrentUser && mockAccessToken),
    isLoading: false,
    login: vi.fn(),
    logout: vi.fn(),
    refreshUser: vi.fn(),
  }),
}));

vi.mock("../api/chat", () => ({
  getChannels: (...args: unknown[]) => mockGetChannels(...args),
  getChannel: (...args: unknown[]) => mockGetChannel(...args),
  getChannelMembers: (...args: unknown[]) => mockGetChannelMembers(...args),
  getChannelMessages: (...args: unknown[]) => mockGetChannelMessages(...args),
  sendChannelMessage: (...args: unknown[]) => mockSendChannelMessage(...args),
  updateChannelMessage: (...args: unknown[]) => mockUpdateChannelMessage(...args),
  deleteChannelMessage: (...args: unknown[]) => mockDeleteChannelMessage(...args),
  getThreadReplies: (...args: unknown[]) => mockGetThreadReplies(...args),
  createThreadReply: (...args: unknown[]) => mockCreateThreadReply(...args),
  addMessageReaction: (...args: unknown[]) => mockAddMessageReaction(...args),
  removeMessageReaction: (...args: unknown[]) => mockRemoveMessageReaction(...args),
  updateChannelReadPosition: (...args: unknown[]) =>
    mockUpdateChannelReadPosition(...args),
  removeChannelMember: (...args: unknown[]) => mockRemoveChannelMember(...args),
  getChannelMentionTargets: (...args: unknown[]) =>
    mockGetChannelMentionTargets(...args),
  createChannel: vi.fn(),
  addChannelMember: vi.fn(),
}));

vi.mock("../api/issue", () => ({
  getIssueUsers: (...args: unknown[]) => mockGetIssueUsers(...args),
}));

vi.mock("../api/socket", () => ({
  connectSharedSocket: (...args: unknown[]) => mockConnectSharedSocket(...args),
  disconnectNotificationSocket: (...args: unknown[]) =>
    mockDisconnectNotificationSocket(...args),
  getSocketConnectionStatus: () => "connected",
  joinChatChannel: (...args: unknown[]) => mockJoinChatChannel(...args),
  leaveChatChannel: (...args: unknown[]) => mockLeaveChatChannel(...args),
  onSocketStatusChange: (cb: (status: SocketConnectionStatus) => void) => {
    statusListeners.add(cb);
    return () => {
      statusListeners.delete(cb);
    };
  },
  onChatMessage: (cb: (msg: MessageItem) => void) => {
    chatMessageListeners.add(cb);
    return () => {
      chatMessageListeners.delete(cb);
    };
  },
  onChatMessageUpdated: (cb: (ev: ChatMessageUpdatedEvent) => void) => {
    chatMessageUpdatedListeners.add(cb);
    return () => {
      chatMessageUpdatedListeners.delete(cb);
    };
  },
  onChatMessageDeleted: (cb: (ev: ChatMessageDeletedEvent) => void) => {
    chatMessageDeletedListeners.add(cb);
    return () => {
      chatMessageDeletedListeners.delete(cb);
    };
  },
  onChatThreadReplyNew: (cb: (ev: ChatThreadReplyNewEvent) => void) => {
    chatThreadReplyListeners.add(cb);
    return () => {
      chatThreadReplyListeners.delete(cb);
    };
  },
  onChatReactionUpdated: (cb: (ev: ChatReactionUpdatedEvent) => void) => {
    chatReactionListeners.add(cb);
    return () => {
      chatReactionListeners.delete(cb);
    };
  },
  onChatUnreadUpdated: (cb: (ev: ChatUnreadUpdatedEvent) => void) => {
    chatUnreadListeners.add(cb);
    return () => {
      chatUnreadListeners.delete(cb);
    };
  },
  onChatUnreadSync: (cb: (ev: ChatUnreadSyncEvent) => void) => {
    chatUnreadSyncListeners.add(cb);
    return () => {
      chatUnreadSyncListeners.delete(cb);
    };
  },
  onChatChannelRemoved: (cb: (ev: ChatChannelRemovedEvent) => void) => {
    chatRemovedListeners.add(cb);
    return () => {
      chatRemovedListeners.delete(cb);
    };
  },
  onChatReadUpdated: (cb: (ev: ChatReadUpdatedEvent) => void) => {
    chatReadListeners.add(cb);
    return () => {
      chatReadListeners.delete(cb);
    };
  },
  onSocketReconnect: (cb: () => void) => {
    reconnectListeners.add(cb);
    return () => {
      reconnectListeners.delete(cb);
    };
  },
  onRealtimeRecovered: (cb: () => void) => {
    realtimeRecoveredListeners.add(cb);
    return () => {
      realtimeRecoveredListeners.delete(cb);
    };
  },
}));

function emitChatMessage(msg: MessageItem) {
  chatMessageListeners.forEach((cb) => cb(msg));
}

function emitMessageUpdated(ev: ChatMessageUpdatedEvent) {
  chatMessageUpdatedListeners.forEach((cb) => cb(ev));
}

function emitMessageDeleted(ev: ChatMessageDeletedEvent) {
  chatMessageDeletedListeners.forEach((cb) => cb(ev));
}

function emitThreadReplyNew(ev: ChatThreadReplyNewEvent) {
  chatThreadReplyListeners.forEach((cb) => cb(ev));
}

function emitReactionUpdated(ev: ChatReactionUpdatedEvent) {
  chatReactionListeners.forEach((cb) => cb(ev));
}

function emitUnreadUpdated(ev: ChatUnreadUpdatedEvent) {
  chatUnreadListeners.forEach((cb) => cb(ev));
}

function emitReadUpdated(ev: ChatReadUpdatedEvent) {
  chatReadListeners.forEach((cb) => cb(ev));
}

function emitSocketReconnect() {
  reconnectListeners.forEach((cb) => cb());
}

function makeChannel(id: number, overrides: Partial<ChannelItem> = {}): ChannelItem {
  return {
    id,
    name: `채널-${id}`,
    description: `설명-${id}`,
    channel_type: "PUBLIC",
    channel_type_name: "공개 채널",
    is_archived: false,
    archived_at: null,
    is_active: true,
    member_count: 2,
    is_member: true,
    my_role: "OWNER",
    last_read_message_id: null,
    unread_count: 0,
    created_by: 3,
    created_at: "2026-12-24T10:00:00Z",
    updated_at: "2026-12-24T10:00:00Z",
    ...overrides,
  };
}

function makeMessage(
  id: number,
  channelId: number,
  content: string,
  overrides: Partial<MessageItem> = {}
): MessageItem {
  return {
    id,
    channel_id: channelId,
    sender_id: 3,
    sender_name: "홍길동",
    sender_employee_no: "EMP0003",
    message_type: "TEXT",
    content,
    parent_message_id: null,
    is_edited: false,
    edited_at: null,
    is_deleted: false,
    deleted_at: null,
    created_at: new Date(2026, 11, 24, 10, 0, id).toISOString(),
    updated_at: new Date(2026, 11, 24, 10, 0, id).toISOString(),
    reply_count: 0,
    reactions: [],
    ...overrides,
  };
}

function makeMember(userId: number, channelId: number): ChannelMemberItem {
  return {
    id: userId * 10,
    channel_id: channelId,
    user_id: userId,
    user_name: userId === 3 ? "홍길동" : "김개발",
    employee_no: `EMP000${userId}`,
    department_name: "EMR팀",
    role: userId === 3 ? "OWNER" : "MEMBER",
    role_name: userId === 3 ? "소유자" : "일반 멤버",
    joined_at: "2026-12-24T10:00:00Z",
    last_read_message_id: null,
    last_read_at: null,
  };
}

function createDeferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("ChatPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    chatMessageListeners.clear();
    chatMessageUpdatedListeners.clear();
    chatMessageDeletedListeners.clear();
    chatThreadReplyListeners.clear();
    chatReactionListeners.clear();
    chatUnreadListeners.clear();
    chatUnreadSyncListeners.clear();
    chatRemovedListeners.clear();
    chatReadListeners.clear();
    reconnectListeners.clear();
    realtimeRecoveredListeners.clear();
    statusListeners.clear();

    mockCurrentUser = {
      id: 3,
      employee_no: "EMP0003",
      name: "홍길동",
      email: "employee@relay.local",
      department_id: 3,
      department_name: "EMR팀",
      roles: ["EMPLOYEE"],
    };
    mockAccessToken = "mock-token";

    mockGetIssueUsers.mockResolvedValue([]);
    mockJoinChatChannel.mockResolvedValue({ ok: true, channel_id: 1 });
    mockUpdateChannelReadPosition.mockImplementation(
      async (channelId: number, messageId: number) => ({
        channel_id: channelId,
        user_id: mockCurrentUser?.id ?? 3,
        last_read_message_id: messageId,
        last_read_at: "2026-12-24T11:00:00Z",
        updated: true,
      })
    );
  });

  afterEach(() => {
    cleanup();
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "visible",
    });
  });

  it("ignores delayed responses and delayed socket events from previously selected channels", async () => {
    const chA = makeChannel(1, { name: "느린-채널A" });
    const chB = makeChannel(2, { name: "빠른-채널B" });

    const slowADetail = createDeferred<ChannelItem>();
    const slowAMessages = createDeferred<MessageListResponse>();
    const slowAMembers = createDeferred<ChannelMemberItem[]>();

    mockGetChannels.mockResolvedValue([chA, chB]);
    mockGetChannel.mockImplementation((id: number) =>
      id === 1 ? slowADetail.promise : Promise.resolve(chB)
    );
    mockGetChannelMessages.mockImplementation((id: number) =>
      id === 1
        ? slowAMessages.promise
        : Promise.resolve({
            items: [makeMessage(200, 2, "채널B의 최신 메시지")],
            next_cursor: null,
            has_more: false,
          })
    );
    mockGetChannelMembers.mockImplementation((id: number) =>
      id === 1 ? slowAMembers.promise : Promise.resolve([makeMember(3, 2)])
    );

    render(<ChatPage />);

    await waitFor(() => {
      expect(screen.getByText("빠른-채널B")).toBeTruthy();
    });
    fireEvent.click(screen.getByText("빠른-채널B"));

    await waitFor(() => {
      expect(screen.getByText("채널B의 최신 메시지")).toBeTruthy();
    });

    expect(mockLeaveChatChannel).toHaveBeenCalledWith(1);
    expect(mockJoinChatChannel).toHaveBeenCalledWith(2);

    await act(async () => {
      slowADetail.resolve(chA);
      slowAMessages.resolve({
        items: [makeMessage(100, 1, "오래된 채널A 메시지")],
        next_cursor: null,
        has_more: false,
      });
      slowAMembers.resolve([makeMember(3, 1)]);
      emitChatMessage(
        makeMessage(101, 1, "지연 도착한 채널A 소켓 메시지", {
          sender_id: 2,
          sender_name: "김개발",
        })
      );
    });

    expect(screen.getByText("채널B의 최신 메시지")).toBeTruthy();
    expect(screen.queryByText("오래된 채널A 메시지")).toBeNull();
    expect(screen.queryByText("지연 도착한 채널A 소켓 메시지")).toBeNull();
  });

  it("deduplicates REST send + Socket echo and repeated Socket events by message.id", async () => {
    const ch = makeChannel(1, { name: "중복제거-채널" });
    mockGetChannels.mockResolvedValue([ch]);
    mockGetChannel.mockResolvedValue(ch);
    mockGetChannelMembers.mockResolvedValue([makeMember(3, 1)]);
    mockGetChannelMessages.mockResolvedValue({
      items: [makeMessage(10, 1, "초기 메시지")],
      next_cursor: null,
      has_more: false,
    });

    const sentMsg = makeMessage(11, 1, "REST와 소켓 동시 도착 메시지");
    const sendDeferred = createDeferred<MessageItem>();
    mockSendChannelMessage.mockReturnValueOnce(sendDeferred.promise);

    render(<ChatPage />);

    await waitFor(() => {
      expect(screen.getByText("초기 메시지")).toBeTruthy();
    });

    const textarea = screen.getByLabelText("메시지 입력");
    fireEvent.change(textarea, {
      target: { value: "REST와 소켓 동시 도착 메시지" },
    });
    fireEvent.click(screen.getByRole("button", { name: "전송" }));

    await act(async () => {
      emitChatMessage(sentMsg);
      emitChatMessage(sentMsg);
      sendDeferred.resolve(sentMsg);
    });

    await waitFor(() => {
      expect(
        screen.getAllByText("REST와 소켓 동시 도착 메시지")
      ).toHaveLength(1);
    });

    const remoteMsg = makeMessage(12, 1, "상대방 중복 수신 테스트", {
      sender_id: 2,
      sender_name: "김개발",
    });
    await act(async () => {
      emitChatMessage(remoteMsg);
      emitChatMessage(remoteMsg);
    });

    expect(screen.getAllByText("상대방 중복 수신 테스트")).toHaveLength(1);
  });

  it("buffers Socket messages arriving during initial REST fetch without losing them", async () => {
    const ch = makeChannel(1, { name: "초기경쟁-채널" });
    const restDeferred = createDeferred<MessageListResponse>();

    mockGetChannels.mockResolvedValue([ch]);
    mockGetChannel.mockResolvedValue(ch);
    mockGetChannelMembers.mockResolvedValue([makeMember(3, 1)]);
    mockGetChannelMessages.mockReturnValueOnce(restDeferred.promise);

    render(<ChatPage />);

    await waitFor(() => {
      expect(mockJoinChatChannel).toHaveBeenCalledWith(1);
    });

    await act(async () => {
      emitChatMessage(
        makeMessage(52, 1, "초기 로드 중 도착한 실시간 메시지", {
          sender_id: 2,
          sender_name: "김개발",
        })
      );
    });

    await act(async () => {
      restDeferred.resolve({
        items: [makeMessage(51, 1, "초기 REST 스냅샷 메시지")],
        next_cursor: null,
        has_more: false,
      });
    });

    await waitFor(() => {
      expect(screen.getByText("초기 REST 스냅샷 메시지")).toBeTruthy();
      expect(screen.getByText("초기 로드 중 도착한 실시간 메시지")).toBeTruthy();
    });
  });

  it("recovers multi-page missed messages and resyncs edited/deleted/reacted loaded messages on reconnect", async () => {
    const ch = makeChannel(1, { name: "재연결-채널" });
    const initialItems = [1, 2, 3, 4, 5, 6, 7].map((id) =>
      makeMessage(id, 1, `메시지-${id}`)
    );

    mockGetChannels.mockResolvedValue([ch]);
    mockGetChannel.mockResolvedValue(ch);
    mockGetChannelMembers.mockResolvedValue([makeMember(3, 1)]);
    mockGetChannelMessages
      .mockResolvedValueOnce({
        items: initialItems,
        next_cursor: null,
        has_more: false,
      })
      // Reconnect recovery after_id page 1
      .mockResolvedValueOnce({
        items: [
          makeMessage(6, 1, "메시지-6"),
          makeMessage(7, 1, "메시지-7"),
          makeMessage(8, 1, "누락-메시지-8", { sender_id: 2, sender_name: "김개발" }),
          makeMessage(9, 1, "누락-메시지-9", { sender_id: 2, sender_name: "김개발" }),
        ],
        next_cursor: 9,
        has_more: true,
      })
      // Reconnect recovery after_id page 2
      .mockResolvedValueOnce({
        items: [
          makeMessage(10, 1, "누락-메시지-10", { sender_id: 2, sender_name: "김개발" }),
        ],
        next_cursor: null,
        has_more: false,
      })
      // Reconnect loaded-message ids resync (message 1 edited + reacted, message 2 deleted!)
      .mockResolvedValueOnce({
        items: [
          makeMessage(1, 1, "오프라인 중 수정된 메시지-1", {
            is_edited: true,
            edited_at: "2026-12-26T12:00:00Z",
            updated_at: "2026-12-26T12:00:00Z",
            reactions: [{ emoji: "👍", count: 2, reacted_by_me: false }],
          }),
          makeMessage(2, 1, "", {
            is_deleted: true,
            deleted_at: "2026-12-26T12:01:00Z",
            updated_at: "2026-12-26T12:01:00Z",
          }),
        ],
        next_cursor: null,
        has_more: false,
      });

    render(<ChatPage />);

    await waitFor(() => {
      expect(screen.getByText("메시지-7")).toBeTruthy();
    });

    await act(async () => {
      emitSocketReconnect();
    });

    await waitFor(() => {
      expect(screen.getByText("누락-메시지-8")).toBeTruthy();
      expect(screen.getByText("누락-메시지-10")).toBeTruthy();
      expect(screen.getByText("오프라인 중 수정된 메시지-1")).toBeTruthy();
      expect(screen.getByText("삭제된 메시지입니다.")).toBeTruthy();
      expect(screen.getByLabelText("👍 리액션 2개")).toBeTruthy();
    });

    expect(mockGetChannelMessages).toHaveBeenCalledWith(1, {
      limit: 30,
      after_id: 2,
    });
    expect(mockGetChannelMessages).toHaveBeenCalledWith(1, {
      limit: 30,
      after_id: 9,
    });
    expect(mockGetChannelMessages).toHaveBeenCalledWith(1, {
      ids: [1, 2, 3, 4, 5, 6, 7],
    });
    expect(screen.queryByText("메시지-2")).toBeNull();
    expect(screen.getAllByText("메시지-6")).toHaveLength(1);
    expect(screen.getAllByText("메시지-7")).toHaveLength(1);
  });

  it("preserves scroll position when reading older messages and shows floating pill instead of force-scrolling", async () => {
    const ch = makeChannel(1, { name: "스크롤-채널" });
    mockGetChannels.mockResolvedValue([ch]);
    mockGetChannel.mockResolvedValue(ch);
    mockGetChannelMembers.mockResolvedValue([makeMember(3, 1)]);
    mockGetChannelMessages.mockResolvedValue({
      items: [makeMessage(20, 1, "기존 메시지")],
      next_cursor: null,
      has_more: false,
    });

    render(<ChatPage />);

    await waitFor(() => {
      expect(screen.getByText("기존 메시지")).toBeTruthy();
    });

    mockUpdateChannelReadPosition.mockClear();

    const logContainer = screen.getByRole("log");
    Object.defineProperty(logContainer, "scrollHeight", {
      configurable: true,
      value: 1000,
    });
    Object.defineProperty(logContainer, "clientHeight", {
      configurable: true,
      value: 300,
    });
    logContainer.scrollTop = 100;
    fireEvent.scroll(logContainer);

    await act(async () => {
      emitChatMessage(
        makeMessage(21, 1, "스크롤 중 도착한 새 메시지", {
          sender_id: 2,
          sender_name: "김개발",
        })
      );
    });

    expect(screen.getByText("스크롤 중 도착한 새 메시지")).toBeTruthy();
    expect(logContainer.scrollTop).toBe(100);
    expect(mockUpdateChannelReadPosition).not.toHaveBeenCalled();

    const jumpBtn = screen.getByRole("button", {
      name: /새 메시지 1건/,
    });
    fireEvent.click(jumpBtn);

    await waitFor(() => {
      expect(logContainer.scrollTop).toBe(1000);
      expect(mockUpdateChannelReadPosition).toHaveBeenCalledWith(1, 21);
    });
  });

  it("updates cross-channel unread badges without duplicates, respects hidden tabs, and syncs multi-tab reads", async () => {
    const ch1 = makeChannel(1, { name: "현재채널", unread_count: 0 });
    const ch2 = makeChannel(2, { name: "다른채널", unread_count: 1 });

    mockGetChannels.mockResolvedValue([ch1, ch2]);
    mockGetChannel.mockImplementation(async (id: number) =>
      id === 1 ? ch1 : { ...ch2, unread_count: 0, last_read_message_id: 99 }
    );
    mockGetChannelMembers.mockResolvedValue([makeMember(3, 1)]);
    mockGetChannelMessages.mockResolvedValue({
      items: [makeMessage(30, 1, "현재채널 메시지")],
      next_cursor: null,
      has_more: false,
    });

    render(<ChatPage />);

    await waitFor(() => {
      expect(screen.getByText("현재채널 메시지")).toBeTruthy();
    });

    await act(async () => {
      emitUnreadUpdated({
        channel_id: 2,
        message_id: 99,
        sender_id: 2,
        created_at: "2026-12-24T12:00:00Z",
      });
      emitUnreadUpdated({
        channel_id: 2,
        message_id: 99,
        sender_id: 2,
        created_at: "2026-12-24T12:00:00Z",
      });
      emitUnreadUpdated({
        channel_id: 2,
        message_id: 100,
        sender_id: 3,
        created_at: "2026-12-24T12:00:01Z",
      });
    });

    expect(screen.getByLabelText("미읽음 2건")).toBeTruthy();

    await act(async () => {
      emitReadUpdated({
        channel_id: 2,
        user_id: 3,
        last_read_message_id: 99,
      });
    });

    await waitFor(() => {
      expect(screen.queryByLabelText("미읽음 2건")).toBeNull();
    });

    mockUpdateChannelReadPosition.mockClear();
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "hidden",
    });

    await act(async () => {
      emitChatMessage(
        makeMessage(31, 1, "숨긴 탭 수신 메시지", {
          sender_id: 2,
          sender_name: "김개발",
        })
      );
    });
    expect(mockUpdateChannelReadPosition).not.toHaveBeenCalled();

    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "visible",
    });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });

    await waitFor(() => {
      expect(mockUpdateChannelReadPosition).toHaveBeenCalledWith(1, 31);
    });
  });

  it("isolates state on account switch and does not disconnect shared notification socket on unmount", async () => {
    const chHong = makeChannel(1, { name: "홍길동-전용채널" });
    const chDev = makeChannel(2, { name: "김개발-전용채널" });

    mockGetChannels.mockResolvedValueOnce([chHong]).mockResolvedValueOnce([chDev]);
    mockGetChannel.mockImplementation(async (id: number) =>
      id === 1 ? chHong : chDev
    );
    mockGetChannelMembers.mockResolvedValue([makeMember(3, 1)]);
    mockGetChannelMessages.mockImplementation(async (id: number) => ({
      items: [makeMessage(id * 10, id, id === 1 ? "홍길동 비밀" : "김개발 메시지")],
      next_cursor: null,
      has_more: false,
    }));

    const { rerender, unmount } = render(<ChatPage />);

    await waitFor(() => {
      expect(screen.getByText("홍길동 비밀")).toBeTruthy();
    });

    mockCurrentUser = {
      id: 2,
      employee_no: "EMP0002",
      name: "김개발",
      email: "developer@relay.local",
      department_id: 2,
      department_name: "개발팀",
      roles: ["DEVELOPER"],
    };
    mockAccessToken = "dev-token";

    rerender(<ChatPage />);

    await waitFor(() => {
      expect(screen.getByText("김개발 메시지")).toBeTruthy();
    });
    expect(screen.queryByText("홍길동 비밀")).toBeNull();
    expect(screen.queryByText("홍길동-전용채널")).toBeNull();

    unmount();
    expect(mockLeaveChatChannel).toHaveBeenCalledWith(2);
    expect(mockDisconnectNotificationSocket).not.toHaveBeenCalled();
  });

  it("loads older messages via cursor without duplicates, preserves scroll position, and syncs read position once", async () => {
    const ch = makeChannel(1, { name: "페이지네이션-채널" });
    mockGetChannels.mockResolvedValue([ch]);
    mockGetChannel.mockResolvedValue(ch);
    mockGetChannelMembers.mockResolvedValue([makeMember(3, 1)]);

    mockGetChannelMessages
      .mockResolvedValueOnce({
        items: [
          makeMessage(21, 1, "메시지 21"),
          makeMessage(22, 1, "메시지 22"),
        ],
        next_cursor: 21,
        has_more: true,
      })
      .mockResolvedValueOnce({
        items: [
          makeMessage(19, 1, "메시지 19"),
          makeMessage(20, 1, "메시지 20"),
          makeMessage(21, 1, "메시지 21"),
        ],
        next_cursor: null,
        has_more: false,
      });

    render(<ChatPage />);

    await waitFor(() => {
      expect(screen.getByText("메시지 22")).toBeTruthy();
    });

    await waitFor(() => {
      expect(mockUpdateChannelReadPosition).toHaveBeenCalledTimes(1);
      expect(mockUpdateChannelReadPosition).toHaveBeenCalledWith(1, 22);
    });

    const logContainer = screen.getByRole("log");
    let currentScrollHeight = 400;
    Object.defineProperty(logContainer, "scrollHeight", {
      configurable: true,
      get: () => currentScrollHeight,
    });
    logContainer.scrollTop = 50;

    const loadOlderBtn = screen.getByRole("button", {
      name: "이전 메시지 더 보기",
    });

    mockGetChannelMessages.mockReset();
    mockGetChannelMessages.mockImplementationOnce(async () => {
      currentScrollHeight = 700;
      return {
        items: [
          makeMessage(19, 1, "메시지 19"),
          makeMessage(20, 1, "메시지 20"),
          makeMessage(21, 1, "메시지 21"),
        ],
        next_cursor: null,
        has_more: false,
      };
    });

    fireEvent.click(loadOlderBtn);

    await waitFor(() => {
      expect(screen.getByText("메시지 19")).toBeTruthy();
    });

    expect(screen.getAllByText("메시지 21")).toHaveLength(1);
    expect(logContainer.scrollTop).toBe(350);
    expect(mockUpdateChannelReadPosition).toHaveBeenCalledTimes(1);
  });

  it("handles read API failure gracefully without breaking archived read-only channel UI", async () => {
    const archivedChannel = makeChannel(5, {
      name: "보관된-채널",
      is_archived: true,
      archived_at: "2026-12-24T09:00:00Z",
    });

    mockGetChannels.mockResolvedValue([archivedChannel]);
    mockGetChannel.mockResolvedValue(archivedChannel);
    mockGetChannelMembers.mockResolvedValue([makeMember(3, 5)]);
    mockGetChannelMessages.mockResolvedValue({
      items: [makeMessage(50, 5, "보관 전 마지막 메시지")],
      next_cursor: null,
      has_more: false,
    });
    mockUpdateChannelReadPosition.mockRejectedValue(
      new Error("transient read failure")
    );

    render(<ChatPage />);

    await waitFor(() => {
      expect(screen.getByText("보관 전 마지막 메시지")).toBeTruthy();
    });

    const textarea = screen.getByLabelText("메시지 입력") as HTMLTextAreaElement;
    expect(textarea.disabled).toBe(true);
    expect(
      screen.getByText(
        "보관된 채널은 읽기 전용입니다. 새 메시지를 작성할 수 없습니다."
      )
    ).toBeTruthy();
  });

  it("supports own-message inline edit/cancel/delete, hides edit/delete on other users' messages, and blocks delayed edit after delete", async () => {
    const ch = makeChannel(1, { name: "수정삭제-채널" });
    const ownMsg = makeMessage(10, 1, "내 원본 메시지", { sender_id: 3 });
    const otherMsg = makeMessage(11, 1, "남의 메시지", {
      sender_id: 2,
      sender_name: "김개발",
    });

    mockGetChannels.mockResolvedValue([ch]);
    mockGetChannel.mockResolvedValue(ch);
    mockGetChannelMembers.mockResolvedValue([makeMember(3, 1), makeMember(2, 1)]);
    mockGetChannelMessages.mockResolvedValue({
      items: [ownMsg, otherMsg],
      next_cursor: null,
      has_more: false,
    });

    mockUpdateChannelMessage.mockResolvedValueOnce({
      ...ownMsg,
      content: "수정 완료 본문",
      is_edited: true,
      edited_at: "2026-12-26T12:00:00Z",
      updated_at: "2026-12-26T12:00:00Z",
    });

    mockDeleteChannelMessage.mockResolvedValueOnce({
      ...ownMsg,
      content: "",
      is_edited: false,
      edited_at: null,
      is_deleted: true,
      deleted_at: "2026-12-26T12:05:00Z",
      updated_at: "2026-12-26T12:05:00Z",
      reactions: [],
    });

    render(<ChatPage />);

    await waitFor(() => {
      expect(screen.getByText("내 원본 메시지")).toBeTruthy();
      expect(screen.getByText("남의 메시지")).toBeTruthy();
    });

    const ownArticle = screen.getByText("내 원본 메시지").closest("article")!;
    const otherArticle = screen.getByText("남의 메시지").closest("article")!;

    // Own message shows 수정/삭제, other user's message hides both
    expect(within(ownArticle).getByRole("button", { name: "수정" })).toBeTruthy();
    expect(within(ownArticle).getByRole("button", { name: "삭제" })).toBeTruthy();
    expect(within(otherArticle).queryByRole("button", { name: "수정" })).toBeNull();
    expect(within(otherArticle).queryByRole("button", { name: "삭제" })).toBeNull();

    // Edit & Cancel restores view without API call
    fireEvent.click(within(ownArticle).getByRole("button", { name: "수정" }));
    fireEvent.change(within(ownArticle).getByLabelText("메시지 수정 입력"), {
      target: { value: "취소될 내용" },
    });
    fireEvent.click(within(ownArticle).getByRole("button", { name: "취소" }));
    expect(mockUpdateChannelMessage).not.toHaveBeenCalled();

    // Edit & Save succeeds and shows (수정됨)
    fireEvent.click(within(ownArticle).getByRole("button", { name: "수정" }));
    fireEvent.change(within(ownArticle).getByLabelText("메시지 수정 입력"), {
      target: { value: "수정 완료 본문" },
    });
    fireEvent.click(within(ownArticle).getByRole("button", { name: "저장" }));

    await waitFor(() => {
      expect(screen.getByText("수정 완료 본문")).toBeTruthy();
      expect(screen.getByText("(수정됨)")).toBeTruthy();
    });

    // Delete with confirmation -> shows "삭제된 메시지입니다." and hides edit/reaction buttons
    fireEvent.click(within(ownArticle).getByRole("button", { name: "삭제" }));
    fireEvent.click(within(ownArticle).getByRole("button", { name: "삭제 확인" }));

    await waitFor(() => {
      expect(screen.getByText("삭제된 메시지입니다.")).toBeTruthy();
    });
    expect(within(ownArticle).queryByRole("button", { name: "수정" })).toBeNull();
    expect(within(ownArticle).queryByLabelText("리액션 추가")).toBeNull();

    // Delayed edit socket event after delete MUST NOT resurrect original/edited text
    await act(async () => {
      emitMessageUpdated({
        id: 10,
        channel_id: 1,
        parent_message_id: null,
        content: "부활 시도 본문",
        is_edited: true,
        edited_at: "2026-12-26T12:10:00Z",
        updated_at: "2026-12-26T12:10:00Z",
      });
    });
    expect(screen.queryByText("부활 시도 본문")).toBeNull();
    expect(screen.getByText("삭제된 메시지입니다.")).toBeTruthy();
  });

  it("toggles reactions, syncs user-neutral Socket reactions, and manages ThreadPanel & channel switch isolation", async () => {
    const ch1 = makeChannel(1, { name: "스레드-채널1" });
    const ch2 = makeChannel(2, { name: "스레드-채널2" });
    const parentMsg = makeMessage(100, 1, "스레드 시작 메시지", {
      reply_count: 1,
    });
    const existingReply = makeMessage(101, 1, "기존 답글", {
      parent_message_id: 100,
      sender_id: 2,
      sender_name: "김개발",
    });
    const createdReply = makeMessage(102, 1, "내가 쓴 답글", {
      parent_message_id: 100,
      sender_id: 3,
      sender_name: "홍길동",
    });

    mockGetChannels.mockResolvedValue([ch1, ch2]);
    mockGetChannel.mockImplementation(async (id: number) =>
      id === 1 ? ch1 : ch2
    );
    mockGetChannelMembers.mockResolvedValue([makeMember(3, 1)]);
    mockGetChannelMessages.mockImplementation(async (id: number) => ({
      items:
        id === 1
          ? [parentMsg]
          : [makeMessage(200, 2, "채널2 메시지")],
      next_cursor: null,
      has_more: false,
    }));
    mockGetThreadReplies.mockResolvedValue({
      parent_message: parentMsg,
      items: [existingReply],
      next_cursor: null,
      has_more: false,
    });
    mockCreateThreadReply.mockResolvedValue(createdReply);
    mockAddMessageReaction.mockResolvedValue({
      channel_id: 1,
      message_id: 100,
      parent_message_id: null,
      emoji: "👍",
      reacted_by_me: true,
      reactions: [{ emoji: "👍", count: 1, reacted_by_me: true }],
    });
    mockRemoveMessageReaction.mockResolvedValue({
      channel_id: 1,
      message_id: 100,
      parent_message_id: null,
      emoji: "👍",
      reacted_by_me: false,
      reactions: [],
    });

    render(<ChatPage />);

    await waitFor(() => {
      expect(screen.getByText("스레드 시작 메시지")).toBeTruthy();
    });

    // 1. Add reaction 👍 via picker
    fireEvent.click(screen.getByLabelText("리액션 추가"));
    fireEvent.click(screen.getByLabelText("이모지 👍"));

    await waitFor(() => {
      const chip = screen.getByLabelText("👍 리액션 1개");
      expect(chip.getAttribute("aria-pressed")).toBe("true");
    });

    // User-neutral socket event from another user (actor_id=2) increments count to 2 while keeping reacted_by_me=true
    await act(async () => {
      emitReactionUpdated({
        channel_id: 1,
        message_id: 100,
        parent_message_id: null,
        actor_id: 2,
        emoji: "👍",
        action: "ADDED",
        reactions: [{ emoji: "👍", count: 2 }],
        updated_at: "2026-12-26T12:00:00Z",
      });
    });

    const chip2 = screen.getByLabelText("👍 리액션 2개");
    expect(chip2.getAttribute("aria-pressed")).toBe("true");

    // Clicking reaction chip again calls removeMessageReaction
    fireEvent.click(chip2);
    await waitFor(() => {
      expect(mockRemoveMessageReaction).toHaveBeenCalledWith(1, 100, "👍");
    });

    // 2. Open ThreadPanel, send reply, receive realtime reply, verify reply_count updates
    fireEvent.click(screen.getByRole("button", { name: "답글 1개" }));

    await waitFor(() => {
      expect(screen.getByLabelText("스레드 패널")).toBeTruthy();
      expect(screen.getByText("기존 답글")).toBeTruthy();
    });

    const replyInput = screen.getByLabelText("스레드 답글 입력");
    fireEvent.change(replyInput, { target: { value: "내가 쓴 답글" } });
    fireEvent.click(screen.getByRole("button", { name: /^답글$/ }));

    await waitFor(() => {
      expect(screen.getByText("내가 쓴 답글")).toBeTruthy();
      expect(screen.getByRole("button", { name: "답글 2개" })).toBeTruthy();
    });

    // Incoming realtime reply from another user appends to open thread & bumps reply_count to 3
    await act(async () => {
      emitThreadReplyNew({
        channel_id: 1,
        parent_message_id: 100,
        reply_count: 3,
        reply: makeMessage(103, 1, "실시간 상대방 답글", {
          parent_message_id: 100,
          sender_id: 2,
          sender_name: "김개발",
        }),
      });
    });

    expect(screen.getByText("실시간 상대방 답글")).toBeTruthy();
    expect(screen.getByRole("button", { name: "답글 3개" })).toBeTruthy();

    // 3. Deleting a reply via socket decrements reply_count and masks reply content
    await act(async () => {
      emitMessageDeleted({
        id: 103,
        channel_id: 1,
        parent_message_id: 100,
        is_deleted: true,
        deleted_at: "2026-12-26T12:05:00Z",
        updated_at: "2026-12-26T12:05:00Z",
        parent_reply_count: 2,
      });
    });
    expect(screen.queryByText("실시간 상대방 답글")).toBeNull();
    expect(screen.getByRole("button", { name: "답글 2개" })).toBeTruthy();

    // 4. Switching to Channel 2 closes ThreadPanel cleanly
    fireEvent.click(screen.getByText("스레드-채널2"));
    await waitFor(() => {
      expect(screen.getByText("채널2 메시지")).toBeTruthy();
    });
    expect(screen.queryByLabelText("스레드 패널")).toBeNull();
  });

  it("recovers missed chat messages, edits, deletes, reactions, and channel unread counts when Redis recovers without Socket reconnect", async () => {
    const ch1Initial = makeChannel(1, { name: "복구-채널", unread_count: 0 });
    const ch2Initial = makeChannel(2, { name: "다른-채널", unread_count: 0 });
    const ch2AfterOutage = makeChannel(2, { name: "다른-채널", unread_count: 2 });

    const m1 = makeMessage(100, 1, "장애 전 원본");
    const m2 = makeMessage(101, 1, "삭제될 메시지");
    const m1Edited = makeMessage(100, 1, "장애 중 수정됨", {
      is_edited: true,
      edited_at: "2026-12-27T01:02:00Z",
      reactions: [{ emoji: "👍", count: 1, reacted_by_me: false }],
    });
    const m2Deleted = makeMessage(101, 1, "", {
      is_deleted: true,
      deleted_at: "2026-12-27T01:03:00Z",
    });
    const m3Missed = makeMessage(102, 1, "장애 중 DB 저장된 신규 메시지", {
      sender_id: 2,
      sender_name: "김개발",
    });

    let recoveredPhase = false;
    mockGetChannels.mockImplementation(async () =>
      recoveredPhase ? [ch1Initial, ch2AfterOutage] : [ch1Initial, ch2Initial]
    );
    mockGetChannel.mockResolvedValue(ch1Initial);
    mockGetChannelMembers.mockResolvedValue([makeMember(3, 1)]);
    mockGetChannelMessages.mockImplementation(
      async (_cid: number, params?: { ids?: number[] }) => {
        if (params?.ids) {
          return {
            items: [m1Edited, m2Deleted],
            next_cursor: null,
            has_more: false,
          };
        }
        return {
          items: recoveredPhase ? [m1Edited, m2Deleted, m3Missed] : [m1, m2],
          next_cursor: null,
          has_more: false,
        };
      }
    );

    render(<ChatPage />);

    await waitFor(() => {
      expect(screen.getByText("장애 전 원본")).toBeTruthy();
      expect(screen.getByText("삭제될 메시지")).toBeTruthy();
    });

    // Simulate Redis outage followed by recovery (Socket itself NEVER disconnected!)
    recoveredPhase = true;
    await act(async () => {
      realtimeRecoveredListeners.forEach((cb) => cb());
    });

    await waitFor(() => {
      expect(screen.getByText("장애 중 수정됨")).toBeTruthy();
      expect(screen.queryByText("삭제될 메시지")).toBeNull();
      expect(screen.getByText("삭제된 메시지입니다.")).toBeTruthy();
      expect(screen.getByText("장애 중 DB 저장된 신규 메시지")).toBeTruthy();
      expect(screen.getByLabelText("👍 리액션 1개")).toBeTruthy();
      expect(screen.getByLabelText("미읽음 2건")).toBeTruthy();
    });
  });

  it("evicts user from active channel if kicked during Redis outage upon realtime recovery", async () => {
    const ch1 = makeChannel(1, { name: "강퇴-대상-비공개", channel_type: "PRIVATE" });
    const ch2 = makeChannel(2, { name: "유지-채널" });
    let kickedDuringOutage = false;

    mockGetChannels.mockImplementation(async () =>
      kickedDuringOutage ? [ch2] : [ch1, ch2]
    );
    mockGetChannel.mockImplementation(async (cid: number) =>
      cid === 1 ? ch1 : ch2
    );
    mockGetChannelMembers.mockResolvedValue([makeMember(3, 1)]);
    mockGetChannelMessages.mockImplementation(async (cid: number) => ({
      items: [
        makeMessage(
          cid === 1 ? 200 : 201,
          cid,
          cid === 1 ? "비공개 메시지" : "유지 채널 메시지"
        ),
      ],
      next_cursor: null,
      has_more: false,
    }));

    render(<ChatPage />);
    await waitFor(() => {
      expect(screen.getByText("비공개 메시지")).toBeTruthy();
    });

    // Kicked during Redis outage -> recovery detects channel 1 is no longer in joined list
    kickedDuringOutage = true;
    await act(async () => {
      realtimeRecoveredListeners.forEach((cb) => cb());
    });

    await waitFor(() => {
      expect(
        screen.getByText("채널 접근 권한이 변경되어 실시간 연결이 해제되었습니다.")
      ).toBeTruthy();
      expect(screen.queryByText("비공개 메시지")).toBeNull();
    });
  });

  it("UAT-001: never double-counts reply_count when chat:thread:reply:new arrives before REST reply response", async () => {
    const ch = makeChannel(1, { name: "스레드-중복방지" });
    const parentMsg = makeMessage(300, 1, "부모 메시지", { reply_count: 0 });
    const replyDeferred = createDeferred<MessageItem>();
    const createdReply = makeMessage(301, 1, "첫 답글", {
      parent_message_id: 300,
      parent_reply_count: 1,
    });

    mockGetChannels.mockResolvedValue([ch]);
    mockGetChannel.mockResolvedValue(ch);
    mockGetChannelMembers.mockResolvedValue([makeMember(3, 1)]);
    mockGetChannelMessages.mockResolvedValue({
      items: [parentMsg],
      next_cursor: null,
      has_more: false,
    });
    mockGetThreadReplies.mockResolvedValue({
      parent_message: parentMsg,
      items: [],
      next_cursor: null,
      has_more: false,
    });
    mockCreateThreadReply.mockReturnValueOnce(replyDeferred.promise);

    render(<ChatPage />);
    await waitFor(() => {
      expect(screen.getByText("부모 메시지")).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: "답글" }));
    await waitFor(() => {
      expect(screen.getByLabelText("스레드 패널")).toBeTruthy();
    });

    const threadPanel = screen.getByLabelText("스레드 패널");
    const replyInput = within(threadPanel).getByLabelText("스레드 답글 입력");
    fireEvent.change(replyInput, { target: { value: "첫 답글" } });
    fireEvent.click(
      within(threadPanel).getByRole("button", { name: /^답글$/ })
    );

    // Socket event arrives BEFORE REST response resolves (exact UAT-001 reproduction!)
    await act(async () => {
      emitThreadReplyNew({
        channel_id: 1,
        parent_message_id: 300,
        reply_count: 1,
        reply: createdReply,
      });
      // Duplicate socket event must also remain idempotent
      emitThreadReplyNew({
        channel_id: 1,
        parent_message_id: 300,
        reply_count: 1,
        reply: createdReply,
      });
    });

    // Now REST response resolves
    await act(async () => {
      replyDeferred.resolve(createdReply);
    });

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "답글 1개" })).toBeTruthy();
      expect(screen.queryByRole("button", { name: "답글 2개" })).toBeNull();
    });
  });

  it("UAT-002: supports @ mention autocomplete in MessageComposer, sends structured mentions, and highlights mention safely", async () => {
    const ch = makeChannel(1, { name: "멘션-채널" });
    mockGetChannels.mockResolvedValue([ch]);
    mockGetChannel.mockResolvedValue(ch);
    mockGetChannelMembers.mockResolvedValue([makeMember(3, 1), makeMember(2, 1)]);
    mockGetChannelMessages.mockResolvedValue({
      items: [],
      next_cursor: null,
      has_more: false,
    });
    mockGetChannelMentionTargets.mockResolvedValue([
      {
        target_type: "USER",
        target_id: 2,
        label: "김개발",
        department_name: "개발팀",
      },
    ]);
    mockSendChannelMessage.mockResolvedValue(
      makeMessage(401, 1, "@김개발 안녕하세요", {
        mentioned_user_ids: [2],
      })
    );

    render(<ChatPage />);
    await waitFor(() => {
      expect(screen.getByLabelText("메시지 입력")).toBeTruthy();
    });

    const input = screen.getByLabelText("메시지 입력") as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: "@김", selectionStart: 2 } });

    await waitFor(() => {
      expect(screen.getByRole("option", { name: /@김개발/ })).toBeTruthy();
    });

    fireEvent.mouseDown(screen.getByRole("option", { name: /@김개발/ }));
    expect(input.value).toBe("@김개발 ");

    fireEvent.change(input, {
      target: { value: "@김개발 안녕하세요", selectionStart: 10 },
    });
    fireEvent.click(screen.getByRole("button", { name: "전송" }));

    await waitFor(() => {
      expect(mockSendChannelMessage).toHaveBeenCalledWith(1, {
        content: "@김개발 안녕하세요",
        mentions: [{ target_type: "USER", target_id: 2 }],
      });
    });

    const highlighted = document.querySelector(".chat-mention-highlight");
    expect(highlighted?.textContent).toBe("@김개발");
  });
});
