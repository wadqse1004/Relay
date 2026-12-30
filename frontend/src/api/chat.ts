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
  MessageReactionMutationResponse,
  MessageUpdateRequest,
  ThreadReplyListResponse,
} from "../types/chat";
import type { MentionInput, MentionTargetItem } from "../types/mention";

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
  const queryParams: Record<string, string | number | undefined> = {
    limit: params?.limit,
    before_id: params?.before_id,
    after_id: params?.after_id,
    ids: params?.ids && params.ids.length > 0 ? params.ids.join(",") : undefined,
  };
  const response = await apiClient.get<MessageListResponse>(
    `/api/channels/${channelId}/messages`,
    { params: queryParams }
  );
  return response.data;
}

export async function updateChannelMessage(
  channelId: number,
  messageId: number,
  payload: MessageUpdateRequest
): Promise<MessageItem> {
  const response = await apiClient.patch<MessageItem>(
    `/api/channels/${channelId}/messages/${messageId}`,
    payload
  );
  return response.data;
}

export async function deleteChannelMessage(
  channelId: number,
  messageId: number
): Promise<MessageItem> {
  const response = await apiClient.delete<MessageItem>(
    `/api/channels/${channelId}/messages/${messageId}`
  );
  return response.data;
}

export async function getThreadReplies(
  channelId: number,
  parentMessageId: number,
  params?: Omit<MessageListParams, "ids">
): Promise<ThreadReplyListResponse> {
  const response = await apiClient.get<ThreadReplyListResponse>(
    `/api/channels/${channelId}/messages/${parentMessageId}/replies`,
    { params }
  );
  return response.data;
}

export async function createThreadReply(
  channelId: number,
  parentMessageId: number,
  payload: { content: string; mentions?: MentionInput[] }
): Promise<MessageItem> {
  const response = await apiClient.post<MessageItem>(
    `/api/channels/${channelId}/messages/${parentMessageId}/replies`,
    payload
  );
  return response.data;
}

export async function getChannelMentionTargets(
  channelId: number,
  q = "",
  limit = 10
): Promise<MentionTargetItem[]> {
  const response = await apiClient.get<MentionTargetItem[]>(
    `/api/channels/${channelId}/mention-targets`,
    {
      params: { q, limit },
    }
  );
  return response.data;
}

export async function addMessageReaction(
  channelId: number,
  messageId: number,
  emoji: string
): Promise<MessageReactionMutationResponse> {
  const response = await apiClient.put<MessageReactionMutationResponse>(
    `/api/channels/${channelId}/messages/${messageId}/reactions`,
    { emoji }
  );
  return response.data;
}

export async function removeMessageReaction(
  channelId: number,
  messageId: number,
  emoji: string
): Promise<MessageReactionMutationResponse> {
  const response = await apiClient.delete<MessageReactionMutationResponse>(
    `/api/channels/${channelId}/messages/${messageId}/reactions`,
    { data: { emoji } }
  );
  return response.data;
}
