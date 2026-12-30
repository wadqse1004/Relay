export type NotificationItem = {
  id: number;
  recipient_id: number;
  sender_id: number | null;
  notification_type: string;
  notification_type_name: string;
  title: string;
  message: string;
  entity_type: string;
  entity_id: number;
  channel_id?: number | null;
  parent_message_id?: number | null;
  is_read: boolean;
  read_at: string | null;
  created_at: string;
};

export type NotificationListParams = {
  unread_only?: boolean;
  limit?: number;
};

export type NotificationUnreadCountResponse = {
  unread_count: number;
};

export type NotificationReadResponse = {
  id: number;
  recipient_id: number;
  is_read: boolean;
  read_at: string | null;
};

export type NotificationReadAllResponse = {
  recipient_id: number;
  updated_count: number;
  read_at: string;
};
