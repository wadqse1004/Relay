import axios from "axios";
import { useCallback, useRef, useState } from "react";

import {
  createThreadReply,
  getChannelMessages,
  getThreadReplies,
} from "../api/chat";
import type {
  ChatMessageDeletedEvent,
  ChatMessageUpdatedEvent,
  ChatReactionUpdatedEvent,
  ChatThreadReplyNewEvent,
  MessageItem,
  MessageReactionSummary,
} from "../types/chat";
import type { MentionInput } from "../types/mention";
import {
  applyDirectReactionResult,
  applyMessageDeleted,
  applyMessageUpdated,
  applyReactionUpdated,
  mergeRefreshedMessages,
  mergeUniqueMessages,
} from "../utils/chatMessages";

const THREAD_PAGE_LIMIT = 30;

function extractErrorMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === "string" && detail.trim().length > 0) {
      return detail;
    }
  }
  return fallback;
}

export function useChatThread() {
  const [activeThreadParent, setActiveThreadParent] =
    useState<MessageItem | null>(null);
  const [replies, setReplies] = useState<MessageItem[]>([]);
  const [nextCursor, setNextCursor] = useState<number | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [isLoadingOlder, setIsLoadingOlder] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");

  const threadEpochRef = useRef(0);
  const activeChannelIdRef = useRef<number | null>(null);
  const activeParentIdRef = useRef<number | null>(null);
  const repliesRef = useRef<MessageItem[]>([]);

  const resetThread = useCallback(() => {
    threadEpochRef.current += 1;
    activeChannelIdRef.current = null;
    activeParentIdRef.current = null;
    repliesRef.current = [];
    setActiveThreadParent(null);
    setReplies([]);
    setNextCursor(null);
    setHasMore(false);
    setIsLoading(false);
    setIsLoadingOlder(false);
    setErrorMessage("");
  }, []);

  const openThread = useCallback(
    async (
      channelId: number,
      parentMessage: MessageItem,
      onParentSynced?: (parent: MessageItem) => void
    ) => {
      threadEpochRef.current += 1;
      const epoch = threadEpochRef.current;
      activeChannelIdRef.current = channelId;
      activeParentIdRef.current = parentMessage.id;
      repliesRef.current = [];

      setActiveThreadParent(parentMessage);
      setReplies([]);
      setNextCursor(null);
      setHasMore(false);
      setIsLoading(true);
      setErrorMessage("");

      try {
        const res = await getThreadReplies(channelId, parentMessage.id, {
          limit: THREAD_PAGE_LIMIT,
        });
        if (
          epoch !== threadEpochRef.current ||
          activeChannelIdRef.current !== channelId ||
          activeParentIdRef.current !== parentMessage.id
        ) {
          return;
        }
        const merged = mergeUniqueMessages([], res.items);
        repliesRef.current = merged;
        setActiveThreadParent(res.parent_message);
        setReplies(merged);
        setNextCursor(res.next_cursor);
        setHasMore(res.has_more);
        onParentSynced?.(res.parent_message);
      } catch (error) {
        if (epoch !== threadEpochRef.current) {
          return;
        }
        setErrorMessage(
          extractErrorMessage(error, "스레드 답글을 불러오지 못했습니다.")
        );
      } finally {
        if (epoch === threadEpochRef.current) {
          setIsLoading(false);
        }
      }
    },
    []
  );

  const loadOlderReplies = useCallback(async () => {
    const channelId = activeChannelIdRef.current;
    const parentId = activeParentIdRef.current;
    if (
      channelId === null ||
      parentId === null ||
      nextCursor === null ||
      !hasMore ||
      isLoadingOlder
    ) {
      return;
    }

    const epoch = threadEpochRef.current;
    setIsLoadingOlder(true);
    setErrorMessage("");

    try {
      const older = await getThreadReplies(channelId, parentId, {
        limit: THREAD_PAGE_LIMIT,
        before_id: nextCursor,
      });
      if (
        epoch !== threadEpochRef.current ||
        activeChannelIdRef.current !== channelId ||
        activeParentIdRef.current !== parentId
      ) {
        return;
      }

      setActiveThreadParent(older.parent_message);
      setReplies((prev) => {
        const next = mergeUniqueMessages(prev, older.items);
        repliesRef.current = next;
        return next;
      });
      setNextCursor(older.next_cursor);
      setHasMore(older.has_more);
    } catch (error) {
      if (epoch === threadEpochRef.current) {
        setErrorMessage(
          extractErrorMessage(error, "이전 답글을 불러오지 못했습니다.")
        );
      }
    } finally {
      if (epoch === threadEpochRef.current) {
        setIsLoadingOlder(false);
      }
    }
  }, [hasMore, isLoadingOlder, nextCursor]);

  const sendReply = useCallback(
    async (
      content: string,
      mentions?: MentionInput[],
      onReplyCreated?: (parentMessageId: number, created: MessageItem) => void
    ) => {
      const channelId = activeChannelIdRef.current;
      const parentId = activeParentIdRef.current;
      if (channelId === null || parentId === null) {
        return;
      }
      const epoch = threadEpochRef.current;

      try {
        const created = await createThreadReply(channelId, parentId, {
          content,
          ...(mentions && mentions.length > 0 ? { mentions } : {}),
        });
        if (
          epoch !== threadEpochRef.current ||
          activeChannelIdRef.current !== channelId ||
          activeParentIdRef.current !== parentId
        ) {
          return;
        }
        setReplies((prev) => {
          const next = mergeUniqueMessages(prev, [created]);
          repliesRef.current = next;
          return next;
        });
        setActiveThreadParent((prev) =>
          prev && prev.id === parentId
            ? {
                ...prev,
                reply_count:
                  created.parent_reply_count ??
                  Math.max(
                    prev.reply_count ?? 0,
                    repliesRef.current.filter((r) => !r.is_deleted).length
                  ),
              }
            : prev
        );
        onReplyCreated?.(parentId, created);
      } catch (error) {
        throw new Error(
          extractErrorMessage(error, "답글 전송에 실패했습니다."),
          { cause: error }
        );
      }
    },
    []
  );

  const syncOpenThreadOnReconnect = useCallback(
    async (
      channelId: number,
      onParentSynced?: (parent: MessageItem) => void
    ) => {
      const parentId = activeParentIdRef.current;
      if (
        parentId === null ||
        activeChannelIdRef.current !== channelId
      ) {
        return;
      }
      const epoch = threadEpochRef.current;

      try {
        const latestPage = await getThreadReplies(channelId, parentId, {
          limit: THREAD_PAGE_LIMIT,
        });
        if (
          epoch !== threadEpochRef.current ||
          activeChannelIdRef.current !== channelId ||
          activeParentIdRef.current !== parentId
        ) {
          return;
        }

        setActiveThreadParent(latestPage.parent_message);
        onParentSynced?.(latestPage.parent_message);

        // 기존에 로드된 이전 페이지 답글이 있다면 해당 ID들도 최신 상태로 동기화
        const existingIds = repliesRef.current.map((r) => r.id);
        let refreshedOlder: MessageItem[] = [];
        if (existingIds.length > 0) {
          const syncRes = await getChannelMessages(channelId, {
            ids: existingIds,
          });
          if (
            epoch !== threadEpochRef.current ||
            activeChannelIdRef.current !== channelId ||
            activeParentIdRef.current !== parentId
          ) {
            return;
          }
          refreshedOlder = syncRes.items;
        }

        setReplies((prev) => {
          const updatedPrev = mergeRefreshedMessages(prev, refreshedOlder);
          const merged = mergeUniqueMessages(updatedPrev, latestPage.items);
          repliesRef.current = merged;
          return merged;
        });
      } catch {
        // 재연결 복구 일시 실패 시 기존 스레드 UI 유지
      }
    },
    []
  );

  const handleIncomingThreadReply = useCallback(
    (event: ChatThreadReplyNewEvent) => {
      if (
        activeChannelIdRef.current !== event.channel_id ||
        activeParentIdRef.current !== event.parent_message_id
      ) {
        return;
      }
      setActiveThreadParent((prev) =>
        prev && prev.id === event.parent_message_id
          ? { ...prev, reply_count: event.reply_count }
          : prev
      );
      setReplies((prev) => {
        const next = mergeUniqueMessages(prev, [event.reply]);
        repliesRef.current = next;
        return next;
      });
    },
    []
  );

  const handleThreadMessageUpdated = useCallback(
    (event: ChatMessageUpdatedEvent) => {
      if (activeChannelIdRef.current !== event.channel_id) {
        return;
      }
      setActiveThreadParent((prev) =>
        prev && prev.id === event.id
          ? applyMessageUpdated([prev], event)[0]
          : prev
      );
      setReplies((prev) => {
        const next = applyMessageUpdated(prev, event);
        repliesRef.current = next;
        return next;
      });
    },
    []
  );

  const handleThreadMessageDeleted = useCallback(
    (event: ChatMessageDeletedEvent) => {
      if (activeChannelIdRef.current !== event.channel_id) {
        return;
      }
      setActiveThreadParent((prev) => {
        if (!prev) {
          return prev;
        }
        if (prev.id === event.id) {
          return applyMessageDeleted([prev], event)[0];
        }
        if (
          event.parent_message_id === prev.id &&
          event.parent_reply_count !== null &&
          event.parent_reply_count !== undefined
        ) {
          return { ...prev, reply_count: event.parent_reply_count };
        }
        return prev;
      });
      setReplies((prev) => {
        const next = applyMessageDeleted(prev, event);
        repliesRef.current = next;
        return next;
      });
    },
    []
  );

  const handleThreadReactionUpdated = useCallback(
    (
      event: ChatReactionUpdatedEvent,
      currentUserId: number | null,
      lastReactionTimestampMap?: Map<number, number>
    ) => {
      if (activeChannelIdRef.current !== event.channel_id) {
        return;
      }
      setActiveThreadParent((prev) =>
        prev && prev.id === event.message_id
          ? applyReactionUpdated(
              [prev],
              event,
              currentUserId,
              lastReactionTimestampMap
            )[0]
          : prev
      );
      setReplies((prev) => {
        const next = applyReactionUpdated(
          prev,
          event,
          currentUserId,
          lastReactionTimestampMap
        );
        repliesRef.current = next;
        return next;
      });
    },
    []
  );

  const applyDirectMessageMutation = useCallback((updated: MessageItem) => {
    setActiveThreadParent((prev) => {
      if (!prev) {
        return prev;
      }
      if (prev.id === updated.id) {
        return { ...prev, ...updated };
      }
      if (
        updated.parent_message_id === prev.id &&
        updated.parent_reply_count !== null &&
        updated.parent_reply_count !== undefined
      ) {
        return { ...prev, reply_count: updated.parent_reply_count };
      }
      return prev;
    });
    setReplies((prev) => {
      const next = prev.map((r) => (r.id === updated.id ? updated : r));
      repliesRef.current = next;
      return next;
    });
  }, []);

  const applyDirectReactions = useCallback(
    (messageId: number, reactions: MessageReactionSummary[]) => {
      setActiveThreadParent((prev) =>
        prev && prev.id === messageId
          ? applyDirectReactionResult([prev], messageId, reactions)[0]
          : prev
      );
      setReplies((prev) => {
        const next = applyDirectReactionResult(prev, messageId, reactions);
        repliesRef.current = next;
        return next;
      });
    },
    []
  );

  return {
    activeThreadParent,
    replies,
    hasMore,
    isLoading,
    isLoadingOlder,
    errorMessage,
    openThread,
    closeThread: resetThread,
    loadOlderReplies,
    sendReply,
    syncOpenThreadOnReconnect,
    handleIncomingThreadReply,
    handleThreadMessageUpdated,
    handleThreadMessageDeleted,
    handleThreadReactionUpdated,
    applyDirectMessageMutation,
    applyDirectReactions,
  };
}
