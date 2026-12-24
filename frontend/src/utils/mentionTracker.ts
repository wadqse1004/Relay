import type { MentionInput, MentionTargetItem } from "../types/mention";

export type TrackedMention = {
  id: string;
  start: number;
  end: number;
  tokenText: string;
  target: MentionTargetItem;
};

let mentionSeq = 0;

function isMentionBoundaryBefore(text: string, index: number): boolean {
  if (index <= 0) {
    return true;
  }
  return /\s/.test(text[index - 1]);
}

function isMentionBoundaryAfter(text: string, index: number): boolean {
  if (index >= text.length) {
    return true;
  }
  return /[\s.,!?:;)\]]/.test(text[index]);
}

function isValidMentionSpan(text: string, mention: TrackedMention): boolean {
  if (mention.start < 0 || mention.end > text.length) {
    return false;
  }

  if (text.slice(mention.start, mention.end) !== mention.tokenText) {
    return false;
  }

  return (
    isMentionBoundaryBefore(text, mention.start) &&
    isMentionBoundaryAfter(text, mention.end)
  );
}

/**
 * 본문 편집 전후의 최소 변경 구간을 계산하여
 * 변경/삭제된 멘션은 제거하고 뒤쪽 멘션의 위치(start/end)를 안전하게 보정한다.
 */
export function reconcileTrackedMentions(
  prevText: string,
  nextText: string,
  prevMentions: TrackedMention[]
): TrackedMention[] {
  if (prevMentions.length === 0) {
    return [];
  }

  if (prevText === nextText) {
    return prevMentions.filter((item) => isValidMentionSpan(nextText, item));
  }

  let prefixLen = 0;
  const minLen = Math.min(prevText.length, nextText.length);
  while (
    prefixLen < minLen &&
    prevText[prefixLen] === nextText[prefixLen]
  ) {
    prefixLen += 1;
  }

  let prevSuffix = prevText.length;
  let nextSuffix = nextText.length;
  while (
    prevSuffix > prefixLen &&
    nextSuffix > prefixLen &&
    prevText[prevSuffix - 1] === nextText[nextSuffix - 1]
  ) {
    prevSuffix -= 1;
    nextSuffix -= 1;
  }

  const editStart = prefixLen;
  const editEnd = prevSuffix;
  const delta = nextText.length - prevText.length;

  const updated: TrackedMention[] = [];

  for (const mention of prevMentions) {
    if (mention.end <= editStart) {
      // 변경 구간 앞쪽 멘션 (단, 끝 경계가 깨지지 않았는지 검증)
      if (isValidMentionSpan(nextText, mention)) {
        updated.push(mention);
      }
      continue;
    }

    if (mention.start >= editEnd) {
      // 변경 구간 뒤쪽 멘션 -> 위치 보정 후 경계 및 문자열 일치 검증
      const shifted: TrackedMention = {
        ...mention,
        start: mention.start + delta,
        end: mention.end + delta,
      };
      if (isValidMentionSpan(nextText, shifted)) {
        updated.push(shifted);
      }
      continue;
    }

    // 변경 구간과 겹치는 멘션은 편집/삭제된 것으로 간주하여 제거
  }

  return updated;
}

export function insertTrackedMention(
  prevText: string,
  prevMentions: TrackedMention[],
  triggerStart: number,
  triggerEnd: number,
  target: MentionTargetItem
): {
  nextText: string;
  nextMentions: TrackedMention[];
  nextCursorPos: number;
} {
  const tokenText = `@${target.label}`;
  const inserted = `${tokenText} `;
  const before = prevText.slice(0, triggerStart);
  const after = prevText.slice(triggerEnd);
  const nextText = `${before}${inserted}${after}`;
  const nextCursorPos = before.length + inserted.length;

  const delta = inserted.length - (triggerEnd - triggerStart);
  const keptMentions: TrackedMention[] = [];

  for (const mention of prevMentions) {
    if (mention.end <= triggerStart) {
      if (isValidMentionSpan(nextText, mention)) {
        keptMentions.push(mention);
      }
    } else if (mention.start >= triggerEnd) {
      const shifted: TrackedMention = {
        ...mention,
        start: mention.start + delta,
        end: mention.end + delta,
      };
      if (isValidMentionSpan(nextText, shifted)) {
        keptMentions.push(shifted);
      }
    }
  }

  mentionSeq += 1;
  const added: TrackedMention = {
    id: `mention-${mentionSeq}`,
    start: triggerStart,
    end: triggerStart + tokenText.length,
    tokenText,
    target,
  };

  const nextMentions = [...keptMentions, added].sort(
    (a, b) => a.start - b.start
  );

  return {
    nextText,
    nextMentions,
    nextCursorPos,
  };
}

export function extractUniqueMentionInputs(
  mentions: TrackedMention[]
): MentionInput[] {
  const seen = new Set<string>();
  const result: MentionInput[] = [];

  for (const mention of mentions) {
    const key = `${mention.target.target_type}:${mention.target.target_id ?? "ALL"}`;
    if (!seen.has(key)) {
      seen.add(key);
      result.push({
        target_type: mention.target.target_type,
        target_id: mention.target.target_id,
      });
    }
  }

  return result;
}
