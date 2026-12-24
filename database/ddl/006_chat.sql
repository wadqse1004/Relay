/* =========================================================
   Relay - Chat / Channel Tables
   File: 006_chat.sql

   생성 순서
   1. channels
   2. messages
   3. channel_members
   4. message_reactions

   주의:
   - 동일 채널 내 참조 정합성을 DB 레벨에서 보장하기 위해
     messages(channel_id, id) UNIQUE 및 복합 FK를 사용한다.
   - parent_message_id와 last_read_message_id는 다른 채널의
     메시지를 참조할 수 없다.
   ========================================================= */


/* =========================================================
   1. channels
   ========================================================= */

CREATE TABLE IF NOT EXISTS channels (
    id                  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name                VARCHAR(100) NOT NULL,
    description         VARCHAR(500),
    channel_type_id     BIGINT NOT NULL,
    is_archived         BOOLEAN NOT NULL DEFAULT FALSE,
    archived_at         TIMESTAMP,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,

    created_by          BIGINT,
    created_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_by          BIGINT,
    updated_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT chk_channels_name_not_blank
        CHECK (length(trim(name)) > 0)
);


/* =========================================================
   2. messages
   ========================================================= */

CREATE TABLE IF NOT EXISTS messages (
    id                  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_id          BIGINT NOT NULL,
    sender_id           BIGINT NOT NULL,
    message_type_id     BIGINT NOT NULL,
    content             TEXT NOT NULL,
    parent_message_id   BIGINT,

    is_edited           BOOLEAN NOT NULL DEFAULT FALSE,
    edited_at           TIMESTAMP,
    is_deleted          BOOLEAN NOT NULL DEFAULT FALSE,
    deleted_at          TIMESTAMP,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,

    created_by          BIGINT,
    created_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_by          BIGINT,
    updated_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_messages_channel_id_id
        UNIQUE (channel_id, id),

    CONSTRAINT chk_messages_content_valid
        CHECK (length(trim(content)) > 0 AND length(content) <= 4000),

    CONSTRAINT chk_messages_parent_not_self
        CHECK (parent_message_id IS NULL OR parent_message_id <> id)
);


/* =========================================================
   3. channel_members
   ========================================================= */

CREATE TABLE IF NOT EXISTS channel_members (
    id                      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_id              BIGINT NOT NULL,
    user_id                 BIGINT NOT NULL,
    role_id                 BIGINT NOT NULL,
    joined_at               TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    left_at                 TIMESTAMP,
    last_read_message_id    BIGINT,
    last_read_at            TIMESTAMP,
    is_active               BOOLEAN NOT NULL DEFAULT TRUE,

    created_by              BIGINT,
    created_at              TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_by              BIGINT,
    updated_at              TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_channel_members_channel_user
        UNIQUE (channel_id, user_id)
);


/* =========================================================
   4. message_reactions
   ========================================================= */

CREATE TABLE IF NOT EXISTS message_reactions (
    id                  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    message_id          BIGINT NOT NULL,
    user_id             BIGINT NOT NULL,
    emoji               VARCHAR(50) NOT NULL,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,

    created_by          BIGINT,
    created_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_by          BIGINT,
    updated_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_message_reactions_message_user_emoji
        UNIQUE (message_id, user_id, emoji),

    CONSTRAINT chk_message_reactions_emoji_not_blank
        CHECK (length(trim(emoji)) > 0)
);


/* =========================================================
   Foreign Keys
   ========================================================= */

/* channels */
ALTER TABLE channels
ADD CONSTRAINT fk_channels_type
FOREIGN KEY (channel_type_id)
REFERENCES common_codes(id);

ALTER TABLE channels
ADD CONSTRAINT fk_channels_created_by
FOREIGN KEY (created_by)
REFERENCES users(id);

ALTER TABLE channels
ADD CONSTRAINT fk_channels_updated_by
FOREIGN KEY (updated_by)
REFERENCES users(id);


/* messages */
ALTER TABLE messages
ADD CONSTRAINT fk_messages_channel
FOREIGN KEY (channel_id)
REFERENCES channels(id);

ALTER TABLE messages
ADD CONSTRAINT fk_messages_sender
FOREIGN KEY (sender_id)
REFERENCES users(id);

ALTER TABLE messages
ADD CONSTRAINT fk_messages_type
FOREIGN KEY (message_type_id)
REFERENCES common_codes(id);

ALTER TABLE messages
ADD CONSTRAINT fk_messages_parent_same_channel
FOREIGN KEY (channel_id, parent_message_id)
REFERENCES messages(channel_id, id);

ALTER TABLE messages
ADD CONSTRAINT fk_messages_created_by
FOREIGN KEY (created_by)
REFERENCES users(id);

ALTER TABLE messages
ADD CONSTRAINT fk_messages_updated_by
FOREIGN KEY (updated_by)
REFERENCES users(id);


/* channel_members */
ALTER TABLE channel_members
ADD CONSTRAINT fk_channel_members_channel
FOREIGN KEY (channel_id)
REFERENCES channels(id);

ALTER TABLE channel_members
ADD CONSTRAINT fk_channel_members_user
FOREIGN KEY (user_id)
REFERENCES users(id);

ALTER TABLE channel_members
ADD CONSTRAINT fk_channel_members_role
FOREIGN KEY (role_id)
REFERENCES common_codes(id);

ALTER TABLE channel_members
ADD CONSTRAINT fk_channel_members_last_read_same_channel
FOREIGN KEY (channel_id, last_read_message_id)
REFERENCES messages(channel_id, id);

ALTER TABLE channel_members
ADD CONSTRAINT fk_channel_members_created_by
FOREIGN KEY (created_by)
REFERENCES users(id);

ALTER TABLE channel_members
ADD CONSTRAINT fk_channel_members_updated_by
FOREIGN KEY (updated_by)
REFERENCES users(id);


/* message_reactions */
ALTER TABLE message_reactions
ADD CONSTRAINT fk_message_reactions_message
FOREIGN KEY (message_id)
REFERENCES messages(id);

ALTER TABLE message_reactions
ADD CONSTRAINT fk_message_reactions_user
FOREIGN KEY (user_id)
REFERENCES users(id);

ALTER TABLE message_reactions
ADD CONSTRAINT fk_message_reactions_created_by
FOREIGN KEY (created_by)
REFERENCES users(id);

ALTER TABLE message_reactions
ADD CONSTRAINT fk_message_reactions_updated_by
FOREIGN KEY (updated_by)
REFERENCES users(id);


/* =========================================================
   Indexes
   ========================================================= */

CREATE INDEX IF NOT EXISTS idx_channels_type_active
ON channels(channel_type_id, is_active);

CREATE INDEX IF NOT EXISTS idx_channels_active_archived
ON channels(is_active, is_archived);

CREATE INDEX IF NOT EXISTS idx_channel_members_user_active
ON channel_members(user_id, is_active);

CREATE INDEX IF NOT EXISTS idx_channel_members_channel_active
ON channel_members(channel_id, is_active);

CREATE INDEX IF NOT EXISTS idx_messages_channel_created_id
ON messages(channel_id, created_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_messages_channel_id_desc
ON messages(channel_id, id DESC);

CREATE INDEX IF NOT EXISTS idx_messages_parent_id
ON messages(parent_message_id)
WHERE parent_message_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_messages_sender_id
ON messages(sender_id);

CREATE INDEX IF NOT EXISTS idx_message_reactions_message_active
ON message_reactions(message_id, is_active);
