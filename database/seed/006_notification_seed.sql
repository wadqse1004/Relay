/* =========================================================
   Relay - Notification Common Code Seed Data
   File: 006_notification_seed.sql
   ========================================================= */


/* =========================================================
   1. Notification Code Group
   ========================================================= */

INSERT INTO code_groups (
    code,
    name,
    description,
    is_active,
    created_at,
    updated_at
)
SELECT
    'NOTIFICATION_TYPE',
    '알림 유형',
    '시스템 알림 유형',
    TRUE,
    CURRENT_TIMESTAMP,
    CURRENT_TIMESTAMP
WHERE NOT EXISTS (
    SELECT 1
    FROM code_groups
    WHERE code = 'NOTIFICATION_TYPE'
);


/* =========================================================
   2. NOTIFICATION_TYPE Codes
   ========================================================= */

INSERT INTO common_codes (
    group_id,
    code,
    name,
    description,
    sort_order,
    is_active,
    created_at,
    updated_at
)
SELECT
    cg.id,
    v.code,
    v.name,
    v.description,
    v.sort_order,
    TRUE,
    CURRENT_TIMESTAMP,
    CURRENT_TIMESTAMP
FROM code_groups cg
JOIN (
    VALUES
        ('ISSUE_MENTION', '이슈 멘션', '이슈 댓글에서 멘션됨', 1),
        ('CHAT_MENTION', '채팅 멘션', '채팅 메시지에서 멘션됨', 2)
) AS v(code, name, description, sort_order)
    ON TRUE
WHERE cg.code = 'NOTIFICATION_TYPE'
  AND NOT EXISTS (
      SELECT 1
      FROM common_codes cc
      WHERE cc.group_id = cg.id
        AND cc.code = v.code
  );
