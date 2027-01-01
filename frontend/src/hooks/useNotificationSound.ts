import { useCallback, useEffect, useState } from "react";

import type {
  NotificationSettings,
  NotificationSoundId,
  NotificationSoundPlayResult,
} from "../types/notificationUx";
import { notificationSoundManager } from "../utils/notificationSound";

export function useNotificationSound() {
  const [autoplayNotice, setAutoplayNotice] = useState("");

  useEffect(() => {
    const disarm = notificationSoundManager.armAutoplayUnlock();
    return () => {
      disarm();
    };
  }, []);

  const playForNotification = useCallback(
    async (
      notificationId: number,
      settings: NotificationSettings
    ): Promise<NotificationSoundPlayResult> => {
      const result = await notificationSoundManager.playForNotification(
        notificationId,
        settings
      );

      if (result.played) {
        setAutoplayNotice("");
      } else if (result.reason === "autoplay-blocked") {
        setAutoplayNotice(
          "브라우저 자동재생 정책으로 알림음이 차단되었습니다. 페이지와 상호작용하거나 알림 설정에서 미리 듣기를 눌러주세요."
        );
      }

      return result;
    },
    []
  );

  const previewSound = useCallback(
    async (
      soundId: NotificationSoundId,
      volume: number
    ): Promise<NotificationSoundPlayResult> => {
      const result = await notificationSoundManager.previewSound(
        soundId,
        volume
      );

      if (result.played) {
        setAutoplayNotice("");
      } else if (result.reason === "muted") {
        setAutoplayNotice("볼륨이 0%로 설정되어 소리가 재생되지 않습니다.");
      } else if (result.reason === "autoplay-blocked") {
        setAutoplayNotice(
          "브라우저 자동재생 정책으로 미리 듣기가 차단되었습니다. 다시 한 번 클릭해주세요."
        );
      } else if (result.reason === "playback-error") {
        setAutoplayNotice("알림음을 재생하지 못했습니다.");
      }

      return result;
    },
    []
  );

  const clearAutoplayNotice = useCallback(() => {
    setAutoplayNotice("");
  }, []);

  const stopAll = useCallback(() => {
    notificationSoundManager.stopAll();
  }, []);

  const resetSoundState = useCallback(() => {
    notificationSoundManager.reset();
    setAutoplayNotice("");
  }, []);

  return {
    autoplayNotice,
    clearAutoplayNotice,
    playForNotification,
    previewSound,
    stopAll,
    resetSoundState,
  };
}
