import axios from "axios";
import { useCallback, useEffect, useRef, useState } from "react";

import {
  getChannel,
  getChannelMembers,
  getChannelMessages,
  getChannels,
  removeChannelMember,
  sendChannelMessage,
  updateChannelReadPosition,
} from "../api/chat";
import { getIssueUsers } from "../api/issue";
import ChannelBrowseModal from "../components/chat/ChannelBrowseModal";
import ChannelCreateModal from "../components/chat/ChannelCreateModal";
import ChannelHeader from "../components/chat/ChannelHeader";
import ChannelMemberPanel from "../components/chat/ChannelMemberPanel";
import ChannelSidebar from "../components/chat/ChannelSidebar";
import MessageComposer from "../components/chat/MessageComposer";
import MessageList from "../components/chat/MessageList";
import { useAuth } from "../hooks/useAuth";
import type {
  ChannelItem,
  ChannelMemberItem,
  MessageItem,
} from "../types/chat";
import type { IssueUserOption } from "../types/issue";
import { mergeUniqueMessages } from "../utils/chatMessages";

const MESSAGE_PAGE_LIMIT = 30;

function extractErrorMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === "string" && detail.trim().length > 0) {
      return detail;
    }
  }
  return fallback;
}

export default function ChatPage() {
  const { user } = useAuth();
  const currentUserId = user?.id ?? null;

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
  const [isLeavingChannel, setIsLeavingChannel] = useState(false);

  const [isMemberPanelOpen, setIsMemberPanelOpen] = useState(false);
  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);
  const [isBrowseModalOpen, setIsBrowseModalOpen] = useState(false);
  const [scrollToBottomTrigger, setScrollToBottomTrigger] = useState(0);

  // 채널 전환 시 이전 채널의 지연 응답이 현재 채널 상태를 덮어쓰지 않도록 epoch 관리
  const channelEpochRef = useRef(0);
  const activeChannelIdRef = useRef<number | null>(null);
  const lastSyncedReadMapRef = useRef<Map<number, number>>(new Map());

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
            ? { ...prev, last_read_message_id: result.last_read_message_id }
            : prev
        );
      } catch {
        // 읽음 위치 API 실패 시 채팅 화면 동작을 중단하지 않으며 재시도 가능하도록 롤백
        if (lastSyncedReadMapRef.current.get(channelId) === latestMessageId) {
          lastSyncedReadMapRef.current.set(channelId, prevSyncedId);
        }
      }
    },
    []
  );

  const loadJoinedChannels = useCallback(async (preferredId?: number | null) => {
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
    } catch (error) {
      setChannelsError(
        extractErrorMessage(error, "채널 목록을 불러오지 못했습니다.")
      );
    } finally {
      setIsLoadingChannels(false);
    }
  }, []);

  useEffect(() => {
    if (currentUserId === null) {
      return;
    }

    let cancelled = false;

    const init = async () => {
      try {
        const [joined, userList] = await Promise.all([
          getChannels({ joined_only: true, include_archived: true }),
          getIssueUsers(),
        ]);

        if (cancelled) {
          return;
        }

        for (const ch of joined) {
          if (ch.last_read_message_id !== null) {
            lastSyncedReadMapRef.current.set(ch.id, ch.last_read_message_id);
          }
        }

        setChannels(joined);
        setAllUsers(userList.filter((u) => u.is_active));
        setChannelsError("");
        setSelectedChannelId((prev) => {
          if (prev !== null && joined.some((c) => c.id === prev)) {
            return prev;
          }
          return joined.length > 0 ? joined[0].id : null;
        });
      } catch (error) {
        if (!cancelled) {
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
    };
  }, [currentUserId]);

  useEffect(() => {
    if (selectedChannelId === null) {
      channelEpochRef.current += 1;
      activeChannelIdRef.current = null;
      return;
    }

    channelEpochRef.current += 1;
    const epoch = channelEpochRef.current;
    const targetChannelId = selectedChannelId;
    activeChannelIdRef.current = targetChannelId;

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

        setSelectedChannel(detail);
        setChannels((prev) =>
          prev.map((c) => (c.id === detail.id ? detail : c))
        );
        setMembers(memberList);
        setMessages(mergeUniqueMessages([], messagePage.items));
        setNextCursor(messagePage.next_cursor);
        setHasMore(messagePage.has_more);
        setMessagesError("");
        setChannelActionError("");
        setLoadedChannelId(targetChannelId);
        setScrollToBottomTrigger((prev) => prev + 1);

        if (detail.last_read_message_id !== null) {
          const existing = lastSyncedReadMapRef.current.get(targetChannelId) ?? 0;
          if (detail.last_read_message_id > existing) {
            lastSyncedReadMapRef.current.set(
              targetChannelId,
              detail.last_read_message_id
            );
          }
        }

        if (messagePage.items.length > 0 && detail.is_member) {
          const latestMsg = messagePage.items[messagePage.items.length - 1];
          void syncReadPosition(targetChannelId, latestMsg.id, epoch);
        }
      } catch (error) {
        if (
          epoch !== channelEpochRef.current ||
          activeChannelIdRef.current !== targetChannelId
        ) {
          return;
        }
        setMessages([]);
        setMembers([]);
        setNextCursor(null);
        setHasMore(false);
        setMessagesError(
          extractErrorMessage(error, "채널 정보를 불러오지 못했습니다.")
        );
        setLoadedChannelId(targetChannelId);
      }
    };

    void loadBundle();
  }, [selectedChannelId, syncReadPosition]);

  const handleSelectChannel = (channelId: number) => {
    if (channelId === selectedChannelId) {
      return;
    }
    setSelectedChannelId(channelId);
  };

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

      setMessages((prev) => mergeUniqueMessages(prev, olderPage.items));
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

  const handleSendMessage = async (content: string) => {
    if (selectedChannelId === null) {
      return;
    }

    const epoch = channelEpochRef.current;
    const targetChannelId = selectedChannelId;

    try {
      const created = await sendChannelMessage(targetChannelId, { content });

      if (
        epoch !== channelEpochRef.current ||
        activeChannelIdRef.current !== targetChannelId
      ) {
        return;
      }

      setMessages((prev) => mergeUniqueMessages(prev, [created]));
      setScrollToBottomTrigger((prev) => prev + 1);
      void syncReadPosition(targetChannelId, created.id, epoch);
    } catch (error) {
      throw new Error(
        extractErrorMessage(error, "메시지 전송에 실패했습니다."),
        { cause: error }
      );
    }
  };

  const handleChannelCreated = async (created: ChannelItem) => {
    setIsCreateModalOpen(false);
    await loadJoinedChannels(created.id);
  };

  const handleJoinedFromBrowse = async (channelId: number) => {
    setIsBrowseModalOpen(false);
    await loadJoinedChannels(channelId);
  };

  const handleSelectFromBrowse = (channelId: number) => {
    setIsBrowseModalOpen(false);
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
      setIsMemberPanelOpen(false);
      setSelectedChannel(null);
      setMessages([]);
      setMembers([]);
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
    setIsMemberPanelOpen(false);
    setSelectedChannel(null);
    setMessages([]);
    setMembers([]);
    await loadJoinedChannels(undefined);
  };

  const isLoadingChannelData =
    selectedChannelId !== null && loadedChannelId !== selectedChannelId;
  const visibleMessages = isLoadingChannelData ? [] : messages;
  const visibleMembers = isLoadingChannelData ? [] : members;
  const visibleHasMore = isLoadingChannelData ? false : hasMore;
  const visibleMessagesError = isLoadingChannelData ? "" : messagesError;

  const activeChannel =
    selectedChannel && selectedChannel.id === selectedChannelId
      ? selectedChannel
      : channels.find((c) => c.id === selectedChannelId) ?? null;

  const composerDisabled =
    !activeChannel || activeChannel.is_archived || !activeChannel.is_member;
  const composerDisabledReason = activeChannel?.is_archived
    ? "보관된 채널은 읽기 전용입니다. 새 메시지를 작성할 수 없습니다."
    : !activeChannel?.is_member
      ? "채널 멤버만 메시지를 작성할 수 있습니다."
      : undefined;

  return (
    <div className="chat-page">
      <ChannelSidebar
        channels={channels}
        selectedChannelId={selectedChannelId}
        isLoading={isLoadingChannels}
        errorMessage={channelsError}
        onSelectChannel={handleSelectChannel}
        onOpenCreateModal={() => setIsCreateModalOpen(true)}
        onOpenBrowseModal={() => setIsBrowseModalOpen(true)}
      />

      <section className="chat-main-area" aria-label="채팅 대화 영역">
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
              onToggleMemberPanel={() =>
                setIsMemberPanelOpen((prev) => !prev)
              }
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
                  isLoading={isLoadingChannelData}
                  isLoadingOlder={isLoadingOlder}
                  hasMore={visibleHasMore}
                  errorMessage={visibleMessagesError}
                  scrollToBottomTrigger={scrollToBottomTrigger}
                  onLoadOlder={handleLoadOlderMessages}
                />

                <MessageComposer
                  key={activeChannel.id}
                  channelName={activeChannel.name}
                  disabled={composerDisabled}
                  disabledReason={composerDisabledReason}
                  onSend={handleSendMessage}
                />
              </div>

              {isMemberPanelOpen && currentUserId !== null && (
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
