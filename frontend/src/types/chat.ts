import type { MentionInput } from "./mention";

export type ChannelType = "PUBLIC" | "PRIVATE" | "DIRECT";

export type ChannelRole = "OWNER" | "ADMIN" | "MEMBER";

export type MessageType = "TEXT" | "SYSTEM";

export type ChannelItem = {
  id: number;
  name: string;
  description: string | null;
  channel_type: ChannelType;
  channel_type_name: string;
  is_archived: boolean;
  archived_at: string | null;
  is_active: boolean;
  member_count: number;
  is_member: boolean;
  my_role: ChannelRole | null;
  last_read_message_id: number | null;
  unread_count: number;
  created_by: number | null;
  created_at: string;
  updated_at: string;
};

export type SocketConnectionStatus =
  | "disconnected"
  | "connecting"
  | "connected"
  | "reconnecting";

export type ChatChannelJoinAck = {
  ok: boolean;
  channel_id?: number;
  error?: string;
  code?: string;
};

export type ChatUnreadUpdatedEvent = {
  channel_id: number;
  message_id: number;
  sender_id: number;
  created_at: string;
};

export type ChatUnreadSyncEvent = {
  channel_id: number;
};

export type ChatChannelRemovedEvent = {
  channel_id: number;
  user_id: number;
};

export type ChatReadUpdatedEvent = {
  channel_id: number;
  user_id: number;
  last_read_message_id: number;
};

export type ChatMessageUpdatedEvent = {
  id: number;
  channel_id: number;
  parent_message_id: number | null;
  content: string;
  is_edited: boolean;
  edited_at: string | null;
  updated_at: string;
};

export type ChatMessageDeletedEvent = {
  id: number;
  channel_id: number;
  parent_message_id: number | null;
  is_deleted: true;
  deleted_at: string | null;
  updated_at: string;
  parent_reply_count: number | null;
};

export type ChatThreadReplyNewEvent = {
  channel_id: number;
  parent_message_id: number;
  reply_count: number;
  reply: MessageItem;
};

export type NeutralReactionCount = {
  emoji: string;
  count: number;
};

export type ChatReactionUpdatedEvent = {
  channel_id: number;
  message_id: number;
  parent_message_id: number | null;
  actor_id: number;
  emoji: string;
  action: "ADDED" | "REMOVED";
  reactions: NeutralReactionCount[];
  updated_at: string;
};

export type ChannelCreateRequest = {
  name: string;
  description?: string | null;
  channel_type?: Exclude<ChannelType, "DIRECT">;
  member_ids?: number[];
};

export type ChannelListParams = {
  channel_type?: ChannelType;
  joined_only?: boolean;
  include_archived?: boolean;
};

export type ChannelMemberItem = {
  id: number;
  channel_id: number;
  user_id: number;
  user_name: string;
  employee_no: string;
  department_name: string | null;
  role: ChannelRole;
  role_name: string;
  joined_at: string;
  last_read_message_id: number | null;
  last_read_at: string | null;
};

export type ChannelMemberAddRequest = {
  user_id?: number;
  role?: Exclude<ChannelRole, "OWNER">;
};

export type ChannelMemberRemoveResponse = {
  channel_id: number;
  user_id: number;
  removed: boolean;
  left_at: string;
  channel_archived: boolean;
};

export type ChannelReadUpdateRequest = {
  message_id: number;
};

export type ChannelReadUpdateResponse = {
  channel_id: number;
  user_id: number;
  last_read_message_id: number;
  last_read_at: string;
  updated: boolean;
};

export type MessageReactionSummary = {
  emoji: string;
  count: number;
  reacted_by_me: boolean;
};

export type MessageItem = {
  id: number;
  channel_id: number;
  sender_id: number;
  sender_name: string;
  sender_employee_no: string;
  message_type: MessageType;
  content: string;
  parent_message_id: number | null;
  is_edited: boolean;
  edited_at: string | null;
  is_deleted: boolean;
  deleted_at: string | null;
  created_at: string;
  updated_at: string;
  reply_count?: number;
  parent_reply_count?: number | null;
  mentioned_user_ids?: number[];
  reactions?: MessageReactionSummary[];
};

export type MessageCreateRequest = {
  content: string;
  parent_message_id?: number | null;
  mentions?: MentionInput[];
};

export type MessageUpdateRequest = {
  content: string;
};

export type MessageListParams = {
  limit?: number;
  before_id?: number;
  after_id?: number;
  ids?: number[];
};

export type MessageListResponse = {
  items: MessageItem[];
  next_cursor: number | null;
  has_more: boolean;
};

export type ThreadReplyListResponse = {
  parent_message: MessageItem;
  items: MessageItem[];
  next_cursor: number | null;
  has_more: boolean;
};

export type MessageReactionMutationResponse = {
  channel_id: number;
  message_id: number;
  parent_message_id: number | null;
  emoji: string;
  reacted_by_me: boolean;
  reactions: MessageReactionSummary[];
};
