import type {
  ChatMessageDeletedEvent,
  ChatMessageUpdatedEvent,
  ChatReactionUpdatedEvent,
  MessageItem,
  MessageReactionSummary,
} from "../types/chat";

export const DEFAULT_REACTION_EMOJIS = [
  "👍",
  "❤️",
  "😂",
  "🎉",
  "😮",
  "😢",
  "👀",
  "✅",
] as const;

function parseTimestamp(value: string | null | undefined): number {
  if (!value) {
    return 0;
  }
  const ts = new Date(value).getTime();
  return Number.isNaN(ts) ? 0 : ts;
}

function normalizeMessage(item: MessageItem): MessageItem {
  if (item.is_deleted) {
    return {
      ...item,
      content: "",
      is_edited: false,
      edited_at: null,
      reactions: [],
      reply_count: item.reply_count ?? 0,
    };
  }
  return {
    ...item,
    reply_count: item.reply_count ?? 0,
    reactions: item.reactions ?? [],
  };
}

function chooseFresherMessage(
  prev: MessageItem,
  incoming: MessageItem
): MessageItem {
  const normPrev = normalizeMessage(prev);
  const normIncoming = normalizeMessage(incoming);

  // 삭제 상태는 단방향: 지연된 수정/조회 스냅샷으로 삭제 메시지가 복원되지 않도록 방어
  if (normPrev.is_deleted && !normIncoming.is_deleted) {
    return {
      ...normPrev,
      reply_count:
        normIncoming.reply_count !== undefined
          ? normIncoming.reply_count
          : normPrev.reply_count,
    };
  }
  if (!normPrev.is_deleted && normIncoming.is_deleted) {
    return normIncoming;
  }

  const prevUpdated = parseTimestamp(normPrev.updated_at);
  const incUpdated = parseTimestamp(normIncoming.updated_at);
  if (incUpdated < prevUpdated) {
    return normPrev;
  }

  // 공용 소켓 이벤트는 reactions=[]로 올 수 있으므로, 로컬에 이미 알고 있는 최신 reactions가 있고
  // 동일 타임스탬프일 때는 기존 reactions/reply_count를 보존한다.
  if (incUpdated === prevUpdated) {
    return {
      ...normIncoming,
      reactions:
        (normIncoming.reactions?.length ?? 0) > 0
          ? normIncoming.reactions
          : normPrev.reactions,
      reply_count: Math.max(
        normPrev.reply_count ?? 0,
        normIncoming.reply_count ?? 0
      ),
    };
  }

  return normIncoming;
}

export function mergeUniqueMessages(
  existing: MessageItem[],
  incoming: MessageItem[]
): MessageItem[] {
  const byId = new Map<number, MessageItem>();

  for (const item of existing) {
    byId.set(item.id, normalizeMessage(item));
  }

  for (const item of incoming) {
    const prev = byId.get(item.id);
    if (prev) {
      byId.set(item.id, chooseFresherMessage(prev, item));
    } else {
      byId.set(item.id, normalizeMessage(item));
    }
  }

  return Array.from(byId.values()).sort((a, b) => {
    const timeDiff =
      new Date(a.created_at).getTime() - new Date(b.created_at).getTime();
    if (!Number.isNaN(timeDiff) && timeDiff !== 0) {
      return timeDiff;
    }
    return a.id - b.id;
  });
}

export function mergeRefreshedMessages(
  existing: MessageItem[],
  refreshed: MessageItem[]
): MessageItem[] {
  if (refreshed.length === 0) {
    return existing;
  }
  const refreshedMap = new Map<number, MessageItem>();
  for (const item of refreshed) {
    refreshedMap.set(item.id, normalizeMessage(item));
  }

  return existing.map((item) => {
    const fresh = refreshedMap.get(item.id);
    if (!fresh) {
      return item;
    }
    // REST 재동기화는 서버 DB 기준 최신 상태이므로 삭제·수정·리액션·reply_count를 그대로 반영하되,
    // 이미 로컬이 삭제 완료 상태인데 더 오래된 스냅샷이 온 경우만 방어한다.
    if (item.is_deleted && !fresh.is_deleted) {
      return {
        ...normalizeMessage(item),
        reply_count: fresh.reply_count ?? item.reply_count ?? 0,
      };
    }
    return fresh;
  });
}

