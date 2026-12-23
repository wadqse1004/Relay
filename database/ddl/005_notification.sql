/* =========================================================
   Relay - Notification Tables
   File: 005_notification.sql

   생성 순서
   1. notifications
   ========================================================= */


/* =========================================================
   1. notifications
   ========================================================= */

CREATE TABLE notifications (
    id                      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    recipient_id            BIGINT NOT NULL,
    sender_id               BIGINT,
    notification_type_id    BIGINT NOT NULL,
    title                   VARCHAR(200) NOT NULL,
    message                 VARCHAR(1000) NOT NULL,
    entity_type             VARCHAR(50) NOT NULL,
    entity_id               BIGINT NOT NULL,
    is_read                 BOOLEAN NOT NULL DEFAULT FALSE,
    read_at                 TIMESTAMP,
    is_active               BOOLEAN NOT NULL DEFAULT TRUE,

    created_by              BIGINT,
    created_at              TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_by              BIGINT,
    updated_at              TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);


/* =========================================================
   Foreign Keys
   ========================================================= */

ALTER TABLE notifications
ADD CONSTRAINT fk_notifications_recipient
FOREIGN KEY (recipient_id)
REFERENCES users(id);

ALTER TABLE notifications
ADD CONSTRAINT fk_notifications_sender
FOREIGN KEY (sender_id)
REFERENCES users(id);

ALTER TABLE notifications
ADD CONSTRAINT fk_notifications_type
FOREIGN KEY (notification_type_id)
REFERENCES common_codes(id);

ALTER TABLE notifications
ADD CONSTRAINT fk_notifications_created_by
FOREIGN KEY (created_by)
REFERENCES users(id);

ALTER TABLE notifications
ADD CONSTRAINT fk_notifications_updated_by
FOREIGN KEY (updated_by)
REFERENCES users(id);


/* =========================================================
   Indexes
   ========================================================= */

CREATE INDEX idx_notifications_recipient_created_at
ON notifications(recipient_id, created_at DESC);

CREATE INDEX idx_notifications_recipient_is_read
ON notifications(recipient_id, is_read);

CREATE INDEX idx_notifications_entity
ON notifications(entity_type, entity_id);

CREATE INDEX idx_notifications_type_id
ON notifications(notification_type_id);
