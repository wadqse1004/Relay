import { describe, expect, it } from "vitest";

import type { MentionTargetItem } from "../types/mention";
import {
  extractUniqueMentionInputs,
  insertTrackedMention,
  reconcileTrackedMentions,
} from "./mentionTracker";

const DEV_EMR: MentionTargetItem = {
  target_type: "USER",
  target_id: 2,
  label: "김개발",
  department_name: "EMR팀",
};

const DEV_PLATFORM: MentionTargetItem = {
  target_type: "USER",
  target_id: 99,
  label: "김개발",
  department_name: "플랫폼팀",
};

const DEPT_EMR: MentionTargetItem = {
  target_type: "DEPARTMENT",
  target_id: 3,
  label: "EMR팀",
  department_name: null,
};

const ALL_TARGET: MentionTargetItem = {
  target_type: "ALL",
  target_id: null,
  label: "all",
  department_name: null,
};

describe("mentionTracker", () => {
  it("inserts multiple mentions and shifts positions when editing before them", () => {
    const first = insertTrackedMention("@", [], 0, 1, DEV_EMR);
    expect(first.nextText).toBe("@김개발 ");
    expect(first.nextMentions).toHaveLength(1);

    const textWithSecondTrigger = `${first.nextText}@`;
    const second = insertTrackedMention(
      textWithSecondTrigger,
      first.nextMentions,
      textWithSecondTrigger.length - 1,
      textWithSecondTrigger.length,
      DEPT_EMR
    );
    expect(second.nextText).toBe("@김개발 @EMR팀 ");
    expect(second.nextMentions).toHaveLength(2);

    // Step 1: Prepend text before both mentions -> both spans shift cleanly
    const prepended = `안녕하세요 ${second.nextText}`;
    const afterPrepend = reconcileTrackedMentions(
      second.nextText,
      prepended,
      second.nextMentions
    );
    expect(afterPrepend).toHaveLength(2);
    expect(prepended.slice(afterPrepend[0].start, afterPrepend[0].end)).toBe(
      "@김개발"
    );
    expect(prepended.slice(afterPrepend[1].start, afterPrepend[1].end)).toBe(
      "@EMR팀"
    );

    // Step 2: Append text after both mentions -> both spans remain intact
    const appended = `${prepended}확인 부탁합니다`;
    const reconciled = reconcileTrackedMentions(
      prepended,
      appended,
      afterPrepend
    );
    expect(reconciled).toHaveLength(2);
    expect(appended.slice(reconciled[0].start, reconciled[0].end)).toBe("@김개발");
    expect(appended.slice(reconciled[1].start, reconciled[1].end)).toBe("@EMR팀");
  });

  it("drops a mention when edited or when trailing boundary is broken", () => {
    const inserted = insertTrackedMention("@", [], 0, 1, ALL_TARGET);
    expect(inserted.nextText).toBe("@all ");

    // Mutate "@all " -> "@all_test " (boundary broken!)
    const broken = reconcileTrackedMentions(
      inserted.nextText,
      "@all_test ",
      inserted.nextMentions
    );
    expect(broken).toHaveLength(0);

    // Mutate "@김개발 " -> "@김개 "
    const userInsert = insertTrackedMention("@", [], 0, 1, DEV_EMR);
    const edited = reconcileTrackedMentions(
      userInsert.nextText,
      "@김개 ",
      userInsert.nextMentions
    );
    expect(edited).toHaveLength(0);
  });

  it("distinguishes same-name users and removes only the deleted occurrence", () => {
    const first = insertTrackedMention("@", [], 0, 1, DEV_EMR);
    const withSecondTrigger = `${first.nextText}@`;
    const second = insertTrackedMention(
      withSecondTrigger,
      first.nextMentions,
      withSecondTrigger.length - 1,
      withSecondTrigger.length,
      DEV_PLATFORM
    );

    expect(second.nextText).toBe("@김개발 @김개발 ");
    expect(second.nextMentions.map((m) => m.target.target_id)).toEqual([2, 99]);

    // Delete the second "@김개발" while keeping the first intact
    const afterDeleteSecond = "@김개발 확인";
    const remaining = reconcileTrackedMentions(
      second.nextText,
      afterDeleteSecond,
      second.nextMentions
    );
    expect(remaining).toHaveLength(1);
    expect(remaining[0].target.target_id).toBe(2);
    expect(remaining[0].target.department_name).toBe("EMR팀");
  });

  it("deduplicates repeated mentions when building API payload", () => {
    const first = insertTrackedMention("@", [], 0, 1, DEV_EMR);
    const withDupTrigger = `${first.nextText}@`;
    const second = insertTrackedMention(
      withDupTrigger,
      first.nextMentions,
      withDupTrigger.length - 1,
      withDupTrigger.length,
      DEV_EMR
    );

    const payload = extractUniqueMentionInputs(second.nextMentions);
    expect(payload).toEqual([{ target_type: "USER", target_id: 2 }]);
  });
});
