import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  ChannelItem,
  ChannelMemberItem,
  MessageItem,
  MessageListResponse,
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

vi.mock("../hooks/useAuth", () => ({
  useAuth: () => ({
    user: {
      id: 3,
      employee_no: "EMP0003",
      name: "홍길동",
      email: "employee@relay.local",
      department_id: 3,
      department_name: "EMR팀",
      roles: ["EMPLOYEE"],
    },
    accessToken: "mock-token",
    isAuthenticated: true,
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
    created_by: 3,
    created_at: "2026-12-24T10:00:00Z",
    updated_at: "2026-12-24T10:00:00Z",
    ...overrides,
  };
}

function makeMessage(
  id: number,
  channelId: number,
  content: string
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
    mockGetIssueUsers.mockResolvedValue([]);
    mockUpdateChannelReadPosition.mockResolvedValue({
      channel_id: 1,
      user_id: 3,
      last_read_message_id: 10,
      last_read_at: "2026-12-24T11:00:00Z",
      updated: true,
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("ignores delayed responses from a previously selected channel (race condition defense)", async () => {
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

    // Wait for sidebar channels to render, then immediately switch to Channel B while Channel A is still pending
    await waitFor(() => {
      expect(screen.getByText("빠른-채널B")).toBeTruthy();
    });
    fireEvent.click(screen.getByText("빠른-채널B"));

    await waitFor(() => {
      expect(screen.getByText("채널B의 최신 메시지")).toBeTruthy();
    });

    // Now Channel A's slow responses arrive -> MUST NOT overwrite Channel B!
    await act(async () => {
      slowADetail.resolve(chA);
      slowAMessages.resolve({
        items: [makeMessage(100, 1, "오래된 채널A 메시지")],
        next_cursor: null,
        has_more: false,
      });
      slowAMembers.resolve([makeMember(3, 1)]);
    });

    expect(screen.getByText("채널B의 최신 메시지")).toBeTruthy();
    expect(screen.queryByText("오래된 채널A 메시지")).toBeNull();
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
          // Overlapping duplicate ID to verify dedupe
          makeMessage(21, 1, "메시지 21"),
        ],
        next_cursor: null,
        has_more: false,
      });

    render(<ChatPage />);

    await waitFor(() => {
      expect(screen.getByText("메시지 22")).toBeTruthy();
    });

    // Read position synced once to latest message (22)
    await waitFor(() => {
      expect(mockUpdateChannelReadPosition).toHaveBeenCalledTimes(1);
      expect(mockUpdateChannelReadPosition).toHaveBeenCalledWith(1, 22);
    });

    // Simulate scroll container metrics before prepending older messages
    const logContainer = screen.getByRole("log");
    let currentScrollHeight = 400;
    Object.defineProperty(logContainer, "scrollHeight", {
      configurable: true,
      get: () => currentScrollHeight,
    });
    logContainer.scrollTop = 50;

    // Click '이전 메시지 더 보기' and simulate increased height after prepend
    currentScrollHeight = 400;
    const loadOlderBtn = screen.getByRole("button", {
      name: "이전 메시지 더 보기",
    });

    // Update scrollHeight right when older page resolves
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

    // Dedupe verified: 메시지 21 appears exactly once
    expect(screen.getAllByText("메시지 21")).toHaveLength(1);
    // Scroll position preserved: 50 + (700 - 400) = 350
    expect(logContainer.scrollTop).toBe(350);
    // Loading older messages must NOT regress or re-call read position API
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
    expect(screen.getByRole("status").textContent).toContain("읽기 전용");
  });
});
