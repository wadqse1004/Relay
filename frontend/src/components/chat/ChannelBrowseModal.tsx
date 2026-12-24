import axios from "axios";
import { useEffect, useMemo, useState } from "react";

import { addChannelMember, getChannels } from "../../api/chat";
import type { ChannelItem } from "../../types/chat";

type ChannelBrowseModalProps = {
  onClose: () => void;
  onJoined: (channelId: number) => Promise<void> | void;
  onSelectExisting: (channelId: number) => void;
};

function extractErrorMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === "string" && detail.trim().length > 0) {
      return detail;
    }
  }
  return fallback;
}

export default function ChannelBrowseModal({
  onClose,
  onJoined,
  onSelectExisting,
}: ChannelBrowseModalProps) {
  const [publicChannels, setPublicChannels] = useState<ChannelItem[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [joiningChannelId, setJoiningChannelId] = useState<number | null>(null);
  const [errorMessage, setErrorMessage] = useState("");

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && joiningChannelId === null) {
        onClose();
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [joiningChannelId, onClose]);

  useEffect(() => {
    let cancelled = false;

    const loadPublicChannels = async () => {
      try {
        const data = await getChannels({ channel_type: "PUBLIC" });
        if (!cancelled) {
          setPublicChannels(data);
          setErrorMessage("");
        }
      } catch (error) {
        if (!cancelled) {
          setErrorMessage(
            extractErrorMessage(error, "공개 채널 목록을 불러오지 못했습니다.")
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    };

    void loadPublicChannels();
    return () => {
      cancelled = true;
    };
  }, []);

  const filteredChannels = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) {
      return publicChannels;
    }
    return publicChannels.filter(
      (channel) =>
        channel.name.toLowerCase().includes(q) ||
        (channel.description ?? "").toLowerCase().includes(q)
    );
  }, [publicChannels, searchQuery]);

  const handleJoin = async (channelId: number) => {
    if (joiningChannelId !== null) {
      return;
    }

    setErrorMessage("");
    setJoiningChannelId(channelId);

    try {
      await addChannelMember(channelId, {});
      await onJoined(channelId);
    } catch (error) {
      setErrorMessage(extractErrorMessage(error, "채널 참여에 실패했습니다."));
    } finally {
      setJoiningChannelId(null);
    }
  };

  return (
    <div
      className="chat-modal-backdrop"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget && joiningChannelId === null) {
          onClose();
        }
      }}
    >
      <div
        className="chat-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="channel-browse-modal-title"
      >
        <div className="chat-modal-header">
          <h2 id="channel-browse-modal-title">공개 채널 탐색</h2>
          <button
            type="button"
            className="chat-icon-button"
            aria-label="닫기"
            disabled={joiningChannelId !== null}
            onClick={onClose}
          >
            ×
          </button>
        </div>

        <div className="chat-browse-body">
          <input
            type="search"
            className="chat-browse-search"
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
            placeholder="채널 이름 또는 설명으로 검색..."
            aria-label="공개 채널 검색"
            autoFocus
          />

          {errorMessage && (
            <div className="chat-inline-error" role="alert">
              {errorMessage}
            </div>
          )}

          {isLoading ? (
            <div className="chat-sidebar-state">
              공개 채널 목록을 불러오는 중입니다...
            </div>
          ) : filteredChannels.length === 0 ? (
            <div className="chat-sidebar-state">
              조건에 맞는 공개 채널이 없습니다.
            </div>
          ) : (
            <ul className="chat-browse-list">
              {filteredChannels.map((channel) => (
                <li key={channel.id} className="chat-browse-item">
                  <div className="chat-browse-item-info">
                    <div className="chat-browse-item-title">
                      <strong># {channel.name}</strong>
                      <span className="chat-browse-meta">
                        멤버 {channel.member_count}명
                      </span>
                      {channel.is_member && (
                        <span className="chat-badge public">참여 중</span>
                      )}
                    </div>
                    {channel.description && (
                      <p className="chat-browse-desc">{channel.description}</p>
                    )}
                  </div>

                  <div>
                    {channel.is_member ? (
                      <button
                        type="button"
                        className="chat-secondary-button"
                        onClick={() => onSelectExisting(channel.id)}
                      >
                        이동
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="chat-primary-button"
                        disabled={joiningChannelId !== null}
                        onClick={() => void handleJoin(channel.id)}
                      >
                        {joiningChannelId === channel.id ? "참여 중..." : "참여"}
                      </button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
