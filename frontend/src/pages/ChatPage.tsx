import axios from "axios";
import { useCallback, useEffect, useRef, useState } from "react";
import { useInRouterContext, useLocation } from "react-router-dom";

import {
  addMessageReaction,
  deleteChannelMessage,
  getChannel,
  getChannelMembers,
  getChannelMessages,
  getChannels,
  removeChannelMember,
  removeMessageReaction,
  sendChannelMessage,
  updateChannelMessage,
  updateChannelReadPosition,
} from "../api/chat";
import { getIssueUsers } from "../api/issue";
import {
  connectSharedSocket,
  getSocketConnectionStatus,
  joinChatChannel,
  leaveChatChannel,
  onChatChannelRemoved,
  onChatMessage,
  onChatMessageDeleted,
  onChatMessageUpdated,
  onChatReactionUpdated,
  onChatReadUpdated,
  onChatThreadReplyNew,
  onChatUnreadSync,
  onChatUnreadUpdated,
  onRealtimeRecovered,
  onSocketReconnect,
  onSocketStatusChange,
} from "../api/socket";
import ChannelBrowseModal from "../components/chat/ChannelBrowseModal";
import ChannelCreateModal from "../components/chat/ChannelCreateModal";
import ChannelHeader from "../components/chat/ChannelHeader";
import ChannelMemberPanel from "../components/chat/ChannelMemberPanel";
import ChannelSidebar from "../components/chat/ChannelSidebar";
import MessageComposer from "../components/chat/MessageComposer";
import MessageList from "../components/chat/MessageList";
import ThreadPanel from "../components/chat/ThreadPanel";
import { useAuth } from "../hooks/useAuth";
import { useChatThread } from "../hooks/useChatThread";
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
  SocketConnectionStatus,
} from "../types/chat";
import type { IssueUserOption } from "../types/issue";
import type { MentionInput } from "../types/mention";
import {
  applyDirectReactionResult,
  applyMessageDeleted,
  applyMessageUpdated,
  applyReactionUpdated,
  applyThreadReplyCount,
  mergeRefreshedMessages,
  mergeUniqueMessages,
} from "../utils/chatMessages";

const MESSAGE_PAGE_LIMIT = 30;
// PostgreSQL MVCC 동시 트랜잭션의 미세한 커밋 역전(id 역순 커밋)을 보완하기 위한 재연결 겹침 조회 구간
const RECONNECT_OVERLAP_COUNT = 5;
const MAX_RECOVERY_PAGES = 20;
const SYNC_IDS_CHUNK_SIZE = 100;

function extractErrorMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === "string" && detail.trim().length > 0) {
      return detail;
    }
  }
  return fallback;
}

function isDocumentVisible(): boolean {
  return typeof document === "undefined" || document.visibilityState === "visible";
}

function parsePositiveQueryInt(value: string | null): number | null {
  if (!value || !/^\d+$/.test(value)) {
    return null;
  }
  const num = Number(value);
  return num > 0 ? num : null;
}

type ChatDeepLinkTarget = {
  key: string;
  channelId: number;
  messageId: number | null;
  threadParentId: number | null;
};

function parseChatDeepLink(search: string): ChatDeepLinkTarget | null {
  if (!search) {
    return null;
  }
  const params = new URLSearchParams(search);
  const channelId = parsePositiveQueryInt(params.get("channelId"));
  if (channelId === null) {
    return null;
  }
  return {
    key: search,
    channelId,
    messageId: parsePositiveQueryInt(params.get("messageId")),
    threadParentId: parsePositiveQueryInt(params.get("threadParentId")),
  };
}

export default function ChatPage() {
  const inRouter = useInRouterContext();
  if (inRouter) {
    return <ChatPageWithRouter />;
  }
  return <ChatPageInner deepLinkSearch="" />;
}

function ChatPageWithRouter() {
  const location = useLocation();
  return <ChatPageInner deepLinkSearch={location.search} />;
}

