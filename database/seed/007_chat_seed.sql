/* =========================================================
   Relay - Chat / Channel Common Code Seed Data
   File: 007_chat_seed.sql
   ========================================================= */


/* =========================================================
   1. Chat Code Groups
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
    v.code,
    v.name,
    v.description,
    TRUE,
    CURRENT_TIMESTAMP,
    CURRENT_TIMESTAMP
FROM (
    VALUES
        ('CHANNEL_TYPE', '채널 유형', '채팅 채널 공개 범위 및 유형'),
        ('CHANNEL_ROLE', '채널 역할', '채팅 채널 내 멤버 권한 역할'),
        ('MESSAGE_TYPE', '메시지 유형', '채팅 메시지 유형')
) AS v(code, name, description)
WHERE NOT EXISTS (
    SELECT 1
    FROM code_groups cg
    WHERE cg.code = v.code
);


/* =========================================================
   2. CHANNEL_TYPE Codes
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
        ('PUBLIC',  '공개 채널',          '모든 활성 사용자가 조회 및 참여 가능한 공개 채널', 1),
        ('PRIVATE', '비공개 채널',        '초대된 멤버만 접근 가능한 비공개 채널',           2),
        ('DIRECT',  '1:1 다이렉트 메시지', '향후 1:1 DM 확장용 채널 유형',                   3)
) AS v(code, name, description, sort_order)
    ON TRUE
WHERE cg.code = 'CHANNEL_TYPE'
  AND NOT EXISTS (
      SELECT 1
      FROM common_codes cc
      WHERE cc.group_id = cg.id
        AND cc.code = v.code
  );


/* =========================================================
   3. CHANNEL_ROLE Codes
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
        ('OWNER',  '소유자',   '채널 생성자 및 최고 관리자', 1),
        ('ADMIN',  '관리자',   '멤버 초대 및 관리 권한',     2),
        ('MEMBER', '일반 멤버', '채널 참여 및 메시지 작성',  3)
) AS v(code, name, description, sort_order)
    ON TRUE
WHERE cg.code = 'CHANNEL_ROLE'
  AND NOT EXISTS (
      SELECT 1
      FROM common_codes cc
      WHERE cc.group_id = cg.id
        AND cc.code = v.code
  );


/* =========================================================
   4. MESSAGE_TYPE Codes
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
        ('TEXT',   '일반 메시지',   '사용자가 작성한 텍스트 메시지', 1),
        ('SYSTEM', '시스템 메시지', '시스템 자동 생성 안내 메시지',  2)
) AS v(code, name, description, sort_order)
    ON TRUE
WHERE cg.code = 'MESSAGE_TYPE'
  AND NOT EXISTS (
      SELECT 1
      FROM common_codes cc
      WHERE cc.group_id = cg.id
        AND cc.code = v.code
  );
