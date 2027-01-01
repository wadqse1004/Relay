import { useEffect, useState } from "react";

import { useNotificationCenter } from "../hooks/useNotificationCenter";
import type {
  NotificationSoundId,
  ToastDurationSeconds,
} from "../types/notificationUx";
import {
  ALLOWED_TOAST_DURATIONS,
  NOTIFICATION_SOUND_OPTIONS,
} from "../utils/notificationSettings";

export default function NotificationSettingsModal() {
  const {
    settings,
    updateSettings,
    resetSettings,
    isSettingsOpen,
    closeSettings,
    previewSound,
    autoplayNotice,
  } = useNotificationCenter();

  const [previewFeedback, setPreviewFeedback] = useState("");
  const [isPreviewing, setIsPreviewing] = useState(false);

  useEffect(() => {
    if (!isSettingsOpen) {
      return;
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        closeSettings();
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [isSettingsOpen, closeSettings]);

  if (!isSettingsOpen) {
    return null;
  }

  const handlePreview = async (soundId?: NotificationSoundId) => {
    const targetSound = soundId ?? settings.soundId;
    setIsPreviewing(true);
    setPreviewFeedback("");
    try {
      const result = await previewSound(targetSound, settings.volume);
      if (result.played) {
        setPreviewFeedback("선택한 알림음을 재생했습니다.");
      } else if (result.reason === "muted") {
        setPreviewFeedback("볼륨이 0%로 설정되어 소리가 재생되지 않습니다.");
      } else if (result.reason === "autoplay-blocked") {
        setPreviewFeedback(
          "브라우저 자동재생 정책으로 차단되었습니다. 다시 클릭해 주세요."
        );
      } else {
        setPreviewFeedback("알림음을 재생하지 못했습니다.");
      }
    } finally {
      setIsPreviewing(false);
    }
  };

  const handleReset = () => {
    resetSettings();
    setPreviewFeedback("기본 설정으로 복원했습니다.");
  };

  const handleDurationChange = (seconds: ToastDurationSeconds) => {
    updateSettings({ toastDurationSeconds: seconds });
  };

  return (
    <div
      className="notification-settings-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          closeSettings();
        }
      }}
    >
      <div
        className="notification-settings-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="notification-settings-title"
      >
        <div className="notification-settings-header">
          <div>
            <h2 id="notification-settings-title">알림 설정</h2>
            <p className="notification-settings-subtitle">
              멘션 알림음과 우측 하단 Toast 표시 방식을 사용자별로 설정합니다.
            </p>
          </div>
          <button
            type="button"
            className="chat-icon-button"
            aria-label="알림 설정 닫기"
            onClick={closeSettings}
          >
            ×
          </button>
        </div>

        <div className="notification-settings-body">
          <section className="notification-settings-section">
            <div className="notification-settings-row">
              <div>
                <div className="notification-settings-label">알림음 사용</div>
                <div className="notification-settings-help">
                  실시간 멘션 알림 도착 시 알림음을 재생합니다.
                </div>
              </div>
              <label className="notification-toggle">
                <input
                  type="checkbox"
                  role="switch"
                  aria-label="알림음 사용"
                  checked={settings.soundEnabled}
                  onChange={(event) =>
                    updateSettings({ soundEnabled: event.target.checked })
                  }
                />
                <span className="notification-toggle-slider" />
              </label>
            </div>

            <fieldset
              className="notification-sound-fieldset"
              disabled={!settings.soundEnabled}
            >
              <legend>알림음 선택</legend>
              <div className="notification-sound-options">
                {NOTIFICATION_SOUND_OPTIONS.map((option) => (
                  <label
                    key={option.id}
                    className={`notification-sound-option${
                      settings.soundId === option.id ? " selected" : ""
                    }`}
                  >
                    <input
                      type="radio"
                      name="relay-notification-sound"
                      value={option.id}
                      checked={settings.soundId === option.id}
                      onChange={() => updateSettings({ soundId: option.id })}
                    />
                    <span className="notification-sound-option-text">
                      <strong>
                        {option.label}
                        <span className="notification-sound-duration">
                          {option.durationLabel}
                        </span>
                      </strong>
                      <small>{option.description}</small>
                    </span>
                  </label>
                ))}
              </div>
            </fieldset>

            <div className="notification-volume-row">
              <div className="notification-volume-header">
                <label htmlFor="notification-volume-slider">알림음 볼륨</label>
                <span
                  className="notification-volume-value"
                  data-testid="notification-volume-value"
                >
                  {settings.volume}%
                </span>
              </div>
              <input
                id="notification-volume-slider"
                type="range"
                min={0}
                max={100}
                step={5}
                value={settings.volume}
                disabled={!settings.soundEnabled}
                onChange={(event) =>
                  updateSettings({ volume: Number(event.target.value) })
                }
              />
            </div>

            <div className="notification-preview-row">
              <button
                type="button"
                className="chat-secondary-button"
                onClick={() => void handlePreview()}
                disabled={isPreviewing}
              >
                {isPreviewing ? "재생 중..." : "알림음 미리 듣기"}
              </button>
              <span className="notification-settings-help">
                실제 알림을 생성하지 않고 선택한 음원만 재생합니다.
              </span>
            </div>

            {(previewFeedback || autoplayNotice) && (
              <div className="notification-settings-feedback" role="status">
                {previewFeedback || autoplayNotice}
              </div>
            )}
          </section>

          <section className="notification-settings-section">
            <div className="notification-settings-row">
              <div>
                <div className="notification-settings-label">
                  Toast 팝업 표시
                </div>
                <div className="notification-settings-help">
                  화면 우측 하단에 실시간 멘션 알림 팝업을 표시합니다.
                </div>
              </div>
              <label className="notification-toggle">
                <input
                  type="checkbox"
                  role="switch"
                  aria-label="Toast 팝업 표시"
                  checked={settings.toastEnabled}
                  onChange={(event) =>
                    updateSettings({ toastEnabled: event.target.checked })
                  }
                />
                <span className="notification-toggle-slider" />
              </label>
            </div>

            <div className="notification-duration-group">
              <span className="notification-settings-label">
                Toast 자동 종료 시간
              </span>
              <div
                className="notification-duration-buttons"
                role="radiogroup"
                aria-label="Toast 자동 종료 시간"
              >
                {ALLOWED_TOAST_DURATIONS.map((seconds) => (
                  <button
                    key={seconds}
                    type="button"
                    role="radio"
                    aria-checked={settings.toastDurationSeconds === seconds}
                    disabled={!settings.toastEnabled}
                    className={`notification-duration-button${
                      settings.toastDurationSeconds === seconds ? " active" : ""
                    }`}
                    onClick={() => handleDurationChange(seconds)}
                  >
                    {seconds}초
                  </button>
                ))}
              </div>
            </div>
          </section>

          <p className="notification-settings-footnote">
            알림음과 Toast를 모두 꺼도 상단 알림 벨, 미읽음 배지 및 알림 목록은
            정상적으로 기록됩니다.
          </p>
        </div>

        <div className="notification-settings-footer">
          <button
            type="button"
            className="chat-secondary-button"
            onClick={handleReset}
          >
            기본값 복원
          </button>
          <button
            type="button"
            className="chat-primary-button"
            onClick={closeSettings}
          >
            닫기
          </button>
        </div>
      </div>
    </div>
  );
}
