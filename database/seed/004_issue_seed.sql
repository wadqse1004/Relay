/* =========================================================
   Relay - Issue Common Code Seed Data
   File: 004_issue_seed.sql
   ========================================================= */


/* =========================================================
   1. Issue Code Groups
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
        ('ISSUE_TYPE',     '이슈 유형',     '사내 프로그램 버그, 개선, 기능 요청 등 이슈 유형'),
        ('ISSUE_STATUS',   '이슈 상태',     '이슈 처리 진행 상태'),
        ('ISSUE_PRIORITY', '이슈 우선순위', '이슈 처리 우선순위')
) AS v(code, name, description)
WHERE NOT EXISTS (
    SELECT 1
    FROM code_groups cg
    WHERE cg.code = v.code
);


/* =========================================================
   2. ISSUE_TYPE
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
        ('BUG',         '버그',      '프로그램 오류 및 버그 신고',   1),
        ('IMPROVEMENT', '개선',      '기존 기능 개선 요청',          2),
        ('FEATURE',     '기능 요청', '신규 기능 개발 요청',          3),
        ('INQUIRY',     '문의',      '사용 방법 및 일반 문의',       4)
) AS v(code, name, description, sort_order)
    ON TRUE
WHERE cg.code = 'ISSUE_TYPE'
  AND NOT EXISTS (
      SELECT 1
      FROM common_codes cc
      WHERE cc.group_id = cg.id
        AND cc.code = v.code
  );


/* =========================================================
   3. ISSUE_STATUS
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
        ('OPEN',        '접수',   '이슈가 등록되어 접수 대기 중',             1),
        ('IN_PROGRESS', '진행중', '담당자가 배정되어 처리 중',                2),
        ('IN_REVIEW',   '검토중', '처리 완료 후 확인 및 검토 중',             3),
        ('RESOLVED',    '해결',   '이슈 처리가 완료됨',                       4),
        ('CLOSED',      '종료',   '이슈가 최종 종료됨',                       5),
        ('HOLD',        '보류',   '추가 확인 또는 우선순위 조정으로 보류됨',  6)
) AS v(code, name, description, sort_order)
    ON TRUE
WHERE cg.code = 'ISSUE_STATUS'
  AND NOT EXISTS (
      SELECT 1
      FROM common_codes cc
      WHERE cc.group_id = cg.id
        AND cc.code = v.code
  );


/* =========================================================
   4. ISSUE_PRIORITY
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
        ('LOW',    '낮음', '낮은 우선순위',                     1),
        ('MEDIUM', '보통', '보통 우선순위',                     2),
        ('HIGH',   '높음', '높은 우선순위',                     3),
        ('URGENT', '긴급', '즉시 대응이 필요한 긴급 우선순위',  4)
) AS v(code, name, description, sort_order)
    ON TRUE
WHERE cg.code = 'ISSUE_PRIORITY'
  AND NOT EXISTS (
      SELECT 1
      FROM common_codes cc
      WHERE cc.group_id = cg.id
        AND cc.code = v.code
  );
