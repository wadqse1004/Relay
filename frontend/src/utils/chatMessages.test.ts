import { describe, expect, it } from "vitest";

import type { MessageItem } from "../types/chat";
import {
  applyMessageDeleted,
  applyMessageUpdated,
  applyReactionUpdated,
  mergeRefreshedMessages,
  mergeUniqueMessages,
} from "./chatMessages";

function makeMsg(id: number, overrides: Partial<MessageItem> = {}): MessageItem {
  return {
    id,
    channel_id: 1,
    sender_id: 3,
    sender_name: "홍길동",
    sender_employee_no: "EMP0003",
    message_type: "TEXT",
    content: `메시지-${id}`,
    parent_message_id: null,
    is_edited: false,
    edited_at: null,
    is_deleted: false,
    deleted_at: null,
    created_at: `2026-12-26T10:00:0${id}.000Z`,
    updated_at: `2026-12-26T10:00:0${id}.000Z`,
    reply_count: 0,
    reactions: [],
    ...overrides,
  };
}

describe("chatMessages utilities", () => {
  it("prevents deleted messages from being resurrected by delayed edit events or stale snapshots", () => {
    const initial = [makeMsg(1, { content: "원본" })];
    const deleted = applyMessageDeleted(initial, {
      id: 1,
      channel_id: 1,
      parent_message_id: null,
      is_deleted: true,
      deleted_at: "2026-12-26T10:05:00.000Z",
      updated_at: "2026-12-26T10:05:00.000Z",
      parent_reply_count: null,
    });
    expect(deleted[0].is_deleted).toBe(true);
    expect(deleted[0].content).toBe("");
    expect(deleted[0].reactions).toEqual([]);

    // Delayed edit event arrives after delete -> MUST NOT resurrect
    const afterLateEdit = applyMessageUpdated(deleted, {
      id: 1,
      channel_id: 1,
      parent_message_id: null,
      content: "지연된 수정 본문",
      is_edited: true,
      edited_at: "2026-12-26T10:06:00.000Z",
      updated_at: "2026-12-26T10:06:00.000Z",
    });
    expect(afterLateEdit[0].is_deleted).toBe(true);
    expect(afterLateEdit[0].content).toBe("");

    // Stale REST merge also never resurrects deleted message
    const afterStaleMerge = mergeUniqueMessages(deleted, [
      makeMsg(1, { content: "오래된 스냅샷", updated_at: "2026-12-26T10:04:00.000Z" }),
    ]);
    expect(afterStaleMerge[0].is_deleted).toBe(true);
    expect(afterStaleMerge[0].content).toBe("");
  });

  it("ignores out-of-order older edit events based on updated_at", () => {
    const initial = [
      makeMsg(1, {
        content: "최신 수정본",
        is_edited: true,
        edited_at: "2026-12-26T10:10:00.000Z",
        updated_at: "2026-12-26T10:10:00.000Z",
      }),
    ];

    const afterOlderEdit = applyMessageUpdated(initial, {
      id: 1,
      channel_id: 1,
      parent_message_id: null,
      content: "이전 수정본",
      is_edited: true,
      edited_at: "2026-12-26T10:05:00.000Z",
      updated_at: "2026-12-26T10:05:00.000Z",
    });
    expect(afterOlderEdit[0].content).toBe("최신 수정본");
  });

  it("merges user-neutral reaction events while preserving local reacted_by_me and blocking out-of-order events", () => {
    const tsMap = new Map<number, number>();
    const initial = [
      makeMsg(1, {
        reactions: [{ emoji: "👍", count: 1, reacted_by_me: true }],
      }),
    ];

    // Another user (actor_id=2) adds 👍 -> count becomes 2 while currentUser(3) keeps reacted_by_me=true
    const afterOther = applyReactionUpdated(
      initial,
      {
        channel_id: 1,
        message_id: 1,
        parent_message_id: null,
        actor_id: 2,
        emoji: "👍",
        action: "ADDED",
        reactions: [
          { emoji: "👍", count: 2 },
          { emoji: "❤️", count: 1 },
        ],
        updated_at: "2026-12-26T10:10:00.000Z",
      },
      3,
      tsMap
    );
    expect(afterOther[0].reactions).toEqual([
      { emoji: "👍", count: 2, reacted_by_me: true },
      { emoji: "❤️", count: 1, reacted_by_me: false },
    ]);

    // Older out-of-order reaction event is ignored
    const afterStale = applyReactionUpdated(
      afterOther,
      {
        channel_id: 1,
        message_id: 1,
        parent_message_id: null,
        actor_id: 2,
        emoji: "👍",
        action: "REMOVED",
        reactions: [{ emoji: "👍", count: 1 }],
        updated_at: "2026-12-26T10:09:00.000Z",
      },
      3,
      tsMap
    );
    expect(afterStale[0].reactions).toEqual(afterOther[0].reactions);

    // Same user (actor_id=3) removes 👍 in another tab -> reacted_by_me updates to false
    const afterOwnOtherTab = applyReactionUpdated(
      afterOther,
      {
        channel_id: 1,
        message_id: 1,
        parent_message_id: null,
        actor_id: 3,
        emoji: "👍",
        action: "REMOVED",
        reactions: [
          { emoji: "👍", count: 1 },
          { emoji: "❤️", count: 1 },
        ],
        updated_at: "2026-12-26T10:11:00.000Z",
      },
      3,
      tsMap
    );
    expect(afterOwnOtherTab[0].reactions).toEqual([
      { emoji: "👍", count: 1, reacted_by_me: false },
      { emoji: "❤️", count: 1, reacted_by_me: false },
    ]);
  });

  it("refreshes loaded messages on reconnect without dropping unrefreshed older pages", () => {
    const existing = [
      makeMsg(1, { content: "이전 페이지 메시지" }),
      makeMsg(2, { content: "수정 전" }),
      makeMsg(3, { content: "삭제 전" }),
    ];

    const refreshed = mergeRefreshedMessages(existing, [
      makeMsg(2, { content: "수정 후", is_edited: true, reply_count: 2 }),
      makeMsg(3, { content: "", is_deleted: true, deleted_at: "2026-12-26T10:20:00.000Z" }),
    ]);

    expect(refreshed).toHaveLength(3);
    expect(refreshed[0].content).toBe("이전 페이지 메시지");
    expect(refreshed[1].content).toBe("수정 후");
    expect(refreshed[1].reply_count).toBe(2);
    expect(refreshed[2].is_deleted).toBe(true);
    expect(refreshed[2].content).toBe("");
  });
});
