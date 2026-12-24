import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  ChannelItem,
  ChannelMemberItem,
  ChatChannelRemovedEvent,
  ChatReadUpdatedEvent,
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
const mockUpdateChannelReadPosition = vi.fn();
const mockRemoveChannelMember = vi.fn();
const mockGetIssueUsers = vi.fn();

const mockConnectSharedSocket = vi.fn();
const mockDisconnectNotificationSocket = vi.fn();
const mockJoinChatChannel = vi.fn();
const mockLeaveChatChannel = vi.fn();

const chatMessageListeners = new Set<(message: MessageItem) => void>();
const chatUnreadListeners = new Set<(event: ChatUnreadUpdatedEvent) => void>();
const chatRemovedListeners = new Set<(event: ChatChannelRemovedEvent) => void>();
const chatReadListeners = new Set<(event: ChatReadUpdatedEvent) => void>();
const reconnectListeners = new Set<() => void>();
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
  updateChannelReadPosition: (...args: unknown[]) =>
    mockUpdateChannelReadPosition(...args),
  removeChannelMember: (...args: unknown[]) => mockRemoveChannelMember(...args),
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
  onChatUnreadUpdated: (cb: (ev: ChatUnreadUpdatedEvent) => void) => {
    chatUnreadListeners.add(cb);
    return () => {
      chatUnreadListeners.delete(cb);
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
}));

function emitChatMessage(msg: MessageItem) {
  chatMessageListeners.forEach((cb) => cb(msg));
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
    chatUnreadListeners.clear();
    chatRemovedListeners.clear();
    chatReadListeners.clear();
    reconnectListeners.clear();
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

    // Previous channel room left & new channel room joined
    expect(mockLeaveChatChannel).toHaveBeenCalledWith(1);
    expect(mockJoinChatChannel).toHaveBeenCalledWith(2);

    // Delayed Channel A REST response & delayed Channel A socket event arrive -> MUST NOT contaminate Channel B!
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

    // User sends message; Socket echo arrives BEFORE REST promise resolves, then REST resolves, then duplicate Socket repeats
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

    // Repeated remote message event must also render exactly once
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

    // Socket message arrives BEFORE initial REST fetch finishes
    await act(async () => {
      emitChatMessage(
        makeMessage(52, 1, "초기 로드 중 도착한 실시간 메시지", {
          sender_id: 2,
          sender_name: "김개발",
        })
      );
    });

    // Initial REST response returns only older snapshot [51]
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

  it("recovers multi-page missed messages with overlap window on Socket reconnect and merges without duplicates", async () => {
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
      // Reconnect recovery page 1 (overlap starting from id=2 -> returns 3..9, has_more=true)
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
      // Reconnect recovery page 2 (after_id=9 -> returns 10, has_more=false)
      .mockResolvedValueOnce({
        items: [
          makeMessage(10, 1, "누락-메시지-10", { sender_id: 2, sender_name: "김개발" }),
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
      expect(screen.getByText("누락-메시지-9")).toBeTruthy();
      expect(screen.getByText("누락-메시지-10")).toBeTruthy();
    });

    // Verify overlap cursor was used (7 - 1 - 5 = index 1 -> id 2) and second page used next_cursor=9
    expect(mockGetChannelMessages).toHaveBeenCalledWith(1, {
      limit: 30,
      after_id: 2,
    });
    expect(mockGetChannelMessages).toHaveBeenCalledWith(1, {
      limit: 30,
      after_id: 9,
    });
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

    // Remote message arrives while user is scrolled up reading older history
    await act(async () => {
      emitChatMessage(
        makeMessage(21, 1, "스크롤 중 도착한 새 메시지", {
          sender_id: 2,
          sender_name: "김개발",
        })
      );
    });

    expect(screen.getByText("스크롤 중 도착한 새 메시지")).toBeTruthy();
    // Must NOT force-scroll to bottom and must NOT mark read prematurely
    expect(logContainer.scrollTop).toBe(100);
    expect(mockUpdateChannelReadPosition).not.toHaveBeenCalled();

    // Floating button appears; clicking jumps to bottom and marks latest message read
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

    // Cross-channel unread event increments ch2 badge (1 -> 2), duplicate event ignored, own sender ignored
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
        sender_id: 3, // own message -> ignored!
        created_at: "2026-12-24T12:00:01Z",
      });
    });

    expect(screen.getByLabelText("미읽음 2건")).toBeTruthy();

    // Multi-tab read sync clears ch2 unread badge when read on another tab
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

    // When tab is hidden, incoming message on active channel must NOT mark read immediately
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

    // Returning tab to visible syncs read position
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

    // Switch account to 김개발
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

    // Unmounting ChatPage leaves channel room but NEVER disconnects shared Notification socket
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
});
