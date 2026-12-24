import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import MessageComposer from "./MessageComposer";

describe("MessageComposer", () => {
  afterEach(() => {
    cleanup();
  });

  it("sends message on Enter, ignores Shift+Enter, and clears input on success", async () => {
    const onSend = vi.fn().mockResolvedValue(undefined);
    render(
      <MessageComposer
        channelName="개발팀"
        disabled={false}
        onSend={onSend}
      />
    );

    const textarea = screen.getByLabelText("메시지 입력") as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "첫 번째 줄" } });

    // Shift+Enter should NOT submit
    fireEvent.keyDown(textarea, { key: "Enter", shiftKey: true });
    expect(onSend).not.toHaveBeenCalled();

    // Plain Enter submits and clears textarea
    fireEvent.keyDown(textarea, { key: "Enter", shiftKey: false });
    await waitFor(() => {
      expect(onSend).toHaveBeenCalledWith("첫 번째 줄");
      expect(textarea.value).toBe("");
    });
  });

  it("does not submit while Korean IME composition is active", async () => {
    const onSend = vi.fn().mockResolvedValue(undefined);
    render(
      <MessageComposer
        channelName="개발팀"
        disabled={false}
        onSend={onSend}
      />
    );

    const textarea = screen.getByLabelText("메시지 입력") as HTMLTextAreaElement;
    fireEvent.compositionStart(textarea);
    fireEvent.change(textarea, { target: { value: "한글조합중" } });
    fireEvent.keyDown(textarea, { key: "Enter" });

    expect(onSend).not.toHaveBeenCalled();

    fireEvent.compositionEnd(textarea);
    fireEvent.keyDown(textarea, { key: "Enter" });

    await waitFor(() => {
      expect(onSend).toHaveBeenCalledTimes(1);
      expect(onSend).toHaveBeenCalledWith("한글조합중");
    });
  });

  it("blocks blank messages and messages over 4000 characters", () => {
    const onSend = vi.fn().mockResolvedValue(undefined);
    render(
      <MessageComposer
        channelName="개발팀"
        disabled={false}
        onSend={onSend}
      />
    );

    const textarea = screen.getByLabelText("메시지 입력") as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "   \n\t " } });
    fireEvent.keyDown(textarea, { key: "Enter" });

    expect(onSend).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toContain("메시지 내용을 입력");

    fireEvent.change(textarea, { target: { value: "a".repeat(4001) } });
    const submitBtn = screen.getByRole("button", { name: "전송" }) as HTMLButtonElement;
    expect(submitBtn.disabled).toBe(true);
    fireEvent.keyDown(textarea, { key: "Enter" });
    expect(onSend).not.toHaveBeenCalled();
  });

  it("preserves user input and shows error when sending fails", async () => {
    const onSend = vi.fn().mockRejectedValue(new Error("서버 오류 발생"));
    render(
      <MessageComposer
        channelName="개발팀"
        disabled={false}
        onSend={onSend}
      />
    );

    const textarea = screen.getByLabelText("메시지 입력") as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "보존되어야 할 메시지" } });
    fireEvent.keyDown(textarea, { key: "Enter" });

    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("서버 오류 발생");
    });
    expect(textarea.value).toBe("보존되어야 할 메시지");
  });

  it("disables composer and shows read-only notice for archived channels", () => {
    const onSend = vi.fn().mockResolvedValue(undefined);
    render(
      <MessageComposer
        channelName="보관채널"
        disabled={true}
        disabledReason="보관된 채널은 읽기 전용입니다."
        onSend={onSend}
      />
    );

    const textarea = screen.getByLabelText("메시지 입력") as HTMLTextAreaElement;
    expect(textarea.disabled).toBe(true);
    expect(screen.getByRole("status").textContent).toContain("읽기 전용");
  });
});