function ChatPageInner({ deepLinkSearch }: { deepLinkSearch: string }) {
  const { user, accessToken } = useAuth();
  const currentUserId = user?.id ?? null;

  const [loadedForUserId, setLoadedForUserId] = useState<number | null>(null);
  const [channels, setChannels] = useState<ChannelItem[]>([]);
  const [allUsers, setAllUsers] = useState<IssueUserOption[]>([]);
  const [selectedChannelId, setSelectedChannelId] = useState<number | null>(
    null
  );
  const [loadedChannelId, setLoadedChannelId] = useState<number | null>(null);
  const [selectedChannel, setSelectedChannel] = useState<ChannelItem | null>(
    null
  );
  const [members, setMembers] = useState<ChannelMemberItem[]>([]);
  const [messages, setMessages] = useState<MessageItem[]>([]);
  const [nextCursor, setNextCursor] = useState<number | null>(null);
  const [hasMore, setHasMore] = useState(false);

  const [isLoadingChannels, setIsLoadingChannels] = useState(true);
  const [channelsError, setChannelsError] = useState("");
  const [isLoadingOlder, setIsLoadingOlder] = useState(false);
  const [messagesError, setMessagesError] = useState("");
  const [channelActionError, setChannelActionError] = useState("");
  const [channelNotice, setChannelNotice] = useState("");
  const [isLeavingChannel, setIsLeavingChannel] = useState(false);

  const [isMemberPanelOpen, setIsMemberPanelOpen] = useState(false);
  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);
  const [isBrowseModalOpen, setIsBrowseModalOpen] = useState(false);
  const [scrollToBottomTrigger, setScrollToBottomTrigger] = useState(0);
  const [pendingNewCount, setPendingNewCount] = useState(0);
  const [highlightedMessageId, setHighlightedMessageId] = useState<number | null>(
    null
  );
  const [connectionStatus, setConnectionStatus] =
    useState<SocketConnectionStatus>(() => getSocketConnectionStatus());

  const thread = useChatThread();
  const {
    openThread,
    closeThread,
    syncOpenThreadOnReconnect,
    handleIncomingThreadReply,
    handleThreadMessageUpdated,
    handleThreadMessageDeleted,
    handleThreadReactionUpdated,
    applyDirectMessageMutation,
    applyDirectReactions,
  } = thread;

  // 채널 전환 시 이전 채널의 지연 응답 및 지연 Socket 이벤트가 현재 채널을 덮어쓰지 않도록 epoch 관리
  const channelEpochRef = useRef(0);
  const activeChannelIdRef = useRef<number | null>(null);
  const loadedChannelIdRef = useRef<number | null>(null);
  const lastSyncedReadMapRef = useRef<Map<number, number>>(new Map());
  const seenUnreadMessageIdsRef = useRef<Set<number>>(new Set());
  const countedThreadReplyIdsRef = useRef<Set<number>>(new Set());
  const countedDeletedReplyIdsRef = useRef<Set<number>>(new Set());
  const lastReactionTsMapRef = useRef<Map<number, number>>(new Map());
  const handledDeepLinkKeyRef = useRef<string>("");
  const pendingDeepLinkRef = useRef<ChatDeepLinkTarget | null>(null);
  const messagesRef = useRef<MessageItem[]>([]);
  const channelsRef = useRef<ChannelItem[]>([]);
  const isNearBottomRef = useRef(true);
  const isRecoveringRef = useRef(false);
  const recoveryPendingRef = useRef(false);
  const bufferedSocketMessagesRef = useRef<{
    epoch: number;
    channelId: number;
    items: MessageItem[];
  }>({ epoch: 0, channelId: -1, items: [] });

  const syncParentIntoMainList = useCallback((parent: MessageItem) => {
    setMessages((prev) => {
      const next = mergeRefreshedMessages(prev, [parent]);
      messagesRef.current = next;
      return next;
    });
  }, []);

  const syncReadPosition = useCallback(
    async (channelId: number, latestMessageId: number, epoch: number) => {
      const prevSyncedId = lastSyncedReadMapRef.current.get(channelId) ?? 0;
      if (latestMessageId <= prevSyncedId) {
        return;
      }

      lastSyncedReadMapRef.current.set(channelId, latestMessageId);

      try {
        const result = await updateChannelReadPosition(
          channelId,
          latestMessageId
        );
        if (
          epoch !== channelEpochRef.current ||
          activeChannelIdRef.current !== channelId
        ) {
          return;
        }
        lastSyncedReadMapRef.current.set(
          channelId,
          result.last_read_message_id
        );
        setSelectedChannel((prev) =>
          prev && prev.id === channelId
            ? {
                ...prev,
                last_read_message_id: result.last_read_message_id,
                unread_count: 0,
              }
            : prev
        );
        setChannels((prev) => {
          const next = prev.map((c) =>
            c.id === channelId
              ? {
                  ...c,
                  last_read_message_id: result.last_read_message_id,
                  unread_count: 0,
                }
              : c
          );
          channelsRef.current = next;
          return next;
        });
      } catch {
        // 읽음 위치 API 실패 시 채팅 화면 동작을 중단하지 않으며 재시도 가능하도록 롤백
        if (lastSyncedReadMapRef.current.get(channelId) === latestMessageId) {
          lastSyncedReadMapRef.current.set(channelId, prevSyncedId);
        }
      }
    },
    []
  );

  const loadJoinedChannels = useCallback(
    async (preferredId?: number | null): Promise<ChannelItem[]> => {
      try {
        const joined = await getChannels({
          joined_only: true,
          include_archived: true,
        });

        for (const ch of joined) {
          if (ch.last_read_message_id !== null) {
            const existing = lastSyncedReadMapRef.current.get(ch.id) ?? 0;
            if (ch.last_read_message_id > existing) {
              lastSyncedReadMapRef.current.set(ch.id, ch.last_read_message_id);
            }
          }
        }

        channelsRef.current = joined;
        setChannels(joined);
        setChannelsError("");

        setSelectedChannelId((current) => {
          if (preferredId !== undefined) {
            return preferredId;
          }
          if (current !== null && joined.some((c) => c.id === current)) {
            return current;
          }
          return joined.length > 0 ? joined[0].id : null;
        });

        return joined;
      } catch (error) {
        setChannelsError(
          extractErrorMessage(error, "채널 목록을 불러오지 못했습니다.")
        );
        return [];
      } finally {
        setIsLoadingChannels(false);
      }
    },
    []
  );

  const markActiveLatestReadIfVisible = useCallback(() => {
    const channelId = activeChannelIdRef.current;
    if (
      channelId === null ||
      loadedChannelIdRef.current !== channelId ||
      !isDocumentVisible() ||
      !isNearBottomRef.current
    ) {
      return;
    }

    const currentMessages = messagesRef.current;
    if (currentMessages.length === 0) {
      return;
    }

    const latest = currentMessages[currentMessages.length - 1];
    setPendingNewCount(0);
    setChannels((prev) => {
      const next = prev.map((c) =>
        c.id === channelId ? { ...c, unread_count: 0 } : c
      );
      channelsRef.current = next;
      return next;
    });
    void syncReadPosition(channelId, latest.id, channelEpochRef.current);
  }, [syncReadPosition]);

  // 초기 채널 목록 및 사용자 목록 로드 (계정 전환 시 이전 사용자 상태 완전 격리)
  useEffect(() => {
    if (currentUserId === null) {
      return;
    }

    let cancelled = false;
    const targetUserId = currentUserId;

    const init = async () => {
      try {
        const [joined, userList] = await Promise.all([
          getChannels({ joined_only: true, include_archived: true }),
          getIssueUsers(),
        ]);

        if (cancelled) {
          return;
        }

        lastSyncedReadMapRef.current = new Map();
        seenUnreadMessageIdsRef.current = new Set();
        countedThreadReplyIdsRef.current = new Set();
        countedDeletedReplyIdsRef.current = new Set();
        lastReactionTsMapRef.current = new Map();
        handledDeepLinkKeyRef.current = "";
        pendingDeepLinkRef.current = null;

        for (const ch of joined) {
          if (ch.last_read_message_id !== null) {
            lastSyncedReadMapRef.current.set(ch.id, ch.last_read_message_id);
          }
        }

        channelsRef.current = joined;
        setLoadedForUserId(targetUserId);
        setChannels(joined);
        setAllUsers(userList.filter((u) => u.is_active));
        setChannelsError("");
        setChannelNotice("");
        setSelectedChannelId((prev) => {
          if (prev !== null && joined.some((c) => c.id === prev)) {
            return prev;
          }
          return joined.length > 0 ? joined[0].id : null;
        });
      } catch (error) {
        if (!cancelled) {
          setLoadedForUserId(targetUserId);
          setChannelsError(
            extractErrorMessage(error, "채팅 초기 정보를 불러오지 못했습니다.")
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoadingChannels(false);
        }
      }
    };

    void init();

    return () => {
      cancelled = true;
      channelsRef.current = [];
      messagesRef.current = [];
      loadedChannelIdRef.current = null;
      lastSyncedReadMapRef.current.clear();
      seenUnreadMessageIdsRef.current.clear();
      lastReactionTsMapRef.current.clear();
      closeThread();
    };
  }, [currentUserId, closeThread]);

  // 선택 채널 REST 로드 및 Socket.IO Channel Room 참여/이탈
  useEffect(() => {
    if (selectedChannelId === null || currentUserId === null) {
      channelEpochRef.current += 1;
      activeChannelIdRef.current = null;
      loadedChannelIdRef.current = null;
      messagesRef.current = [];
      return;
    }

    channelEpochRef.current += 1;
    const epoch = channelEpochRef.current;
    const targetChannelId = selectedChannelId;
    activeChannelIdRef.current = targetChannelId;
    loadedChannelIdRef.current = null;
    messagesRef.current = [];
    isNearBottomRef.current = true;
    bufferedSocketMessagesRef.current = {
      epoch,
      channelId: targetChannelId,
      items: [],
    };

    // 채널 Room 참여 (Socket 연결 중이라면 connect 직후 자동 재전송)
    void joinChatChannel(targetChannelId);

    const loadBundle = async () => {
      try {
        const [detail, messagePage, memberList] = await Promise.all([
          getChannel(targetChannelId),
          getChannelMessages(targetChannelId, { limit: MESSAGE_PAGE_LIMIT }),
          getChannelMembers(targetChannelId),
        ]);

        if (
          epoch !== channelEpochRef.current ||
          activeChannelIdRef.current !== targetChannelId
        ) {
          return;
        }

        // 초기 REST 조회 도중 도착한 실시간 Socket 이벤트를 유실 없이 병합
        const buffered =
          bufferedSocketMessagesRef.current.epoch === epoch &&
          bufferedSocketMessagesRef.current.channelId === targetChannelId
            ? bufferedSocketMessagesRef.current.items
            : [];
        bufferedSocketMessagesRef.current.items = [];

        const mergedMessages = mergeUniqueMessages(messagePage.items, buffered);
        for (const msg of mergedMessages) {
          seenUnreadMessageIdsRef.current.add(msg.id);
        }

        const tabVisible = isDocumentVisible();
        const detailForState: ChannelItem =
          tabVisible && detail.is_member && mergedMessages.length > 0
            ? { ...detail, unread_count: 0 }
            : detail;

        messagesRef.current = mergedMessages;
        loadedChannelIdRef.current = targetChannelId;

        setSelectedChannel(detailForState);
        setChannels((prev) => {
          const next = prev.map((c) =>
            c.id === detailForState.id ? detailForState : c
          );
          channelsRef.current = next;
          return next;
        });
        setMembers(memberList);
        setMessages(mergedMessages);
        setNextCursor(messagePage.next_cursor);
        setHasMore(messagePage.has_more);
        setPendingNewCount(0);
        setMessagesError("");
        setChannelActionError("");
        setLoadedChannelId(targetChannelId);
        setScrollToBottomTrigger((prev) => prev + 1);

        if (detail.last_read_message_id !== null) {
          const existing =
            lastSyncedReadMapRef.current.get(targetChannelId) ?? 0;
          if (detail.last_read_message_id > existing) {
            lastSyncedReadMapRef.current.set(
              targetChannelId,
              detail.last_read_message_id
            );
          }
        }

        if (mergedMessages.length > 0 && detail.is_member && tabVisible) {
          const latestMsg = mergedMessages[mergedMessages.length - 1];
          void syncReadPosition(targetChannelId, latestMsg.id, epoch);
        }

        // 채팅 멘션 알림 딥링크 대상 메시지 강조 및 스레드 자동 오픈
        const pendingLink = pendingDeepLinkRef.current;
        if (pendingLink && pendingLink.channelId === targetChannelId) {
          pendingDeepLinkRef.current = null;
          if (pendingLink.messageId !== null) {
            setHighlightedMessageId(pendingLink.messageId);
          }
          if (pendingLink.threadParentId !== null) {
            const parentId = pendingLink.threadParentId;
            const localParent = mergedMessages.find((m) => m.id === parentId);
            if (localParent) {
              setIsMemberPanelOpen(false);
              void openThread(
                targetChannelId,
                localParent,
                syncParentIntoMainList
              );
            } else {
              void getChannelMessages(targetChannelId, { ids: [parentId] })
                .then((res) => {
                  if (
                    epoch !== channelEpochRef.current ||
                    activeChannelIdRef.current !== targetChannelId
                  ) {
                    return;
                  }
                  const fetchedParent = res.items.find((m) => m.id === parentId);
                  if (fetchedParent) {
                    setIsMemberPanelOpen(false);
                    void openThread(
                      targetChannelId,
                      fetchedParent,
                      syncParentIntoMainList
                    );
                  }
                })
                .catch(() => {
                  // 권한 상실 또는 미존재 메시지는 무시
                });
            }
          }
        }
      } catch (error) {
        if (
          epoch !== channelEpochRef.current ||
          activeChannelIdRef.current !== targetChannelId
        ) {
          return;
        }
        messagesRef.current = [];
        loadedChannelIdRef.current = targetChannelId;
        setMessages([]);
        setMembers([]);
        setNextCursor(null);
        setHasMore(false);
        setPendingNewCount(0);
        setMessagesError(
          extractErrorMessage(error, "채널 정보를 불러오지 못했습니다.")
        );
        setLoadedChannelId(targetChannelId);
      }
    };

    void loadBundle();

    return () => {
      leaveChatChannel(targetChannelId);
      closeThread();
    };
  }, [
    selectedChannelId,
    currentUserId,
    syncReadPosition,
    openThread,
    closeThread,
    syncParentIntoMainList,
  ]);

  // 채팅 멘션 알림 클릭 시 /chat?channelId=...&messageId=...&threadParentId=... 딥링크 처리
  useEffect(() => {
    if (
      currentUserId === null ||
      loadedForUserId !== currentUserId ||
      isLoadingChannels
    ) {
      return;
    }

    const target = parseChatDeepLink(deepLinkSearch);
    if (!target || handledDeepLinkKeyRef.current === target.key) {
      return;
    }

    let cancelled = false;

    const applyDeepLink = async () => {
      await Promise.resolve();
      if (cancelled) {
        return;
      }
      handledDeepLinkKeyRef.current = target.key;

      const joinedChannel = channels.find((c) => c.id === target.channelId);
      if (!joinedChannel) {
        // 강퇴되었거나 접근 권한이 없는 채널(특히 PRIVATE 채널)의 알림 클릭 시 본문 노출 금지
        setHighlightedMessageId(null);
        setChannelNotice(
          "접근 권한이 없거나 참여 중이지 않은 채널의 알림입니다."
        );
        return;
      }

      setChannelNotice("");
      if (
        selectedChannelId === target.channelId &&
        loadedChannelIdRef.current === target.channelId
      ) {
        if (target.messageId !== null) {
          setHighlightedMessageId(target.messageId);
        }
        if (target.threadParentId !== null) {
          const parentId = target.threadParentId;
          const localParent = messagesRef.current.find((m) => m.id === parentId);
          if (localParent) {
            setIsMemberPanelOpen(false);
            void openThread(
              target.channelId,
              localParent,
              syncParentIntoMainList
            );
          } else {
            try {
              const res = await getChannelMessages(target.channelId, {
                ids: [parentId],
              });
              const fetchedParent = res.items.find((m) => m.id === parentId);
              if (
                !cancelled &&
                fetchedParent &&
                activeChannelIdRef.current === target.channelId
              ) {
                setIsMemberPanelOpen(false);
                void openThread(
                  target.channelId,
                  fetchedParent,
                  syncParentIntoMainList
                );
              }
            } catch {
              // 권한 상실 또는 미존재 메시지는 무시
            }
          }
        }
      } else {
        pendingDeepLinkRef.current = target;
        closeThread();
        setSelectedChannelId(target.channelId);
      }
    };

    void applyDeepLink();

    return () => {
      cancelled = true;
    };
  }, [
    deepLinkSearch,
    currentUserId,
    loadedForUserId,
    isLoadingChannels,
    channels,
    selectedChannelId,
    openThread,
    closeThread,
    syncParentIntoMainList,
  ]);

  // 브라우저 탭 활성화 시 현재 보고 있는 채널이 최하단이라면 읽음 위치 갱신
  useEffect(() => {
    const handleVisibilityChange = () => {
      if (isDocumentVisible()) {
        markActiveLatestReadIfVisible();
      }
    };

    document.addEventListener("visibilitychange", handleVisibilityChange);
    return () => {
      document.removeEventListener("visibilitychange", handleVisibilityChange);
    };
  }, [markActiveLatestReadIfVisible]);

  // 공유 Socket.IO 연결 구독 및 실시간 채팅 이벤트 / 재연결 복구 처리
  useEffect(() => {
    if (currentUserId === null || !accessToken) {
      return;
    }

    let isDisposed = false;
    connectSharedSocket(currentUserId, accessToken);

    const unsubscribeStatus = onSocketStatusChange((status) => {
      if (!isDisposed) {
        setConnectionStatus(status);
      }
    });

    const handleIncomingChatMessage = (incoming: MessageItem) => {
      if (isDisposed || incoming.parent_message_id !== null) {
        return;
      }

      const activeId = activeChannelIdRef.current;
      if (activeId === null || incoming.channel_id !== activeId) {
        return;
      }

      seenUnreadMessageIdsRef.current.add(incoming.id);

      // 초기 REST 번들 응답 대기 중에 도착한 이벤트는 버퍼링 후 병합
      if (loadedChannelIdRef.current !== activeId) {
        if (
          bufferedSocketMessagesRef.current.epoch === channelEpochRef.current &&
          bufferedSocketMessagesRef.current.channelId === activeId
        ) {
          bufferedSocketMessagesRef.current.items.push(incoming);
        }
        return;
      }

      const alreadyKnown = messagesRef.current.some(
        (item) => item.id === incoming.id
      );

      setMessages((prev) => {
        const next = mergeUniqueMessages(prev, [incoming]);
        messagesRef.current = next;
        return next;
      });

      if (alreadyKnown) {
        return;
      }

      const isOwnMessage = incoming.sender_id === currentUserId;
      const tabVisible = isDocumentVisible();
      const nearBottom = isNearBottomRef.current;

      if (isOwnMessage) {
        if (nearBottom) {
          setScrollToBottomTrigger((prev) => prev + 1);
        }
        void syncReadPosition(activeId, incoming.id, channelEpochRef.current);
        return;
      }

      if (tabVisible && nearBottom) {
        setScrollToBottomTrigger((prev) => prev + 1);
        setChannels((prev) => {
          const next = prev.map((c) =>
            c.id === activeId ? { ...c, unread_count: 0 } : c
          );
          channelsRef.current = next;
          return next;
        });
        void syncReadPosition(activeId, incoming.id, channelEpochRef.current);
      } else {
        if (!nearBottom) {
          setPendingNewCount((prev) => prev + 1);
        }
        setChannels((prev) => {
          const next = prev.map((c) =>
            c.id === activeId ? { ...c, unread_count: c.unread_count + 1 } : c
          );
          channelsRef.current = next;
          return next;
        });
      }
    };

    const handleMessageUpdatedEvent = (event: ChatMessageUpdatedEvent) => {
      if (isDisposed || event.channel_id !== activeChannelIdRef.current) {
        return;
      }
      setMessages((prev) => {
        const next = applyMessageUpdated(prev, event);
        messagesRef.current = next;
        return next;
      });
      handleThreadMessageUpdated(event);
    };

    const handleMessageDeletedEvent = (event: ChatMessageDeletedEvent) => {
      if (isDisposed || event.channel_id !== activeChannelIdRef.current) {
        return;
      }
      if (event.parent_message_id !== null) {
        countedDeletedReplyIdsRef.current.add(event.id);
      }
      setMessages((prev) => {
        const next = applyMessageDeleted(prev, event);
        messagesRef.current = next;
        return next;
      });
      handleThreadMessageDeleted(event);
    };

    const handleThreadReplyEvent = (event: ChatThreadReplyNewEvent) => {
      if (isDisposed || event.channel_id !== activeChannelIdRef.current) {
        return;
      }
      countedThreadReplyIdsRef.current.add(event.reply.id);
      setMessages((prev) => {
        const next = applyThreadReplyCount(
          prev,
          event.parent_message_id,
          event.reply_count
        );
        messagesRef.current = next;
        return next;
      });
      handleIncomingThreadReply(event);
    };

    const handleReactionUpdatedEvent = (event: ChatReactionUpdatedEvent) => {
      if (isDisposed || event.channel_id !== activeChannelIdRef.current) {
        return;
      }
      setMessages((prev) => {
        const next = applyReactionUpdated(
          prev,
          event,
          currentUserId,
          lastReactionTsMapRef.current
        );
        messagesRef.current = next;
        return next;
      });
      handleThreadReactionUpdated(
        event,
        currentUserId,
        lastReactionTsMapRef.current
      );
    };

    const handleUnreadUpdated = (event: ChatUnreadUpdatedEvent) => {
      if (isDisposed || event.sender_id === currentUserId) {
        return;
      }

      if (seenUnreadMessageIdsRef.current.has(event.message_id)) {
        return;
      }

      const tabVisible = isDocumentVisible();
      if (
        event.channel_id === activeChannelIdRef.current &&
        tabVisible &&
        isNearBottomRef.current
      ) {
        seenUnreadMessageIdsRef.current.add(event.message_id);
        return;
      }

      seenUnreadMessageIdsRef.current.add(event.message_id);

      const existsInSidebar = channelsRef.current.some(
        (c) => c.id === event.channel_id
      );
      if (existsInSidebar) {
        setChannels((prev) => {
          const next = prev.map((c) =>
            c.id === event.channel_id
              ? { ...c, unread_count: c.unread_count + 1 }
              : c
          );
          channelsRef.current = next;
          return next;
        });
      } else {
        void loadJoinedChannels();
      }
    };

    const handleUnreadSync = (event: ChatUnreadSyncEvent) => {
      if (isDisposed) {
        return;
      }
      void getChannel(event.channel_id)
        .then((updatedChannel) => {
          if (isDisposed) {
            return;
          }
          setChannels((prev) => {
            const next = prev.map((c) =>
              c.id === updatedChannel.id ? updatedChannel : c
            );
            channelsRef.current = next;
            return next;
          });
          setSelectedChannel((prev) =>
            prev && prev.id === updatedChannel.id ? updatedChannel : prev
          );
        })
        .catch(() => {
          // 일시 오류 시 다음 동기화에서 복구
        });
    };

    const handleChannelRemoved = (event: ChatChannelRemovedEvent) => {
      if (isDisposed || event.user_id !== currentUserId) {
        return;
      }

      leaveChatChannel(event.channel_id);

      if (event.channel_id === activeChannelIdRef.current) {
        channelEpochRef.current += 1;
        activeChannelIdRef.current = null;
        loadedChannelIdRef.current = null;
        messagesRef.current = [];
        closeThread();
        setIsMemberPanelOpen(false);
        setSelectedChannel(null);
        setMessages([]);
        setMembers([]);
        setPendingNewCount(0);
        setChannelNotice(
          "채널 멤버십이 종료되어 해당 채널의 실시간 연결이 해제되었습니다."
        );
        void loadJoinedChannels(undefined);
      } else {
        void loadJoinedChannels(activeChannelIdRef.current);
      }
    };

    const handleReadUpdated = (event: ChatReadUpdatedEvent) => {
      if (isDisposed || event.user_id !== currentUserId) {
        return;
      }

      const prevSynced = lastSyncedReadMapRef.current.get(event.channel_id) ?? 0;
      if (event.last_read_message_id > prevSynced) {
        lastSyncedReadMapRef.current.set(
          event.channel_id,
          event.last_read_message_id
        );
      }

      // 다른 브라우저 탭에서 읽음 처리된 경우 서버 기준 최신 unread_count 동기화
      void getChannel(event.channel_id)
        .then((updatedChannel) => {
          if (isDisposed) {
            return;
          }
          setChannels((prev) => {
            const next = prev.map((c) =>
              c.id === updatedChannel.id ? updatedChannel : c
            );
            channelsRef.current = next;
            return next;
          });
          setSelectedChannel((prev) =>
            prev && prev.id === updatedChannel.id ? updatedChannel : prev
          );
        })
        .catch(() => {
          // 일시 오류 시 다음 동기화에서 복구
        });
    };

    const runRealtimeRecovery = async (mode: "socket" | "redis") => {
      if (isDisposed) {
        return;
      }

      // 중복 REST 폭주 방지: 이미 복구 진행 중이면 1회만 후속 예약
      if (isRecoveringRef.current) {
        recoveryPendingRef.current = true;
        return;
      }

      isRecoveringRef.current = true;
      let currentMode: "socket" | "redis" = mode;
      try {
        do {
          recoveryPendingRef.current = false;

          // 1. 서버(PostgreSQL) 기준 전체 채널 목록 및 unread_count 재동기화
          const joinedChannels = await loadJoinedChannels();
          if (isDisposed) {
            return;
          }

          const targetChannelId = activeChannelIdRef.current;
          if (targetChannelId === null) {
            continue;
          }

          const epoch = channelEpochRef.current;

          // 1-1. 장애/오프라인 중 강퇴·탈퇴로 참여 목록에서 제외된 경우 즉시 UI 정리
          if (!joinedChannels.some((c) => c.id === targetChannelId)) {
            leaveChatChannel(targetChannelId);
            channelEpochRef.current += 1;
            activeChannelIdRef.current = null;
            loadedChannelIdRef.current = null;
            messagesRef.current = [];
            closeThread();
            setIsMemberPanelOpen(false);
            setSelectedChannel(null);
            setMessages([]);
            setMembers([]);
            setPendingNewCount(0);
            setChannelNotice(
              "채널 접근 권한이 변경되어 실시간 연결이 해제되었습니다."
            );
            continue;
          }

          // 2. 현재 채널 멤버십 재검증 및 Room 재참여
          const joinAck = await joinChatChannel(targetChannelId);
          if (
            isDisposed ||
            epoch !== channelEpochRef.current ||
            activeChannelIdRef.current !== targetChannelId
          ) {
            return;
          }

          if (!joinAck.ok && joinAck.code !== "TIMEOUT") {
            leaveChatChannel(targetChannelId);
            channelEpochRef.current += 1;
            activeChannelIdRef.current = null;
            loadedChannelIdRef.current = null;
            messagesRef.current = [];
            closeThread();
            setIsMemberPanelOpen(false);
            setSelectedChannel(null);
            setMessages([]);
            setMembers([]);
            setPendingNewCount(0);
            setChannelNotice(
              joinAck.error ||
                "채널 접근 권한이 변경되어 실시간 연결이 해제되었습니다."
            );
            await loadJoinedChannels(undefined);
            continue;
          }

          // 3. 오프라인/Redis 장애 중 누락된 신규 메시지 복구
          //    - Redis 복구(mode="redis"): authoritative 최신 페이지(limit=30)로 5건 초과의 커밋 역전·시차 누락 방지 후
          //      대량 유실(>30건) 시 after_id로 중간 구간을 연결
          //    - Socket 재연결(mode="socket"): 기존 겹침 구간(RECONNECT_OVERLAP_COUNT=5) after_id 순차 페이지네이션 유지
          try {
            const existingMsgs = messagesRef.current;
            const existingIds = new Set(existingMsgs.map((m) => m.id));
            let recovered: MessageItem[] = [];

            if (
              currentMode === "redis" ||
              existingMsgs.length <= RECONNECT_OVERLAP_COUNT
            ) {
              const latestPage = await getChannelMessages(targetChannelId, {
                limit: MESSAGE_PAGE_LIMIT,
              });
              if (
                isDisposed ||
                epoch !== channelEpochRef.current ||
                activeChannelIdRef.current !== targetChannelId
              ) {
                return;
              }

              recovered = latestPage.items;

              if (
                existingMsgs.length > RECONNECT_OVERLAP_COUNT &&
                latestPage.items.length >= MESSAGE_PAGE_LIMIT
              ) {
                const latestWindowIds = new Set(
                  latestPage.items.map((item) => item.id)
                );
                const anchorIdx = Math.max(
                  0,
                  existingMsgs.length - 1 - RECONNECT_OVERLAP_COUNT
                );
                const anchorMsg = existingMsgs[anchorIdx];
                const bridgesIntoLatestWindow = existingMsgs
                  .slice(anchorIdx)
                  .some((item) => latestWindowIds.has(item.id));

                if (!bridgesIntoLatestWindow && anchorMsg) {
                  let cursorId = anchorMsg.id;
                  for (
                    let pageIdx = 0;
                    pageIdx < MAX_RECOVERY_PAGES;
                    pageIdx += 1
                  ) {
                    const page = await getChannelMessages(targetChannelId, {
                      limit: MESSAGE_PAGE_LIMIT,
                      after_id: cursorId,
                    });

                    if (
                      isDisposed ||
                      epoch !== channelEpochRef.current ||
                      activeChannelIdRef.current !== targetChannelId
                    ) {
                      return;
                    }

                    recovered = mergeUniqueMessages(recovered, page.items);

                    const reachedLatestWindow = page.items.some((item) =>
                      latestWindowIds.has(item.id)
                    );
                    if (
                      reachedLatestWindow ||
                      !page.has_more ||
                      page.next_cursor === null ||
                      page.next_cursor === cursorId
                    ) {
                      break;
                    }
                    cursorId = page.next_cursor;
                  }
                }
              }
            } else {
              let cursorId =
                existingMsgs[existingMsgs.length - 1 - RECONNECT_OVERLAP_COUNT]
                  .id;

              for (let pageIdx = 0; pageIdx < MAX_RECOVERY_PAGES; pageIdx += 1) {
                const page = await getChannelMessages(targetChannelId, {
                  limit: MESSAGE_PAGE_LIMIT,
                  after_id: cursorId,
                });

                if (
                  isDisposed ||
                  epoch !== channelEpochRef.current ||
                  activeChannelIdRef.current !== targetChannelId
                ) {
                  return;
                }

                recovered = mergeUniqueMessages(recovered, page.items);

                if (
                  !page.has_more ||
                  page.next_cursor === null ||
                  page.next_cursor === cursorId
                ) {
                  break;
                }
                cursorId = page.next_cursor;
              }
            }

            if (
              isDisposed ||
              epoch !== channelEpochRef.current ||
              activeChannelIdRef.current !== targetChannelId
            ) {
              return;
            }

            // 4. 현재 화면에 로드된 과거 메시지(before_id 페이지 포함)의 수정/삭제/리액션/reply_count 재동기화
            const loadedIds = existingMsgs.map((m) => m.id);
            const refreshedItems: MessageItem[] = [];
            for (
              let offset = 0;
              offset < loadedIds.length;
              offset += SYNC_IDS_CHUNK_SIZE
            ) {
              const chunk = loadedIds.slice(offset, offset + SYNC_IDS_CHUNK_SIZE);
              const syncPage = await getChannelMessages(targetChannelId, {
                ids: chunk,
              });
              if (
                isDisposed ||
                epoch !== channelEpochRef.current ||
                activeChannelIdRef.current !== targetChannelId
              ) {
                return;
              }
              refreshedItems.push(...syncPage.items);
            }

            const newlyArrived = recovered.filter((m) => !existingIds.has(m.id));
            for (const msg of recovered) {
              seenUnreadMessageIdsRef.current.add(msg.id);
            }

            setMessages((prev) => {
              const refreshedPrev = mergeRefreshedMessages(prev, refreshedItems);
              const next = mergeUniqueMessages(refreshedPrev, recovered);
              messagesRef.current = next;
              return next;
            });

            if (newlyArrived.length > 0) {
              const tabVisible = isDocumentVisible();
              const nearBottom = isNearBottomRef.current;

              if (tabVisible && nearBottom) {
                setScrollToBottomTrigger((prev) => prev + 1);
                const latestRecovered = newlyArrived[newlyArrived.length - 1];
                setChannels((prev) => {
                  const next = prev.map((c) =>
                    c.id === targetChannelId ? { ...c, unread_count: 0 } : c
                  );
                  channelsRef.current = next;
                  return next;
                });
                void syncReadPosition(
                  targetChannelId,
                  latestRecovered.id,
                  epoch
                );
              } else if (!nearBottom) {
                const othersCount = newlyArrived.filter(
                  (m) => m.sender_id !== currentUserId && !m.is_deleted
                ).length;
                if (othersCount > 0) {
                  setPendingNewCount((prev) => prev + othersCount);
                }
              }
            }

            // 5. 열려 있는 스레드의 부모 메시지 및 답글 상태 재동기화
            await syncOpenThreadOnReconnect(
              targetChannelId,
              syncParentIntoMainList
            );
          } catch (error) {
            if (
              axios.isAxiosError(error) &&
              (error.response?.status === 403 || error.response?.status === 404)
            ) {
              leaveChatChannel(targetChannelId);
              closeThread();
              setIsMemberPanelOpen(false);
              setSelectedChannel(null);
              messagesRef.current = [];
              setMessages([]);
              setMembers([]);
              setPendingNewCount(0);
              setChannelNotice(
                "채널 접근 권한이 변경되어 실시간 연결이 해제되었습니다."
              );
              await loadJoinedChannels(undefined);
            }
            // 기타 일시적 복구 실패 시 기존 REST 목록은 유지하고 다음 재연결/전환 시 재시도
          }
          currentMode = "redis";
        } while (recoveryPendingRef.current && !isDisposed);
      } finally {
        isRecoveringRef.current = false;
      }
    };

    const handleSocketReconnect = () => {
      void runRealtimeRecovery("socket");
    };

    const handleRealtimeRecovered = () => {
      void runRealtimeRecovery("redis");
    };

    const unsubscribeMessage = onChatMessage(handleIncomingChatMessage);
    const unsubscribeMessageUpdated = onChatMessageUpdated(
      handleMessageUpdatedEvent
    );
    const unsubscribeMessageDeleted = onChatMessageDeleted(
      handleMessageDeletedEvent
    );
    const unsubscribeThreadReply = onChatThreadReplyNew(handleThreadReplyEvent);
    const unsubscribeReaction = onChatReactionUpdated(
      handleReactionUpdatedEvent
    );
    const unsubscribeUnread = onChatUnreadUpdated(handleUnreadUpdated);
    const unsubscribeUnreadSync = onChatUnreadSync(handleUnreadSync);
    const unsubscribeRemoved = onChatChannelRemoved(handleChannelRemoved);
    const unsubscribeRead = onChatReadUpdated(handleReadUpdated);
    const unsubscribeReconnect = onSocketReconnect(handleSocketReconnect);
    const unsubscribeRealtimeRecovered = onRealtimeRecovered(
      handleRealtimeRecovered
    );

    return () => {
      isDisposed = true;
      unsubscribeStatus();
      unsubscribeMessage();
      unsubscribeMessageUpdated();
      unsubscribeMessageDeleted();
      unsubscribeThreadReply();
      unsubscribeReaction();
      unsubscribeUnread();
      unsubscribeUnreadSync();
      unsubscribeRemoved();
      unsubscribeRead();
      unsubscribeReconnect();
      unsubscribeRealtimeRecovered();
    };
  }, [
    currentUserId,
    accessToken,
    loadJoinedChannels,
    syncReadPosition,
    closeThread,
    syncOpenThreadOnReconnect,
    syncParentIntoMainList,
    handleIncomingThreadReply,
    handleThreadMessageUpdated,
    handleThreadMessageDeleted,
    handleThreadReactionUpdated,
  ]);

  const handleSelectChannel = (channelId: number) => {
    if (channelId === selectedChannelId) {
      return;
    }
    setChannelNotice("");
    setHighlightedMessageId(null);
    setPendingNewCount(0);
    closeThread();
    setSelectedChannelId(channelId);
  };

  const handleNearBottomChange = useCallback(
    (nearBottom: boolean) => {
      isNearBottomRef.current = nearBottom;
      if (nearBottom) {
        markActiveLatestReadIfVisible();
      }
    },
    [markActiveLatestReadIfVisible]
  );

  const handleJumpToLatest = useCallback(() => {
    isNearBottomRef.current = true;
    setPendingNewCount(0);
    setScrollToBottomTrigger((prev) => prev + 1);
    markActiveLatestReadIfVisible();
  }, [markActiveLatestReadIfVisible]);

  const handleLoadOlderMessages = async () => {
    if (
      selectedChannelId === null ||
      nextCursor === null ||
      !hasMore ||
      isLoadingOlder
    ) {
      return;
    }

    const epoch = channelEpochRef.current;
    const targetChannelId = selectedChannelId;
    setIsLoadingOlder(true);
    setMessagesError("");

    try {
      const olderPage = await getChannelMessages(targetChannelId, {
        limit: MESSAGE_PAGE_LIMIT,
        before_id: nextCursor,
      });

      if (
        epoch !== channelEpochRef.current ||
        activeChannelIdRef.current !== targetChannelId
      ) {
        return;
      }

      setMessages((prev) => {
        const next = mergeUniqueMessages(prev, olderPage.items);
        messagesRef.current = next;
        return next;
      });
      setNextCursor(olderPage.next_cursor);
      setHasMore(olderPage.has_more);
    } catch (error) {
      if (epoch === channelEpochRef.current) {
        setMessagesError(
          extractErrorMessage(error, "이전 메시지를 불러오지 못했습니다.")
        );
      }
      throw error;
    } finally {
      if (epoch === channelEpochRef.current) {
        setIsLoadingOlder(false);
      }
    }
  };

  const handleSendMessage = async (
    content: string,
    mentions?: MentionInput[]
  ) => {
    if (selectedChannelId === null) {
      return;
    }

    const epoch = channelEpochRef.current;
    const targetChannelId = selectedChannelId;

    try {
      const created = await sendChannelMessage(targetChannelId, {
        content,
        ...(mentions && mentions.length > 0 ? { mentions } : {}),
      });

      if (
        epoch !== channelEpochRef.current ||
        activeChannelIdRef.current !== targetChannelId
      ) {
        return;
      }

      seenUnreadMessageIdsRef.current.add(created.id);
      setMessages((prev) => {
        const next = mergeUniqueMessages(prev, [created]);
        messagesRef.current = next;
        return next;
      });
      setPendingNewCount(0);
      setScrollToBottomTrigger((prev) => prev + 1);
      void syncReadPosition(targetChannelId, created.id, epoch);
    } catch (error) {
      throw new Error(
        extractErrorMessage(error, "메시지 전송에 실패했습니다."),
        { cause: error }
      );
    }
  };

  const handleEditMessage = useCallback(
    async (messageId: number, content: string) => {
      const targetChannelId = activeChannelIdRef.current;
      if (targetChannelId === null) {
        return;
      }
      const epoch = channelEpochRef.current;

      try {
        const updated = await updateChannelMessage(targetChannelId, messageId, {
          content,
        });
        if (
          epoch !== channelEpochRef.current ||
          activeChannelIdRef.current !== targetChannelId
        ) {
          return;
        }
        setMessages((prev) => {
          const next = mergeRefreshedMessages(prev, [updated]);
          messagesRef.current = next;
          return next;
        });
        applyDirectMessageMutation(updated);
      } catch (error) {
        throw new Error(
          extractErrorMessage(error, "메시지 수정에 실패했습니다."),
          { cause: error }
        );
      }
    },
    [applyDirectMessageMutation]
  );

  const handleDeleteMessage = useCallback(
    async (messageId: number) => {
      const targetChannelId = activeChannelIdRef.current;
      if (targetChannelId === null) {
        return;
      }
      const epoch = channelEpochRef.current;

      try {
        const deleted = await deleteChannelMessage(targetChannelId, messageId);
        if (
          epoch !== channelEpochRef.current ||
          activeChannelIdRef.current !== targetChannelId
        ) {
          return;
        }
        setMessages((prev) => {
          let next = mergeRefreshedMessages(prev, [deleted]);
          if (deleted.parent_message_id !== null) {
            if (
              deleted.parent_reply_count !== null &&
              deleted.parent_reply_count !== undefined
            ) {
              countedDeletedReplyIdsRef.current.add(deleted.id);
              next = applyThreadReplyCount(
                next,
                deleted.parent_message_id,
                deleted.parent_reply_count
              );
            } else if (!countedDeletedReplyIdsRef.current.has(deleted.id)) {
              countedDeletedReplyIdsRef.current.add(deleted.id);
              next = next.map((m) =>
                m.id === deleted.parent_message_id
                  ? { ...m, reply_count: Math.max(0, (m.reply_count ?? 1) - 1) }
                  : m
              );
            }
          }
          messagesRef.current = next;
          return next;
        });
        applyDirectMessageMutation(deleted);
      } catch (error) {
        throw new Error(
          extractErrorMessage(error, "메시지 삭제에 실패했습니다."),
          { cause: error }
        );
      }
    },
    [applyDirectMessageMutation]
  );

  const handleToggleReaction = useCallback(
    async (
      messageId: number,
      emoji: string,
      currentlyReacted: boolean
    ) => {
      const targetChannelId = activeChannelIdRef.current;
      if (targetChannelId === null) {
        return;
      }
      const epoch = channelEpochRef.current;

      try {
        const res = currentlyReacted
          ? await removeMessageReaction(targetChannelId, messageId, emoji)
          : await addMessageReaction(targetChannelId, messageId, emoji);

        if (
          epoch !== channelEpochRef.current ||
          activeChannelIdRef.current !== targetChannelId
        ) {
          return;
        }

        setMessages((prev) => {
          const next = applyDirectReactionResult(prev, messageId, res.reactions);
          messagesRef.current = next;
          return next;
        });
        applyDirectReactions(messageId, res.reactions);
      } catch (error) {
        throw new Error(
          extractErrorMessage(error, "리액션 처리에 실패했습니다."),
          { cause: error }
        );
      }
    },
    [applyDirectReactions]
  );

  const handleOpenThread = useCallback(
    (parentMessage: MessageItem) => {
      const targetChannelId = activeChannelIdRef.current;
      if (targetChannelId === null) {
        return;
      }
      // 우측 패널 충돌 방지를 위해 멤버 패널과 스레드 패널을 상호 배타적으로 표시
      setIsMemberPanelOpen(false);
      void thread.openThread(
        targetChannelId,
        parentMessage,
        syncParentIntoMainList
      );
    },
    [thread, syncParentIntoMainList]
  );

  const handleSendThreadReply = useCallback(
    async (content: string, mentions?: MentionInput[]) => {
      await thread.sendReply(content, mentions, (parentId, created) => {
        setMessages((prev) => {
          let next = prev;
          if (
            created.parent_reply_count !== null &&
            created.parent_reply_count !== undefined
          ) {
            countedThreadReplyIdsRef.current.add(created.id);
            next = applyThreadReplyCount(
              prev,
              parentId,
              created.parent_reply_count
            );
          } else if (!countedThreadReplyIdsRef.current.has(created.id)) {
            countedThreadReplyIdsRef.current.add(created.id);
            next = prev.map((m) =>
              m.id === parentId
                ? { ...m, reply_count: (m.reply_count ?? 0) + 1 }
                : m
            );
          }
          messagesRef.current = next;
          return next;
        });
      });
    },
    [thread]
  );

  const handleToggleMemberPanel = () => {
    setIsMemberPanelOpen((prev) => {
      const next = !prev;
      if (next) {
        closeThread();
      }
      return next;
    });
  };

  const handleChannelCreated = async (created: ChannelItem) => {
    setIsCreateModalOpen(false);
    setChannelNotice("");
    await loadJoinedChannels(created.id);
  };

  const handleJoinedFromBrowse = async (channelId: number) => {
    setIsBrowseModalOpen(false);
    setChannelNotice("");
    await loadJoinedChannels(channelId);
  };

  const handleSelectFromBrowse = (channelId: number) => {
    setIsBrowseModalOpen(false);
    setChannelNotice("");
    setSelectedChannelId(channelId);
  };

  const handleMembersChanged = async () => {
    if (selectedChannelId === null) {
      return;
    }

    const epoch = channelEpochRef.current;
    const targetChannelId = selectedChannelId;

    const [detail, memberList] = await Promise.all([
      getChannel(targetChannelId),
      getChannelMembers(targetChannelId),
    ]);

    if (
      epoch !== channelEpochRef.current ||
      activeChannelIdRef.current !== targetChannelId
    ) {
      return;
    }

    setSelectedChannel(detail);
    setMembers(memberList);
    await loadJoinedChannels(targetChannelId);
  };

  const handleLeaveChannel = async () => {
    if (
      selectedChannelId === null ||
      currentUserId === null ||
      isLeavingChannel
    ) {
      return;
    }

    setChannelActionError("");
    setIsLeavingChannel(true);

    try {
      await removeChannelMember(selectedChannelId, currentUserId);
      leaveChatChannel(selectedChannelId);
      closeThread();
      setIsMemberPanelOpen(false);
      setSelectedChannel(null);
      messagesRef.current = [];
      setMessages([]);
      setMembers([]);
      setPendingNewCount(0);
      await loadJoinedChannels(undefined);
    } catch (error) {
      setChannelActionError(
        extractErrorMessage(error, "채널 탈퇴에 실패했습니다.")
      );
    } finally {
      setIsLeavingChannel(false);
    }
  };

  const handleLeftFromMemberPanel = async () => {
    if (selectedChannelId !== null) {
      leaveChatChannel(selectedChannelId);
    }
    closeThread();
    setIsMemberPanelOpen(false);
    setSelectedChannel(null);
    messagesRef.current = [];
    setMessages([]);
    setMembers([]);
    setPendingNewCount(0);
    await loadJoinedChannels(undefined);
  };

  const isStaleUserData =
    currentUserId === null || loadedForUserId !== currentUserId;
  const effectiveChannels = isStaleUserData ? [] : channels;
  const effectiveSelectedChannelId = isStaleUserData ? null : selectedChannelId;

  const isLoadingChannelData =
    effectiveSelectedChannelId !== null &&
    loadedChannelId !== effectiveSelectedChannelId;
  const visibleMessages =
    isStaleUserData || isLoadingChannelData ? [] : messages;
  const visibleMembers = isStaleUserData || isLoadingChannelData ? [] : members;
  const visibleHasMore =
    isStaleUserData || isLoadingChannelData ? false : hasMore;
  const visibleMessagesError =
    isStaleUserData || isLoadingChannelData ? "" : messagesError;

  const activeChannel = isStaleUserData
    ? null
    : selectedChannel && selectedChannel.id === effectiveSelectedChannelId
      ? selectedChannel
      : effectiveChannels.find((c) => c.id === effectiveSelectedChannelId) ??
        null;

  const composerDisabled =
    !activeChannel || activeChannel.is_archived || !activeChannel.is_member;
  const composerDisabledReason = activeChannel?.is_archived
    ? "보관된 채널은 읽기 전용입니다. 새 메시지를 작성할 수 없습니다."
    : !activeChannel?.is_member
      ? "채널 멤버만 메시지를 작성할 수 있습니다."
      : undefined;

  const showThreadPanel =
    !isStaleUserData &&
    !isLoadingChannelData &&
    activeChannel !== null &&
    thread.activeThreadParent !== null &&
    thread.activeThreadParent.channel_id === activeChannel.id;

  return (
    <div className="chat-page">
      <ChannelSidebar
        channels={effectiveChannels}
        selectedChannelId={effectiveSelectedChannelId}
        isLoading={isLoadingChannels || isStaleUserData}
        errorMessage={channelsError}
        connectionStatus={connectionStatus}
        onSelectChannel={handleSelectChannel}
        onOpenCreateModal={() => setIsCreateModalOpen(true)}
        onOpenBrowseModal={() => setIsBrowseModalOpen(true)}
      />

      <section className="chat-main-area" aria-label="채팅 대화 영역">
        {channelNotice && (
          <div className="chat-banner-notice" role="status">
            {channelNotice}
          </div>
        )}

        {!activeChannel ? (
          <div className="chat-empty-workspace">
            <h2>채팅 채널을 선택하세요</h2>
            <p>
              좌측에서 참여 중인 채널을 선택하거나 새 채널을 생성·탐색할 수
              있습니다.
            </p>
            <div className="chat-empty-workspace-actions">
              <button
                type="button"
                className="chat-primary-button"
                onClick={() => setIsCreateModalOpen(true)}
              >
                + 새 채널 만들기
              </button>
              <button
                type="button"
                className="chat-secondary-button"
                onClick={() => setIsBrowseModalOpen(true)}
              >
                공개 채널 탐색
              </button>
            </div>
          </div>
        ) : (
          <>
            <ChannelHeader
              channel={activeChannel}
              isMemberPanelOpen={isMemberPanelOpen}
              isLeaving={isLeavingChannel}
              onToggleMemberPanel={handleToggleMemberPanel}
              onLeaveChannel={handleLeaveChannel}
            />

            {channelActionError && (
              <div className="chat-banner-error" role="alert">
                {channelActionError}
              </div>
            )}

            <div className="chat-body-split">
              <div className="chat-conversation-column">
                <MessageList
                  messages={visibleMessages}
                  currentUserId={currentUserId ?? -1}
                  isReadOnly={composerDisabled}
                  isLoading={isLoadingChannelData}
                  isLoadingOlder={isLoadingOlder}
                  hasMore={visibleHasMore}
                  errorMessage={visibleMessagesError}
                  scrollToBottomTrigger={scrollToBottomTrigger}
                  pendingNewCount={pendingNewCount}
                  highlightedMessageId={highlightedMessageId}
                  onLoadOlder={handleLoadOlderMessages}
                  onNearBottomChange={handleNearBottomChange}
                  onJumpToLatest={handleJumpToLatest}
                  onEditMessage={handleEditMessage}
                  onDeleteMessage={handleDeleteMessage}
                  onToggleReaction={handleToggleReaction}
                  onOpenThread={handleOpenThread}
                />

                <MessageComposer
                  key={activeChannel.id}
                  channelId={activeChannel.id}
                  channelName={activeChannel.name}
                  disabled={composerDisabled}
                  disabledReason={composerDisabledReason}
                  onSend={handleSendMessage}
                />
              </div>

              {isMemberPanelOpen && !showThreadPanel && currentUserId !== null && (
                <ChannelMemberPanel
                  key={activeChannel.id}
                  channel={activeChannel}
                  members={visibleMembers}
                  allUsers={allUsers}
                  currentUserId={currentUserId}
                  isLoading={isLoadingChannelData}
                  onMembersChanged={handleMembersChanged}
                  onLeftChannel={handleLeftFromMemberPanel}
                  onClose={() => setIsMemberPanelOpen(false)}
                />
              )}

              {showThreadPanel &&
                thread.activeThreadParent !== null &&
                currentUserId !== null && (
                  <ThreadPanel
                    key={`${activeChannel.id}-${thread.activeThreadParent.id}`}
                    channelName={activeChannel.name}
                    parentMessage={thread.activeThreadParent}
                    replies={thread.replies}
                    currentUserId={currentUserId}
                    isChannelReadOnly={composerDisabled}
                    isLoading={thread.isLoading}
                    isLoadingOlder={thread.isLoadingOlder}
                    hasMore={thread.hasMore}
                    errorMessage={thread.errorMessage}
                    highlightedReplyId={highlightedMessageId}
                    onClose={closeThread}
                    onLoadOlder={thread.loadOlderReplies}
                    onSendReply={handleSendThreadReply}
                    onEditMessage={handleEditMessage}
                    onDeleteMessage={handleDeleteMessage}
                    onToggleReaction={handleToggleReaction}
                  />
                )}
            </div>
          </>
        )}
      </section>

      {isCreateModalOpen && currentUserId !== null && (
        <ChannelCreateModal
          currentUserId={currentUserId}
          users={allUsers}
          onClose={() => setIsCreateModalOpen(false)}
          onCreated={(created) => void handleChannelCreated(created)}
        />
      )}

      {isBrowseModalOpen && (
        <ChannelBrowseModal
          onClose={() => setIsBrowseModalOpen(false)}
          onJoined={handleJoinedFromBrowse}
          onSelectExisting={handleSelectFromBrowse}
        />
      )}
    </div>
  );
}
