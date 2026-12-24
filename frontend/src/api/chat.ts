import { apiClient } from "./client";
import type {
  ChannelCreateRequest,
  ChannelItem,
  ChannelListParams,
  ChannelMemberAddRequest,
  ChannelMemberItem,
  ChannelMemberRemoveResponse,
  ChannelReadUpdateResponse,
  MessageCreateRequest,
  MessageItem,
  MessageListParams,
  MessageListResponse,
} from "../types/chat";

export async function createChannel(
  payload: ChannelCreateRequest
): Promise<ChannelItem> {
  const response = await apiClient.post<ChannelItem>("/api/channels", payload);
  return response.data;
}

export async function getChannels(
  params?: ChannelListParams
): Promise<ChannelItem[]> {
  const response = await apiClient.get<ChannelItem[]>("/api/channels", {
    params,
  });
  return response.data;
}

export async function getChannel(channelId: number): Promise<ChannelItem> {
  const response = await apiClient.get<ChannelItem>(
    `/api/channels/${channelId}`
  );
  return response.data;
}

export async function getChannelMembers(
  channelId: number
): Promise<ChannelMemberItem[]> {
  const response = await apiClient.get<ChannelMemberItem[]>(
    `/api/channels/${channelId}/members`
  );
  return response.data;
}

export async function addChannelMember(
  channelId: number,
  payload?: ChannelMemberAddRequest
): Promise<ChannelMemberItem> {
  const response = await apiClient.post<ChannelMemberItem>(
    `/api/channels/${channelId}/members`,
    payload ?? {}
  );
  return response.data;
}

export async function removeChannelMember(
  channelId: number,
  userId: number
): Promise<ChannelMemberRemoveResponse> {
  const response = await apiClient.delete<ChannelMemberRemoveResponse>(
    `/api/channels/${channelId}/members/${userId}`
  );
  return response.data;
}

export async function updateChannelReadPosition(
  channelId: number,
  messageId: number
): Promise<ChannelReadUpdateResponse> {
  const response = await apiClient.patch<ChannelReadUpdateResponse>(
    `/api/channels/${channelId}/read`,
    { message_id: messageId }
  );
  return response.data;
}

export async function sendChannelMessage(
  channelId: number,
  payload: MessageCreateRequest
): Promise<MessageItem> {
  const response = await apiClient.post<MessageItem>(
    `/api/channels/${channelId}/messages`,
    payload
  );
  return response.data;
}

export async function getChannelMessages(
  channelId: number,
  params?: MessageListParams
): Promise<MessageListResponse> {
  const response = await apiClient.get<MessageListResponse>(
    `/api/channels/${channelId}/messages`,
    { params }
  );
  return response.data;
}