export function applyMessageUpdated(
  messages: MessageItem[],
  event: ChatMessageUpdatedEvent
): MessageItem[] {
  let changed = false;
  const next = messages.map((msg) => {
    if (msg.id !== event.id) {
      return msg;
    }
    // 삭제된 메시지는 지연된 수정 이벤트로 복원 금지
    if (msg.is_deleted) {
      return msg;
    }
    // 역순 도착한 과거 수정 이벤트 무시
    if (parseTimestamp(event.updated_at) < parseTimestamp(msg.updated_at)) {
      return msg;
    }
    changed = true;
    return {
      ...msg,
      content: event.content,
      is_edited: event.is_edited,
      edited_at: event.edited_at,
      updated_at: event.updated_at,
    };
  });
  return changed ? next : messages;
}

export function applyMessageDeleted(
  messages: MessageItem[],
  event: ChatMessageDeletedEvent
): MessageItem[] {
  let changed = false;
  const next = messages.map((msg) => {
    if (msg.id === event.id) {
      changed = true;
      return {
        ...msg,
        content: "",
        is_edited: false,
        edited_at: null,
        is_deleted: true,
        deleted_at: event.deleted_at,
        updated_at: event.updated_at,
        reactions: [],
      };
    }
    if (
      event.parent_message_id !== null &&
      msg.id === event.parent_message_id &&
      event.parent_reply_count !== null &&
      event.parent_reply_count !== undefined
    ) {
      changed = true;
      return {
        ...msg,
        reply_count: event.parent_reply_count,
      };
    }
    return msg;
  });
  return changed ? next : messages;
}

export function applyThreadReplyCount(
  messages: MessageItem[],
  parentMessageId: number,
  replyCount: number
): MessageItem[] {
  let changed = false;
  const next = messages.map((msg) => {
    if (msg.id !== parentMessageId) {
      return msg;
    }
    if ((msg.reply_count ?? 0) === replyCount) {
      return msg;
    }
    changed = true;
    return {
      ...msg,
      reply_count: replyCount,
    };
  });
  return changed ? next : messages;
}

export function applyReactionUpdated(
  messages: MessageItem[],
  event: ChatReactionUpdatedEvent,
  currentUserId: number | null,
  lastReactionTimestampMap?: Map<number, number>
): MessageItem[] {
  const eventTs = parseTimestamp(event.updated_at);
  if (lastReactionTimestampMap && eventTs > 0) {
    const prevTs = lastReactionTimestampMap.get(event.message_id) ?? 0;
    if (eventTs < prevTs) {
      return messages;
    }
    lastReactionTimestampMap.set(event.message_id, eventTs);
  }

  let changed = false;
  const next = messages.map((msg) => {
    if (msg.id !== event.message_id || msg.is_deleted) {
      return msg;
    }
    const prevByEmoji = new Map<string, boolean>();
    for (const r of msg.reactions ?? []) {
      prevByEmoji.set(r.emoji, r.reacted_by_me);
    }

    const updatedReactions: MessageReactionSummary[] = event.reactions.map(
      (item) => {
        let reactedByMe = prevByEmoji.get(item.emoji) ?? false;
        if (currentUserId !== null && event.actor_id === currentUserId) {
          if (item.emoji === event.emoji) {
            reactedByMe = event.action === "ADDED";
          }
        }
        return {
          emoji: item.emoji,
          count: item.count,
          reacted_by_me: reactedByMe,
        };
      }
    );

    changed = true;
    return {
      ...msg,
      reactions: updatedReactions,
    };
  });
  return changed ? next : messages;
}

export function applyDirectReactionResult(
  messages: MessageItem[],
  messageId: number,
  reactions: MessageReactionSummary[]
): MessageItem[] {
  let changed = false;
  const next = messages.map((msg) => {
    if (msg.id !== messageId || msg.is_deleted) {
      return msg;
    }
    changed = true;
    return {
      ...msg,
      reactions,
    };
  });
  return changed ? next : messages;
}

export function formatMessageDateKey(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value.slice(0, 10);
  }
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function formatMessageDateLabel(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return `${date.getFullYear()}년 ${date.getMonth() + 1}월 ${date.getDate()}일`;
}

export function formatMessageTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  const hours = String(date.getHours()).padStart(2, "0");
  const minutes = String(date.getMinutes()).padStart(2, "0");
  return `${hours}:${minutes}`;
}
