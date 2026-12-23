/* =========================================================
   Relay - Test Issue Seed Data
   File: 005_issue_test_seed.sql

   사전 조건:
   - 001_master_seed.sql (users, applications)
   - 004_issue.sql (issues, issue_comments, issue_histories, issue_attachments)
   - 004_issue_seed.sql (ISSUE_TYPE, ISSUE_STATUS, ISSUE_PRIORITY)
   ========================================================= */


/* =========================================================
   1. Test Issues
   ========================================================= */

-- ISS-2026-0001: EMR 버그 (진행중 / 긴급 / 담당자 배정)
INSERT INTO issues (
    issue_no,
    application_id,
    issue_type_id,
    status_id,
    priority_id,
    title,
    description,
    reporter_id,
    assignee_id,
    due_date,
    is_active,
    created_by,
    created_at,
    updated_by,
    updated_at
)
SELECT
    'ISS-2026-0001',
    a.id,
    it.id,
    st.id,
    pr.id,
    'EMR 처방 화면에서 저장 버튼 클릭 시 간헐적 오류 발생',
    '외래 진료 처방 입력 후 저장 버튼을 클릭하면 간헐적으로 500 오류가 발생합니다. 동일 환자 재조회 후 저장 시 정상 동작합니다.',
    rep.id,
    asg.id,
    DATE '2026-12-30',
    TRUE,
    rep.id,
    CURRENT_TIMESTAMP,
    asg.id,
    CURRENT_TIMESTAMP
FROM applications a
JOIN common_codes it
    ON it.code = 'BUG'
   AND it.group_id = (SELECT id FROM code_groups WHERE code = 'ISSUE_TYPE')
JOIN common_codes st
    ON st.code = 'IN_PROGRESS'
   AND st.group_id = (SELECT id FROM code_groups WHERE code = 'ISSUE_STATUS')
JOIN common_codes pr
    ON pr.code = 'URGENT'
   AND pr.group_id = (SELECT id FROM code_groups WHERE code = 'ISSUE_PRIORITY')
JOIN users rep ON rep.email = 'employee@relay.local'
JOIN users asg ON asg.email = 'developer@relay.local'
WHERE a.code = 'APP_EMR'
  AND NOT EXISTS (
      SELECT 1 FROM issues WHERE issue_no = 'ISS-2026-0001'
  );


-- ISS-2026-0002: 그룹웨어 개선 요청 (접수 / 보통 / 담당자 미배정)
INSERT INTO issues (
    issue_no,
    application_id,
    issue_type_id,
    status_id,
    priority_id,
    title,
    description,
    reporter_id,
    assignee_id,
    due_date,
    is_active,
    created_by,
    created_at,
    updated_by,
    updated_at
)
SELECT
    'ISS-2026-0002',
    a.id,
    it.id,
    st.id,
    pr.id,
    '그룹웨어 전자결재 목록에 검색 필터 추가 요청',
    '결재 문서가 많아지면서 문서번호와 신청자 이름으로 필터링할 수 있는 검색 기능이 필요합니다.',
    rep.id,
    NULL,
    DATE '2027-01-15',
    TRUE,
    rep.id,
    CURRENT_TIMESTAMP,
    rep.id,
    CURRENT_TIMESTAMP
FROM applications a
JOIN common_codes it
    ON it.code = 'IMPROVEMENT'
   AND it.group_id = (SELECT id FROM code_groups WHERE code = 'ISSUE_TYPE')
JOIN common_codes st
    ON st.code = 'OPEN'
   AND st.group_id = (SELECT id FROM code_groups WHERE code = 'ISSUE_STATUS')
JOIN common_codes pr
    ON pr.code = 'MEDIUM'
   AND pr.group_id = (SELECT id FROM code_groups WHERE code = 'ISSUE_PRIORITY')
JOIN users rep ON rep.email = 'employee@relay.local'
WHERE a.code = 'APP_GROUPWARE'
  AND NOT EXISTS (
      SELECT 1 FROM issues WHERE issue_no = 'ISS-2026-0002'
  );


-- ISS-2026-0003: EMR 신규 기능 요청 (해결 / 높음 / 해결일시 포함)
INSERT INTO issues (
    issue_no,
    application_id,
    issue_type_id,
    status_id,
    priority_id,
    title,
    description,
    reporter_id,
    assignee_id,
    due_date,
    resolved_at,
    is_active,
    created_by,
    created_at,
    updated_by,
    updated_at
)
SELECT
    'ISS-2026-0003',
    a.id,
    it.id,
    st.id,
    pr.id,
    'EMR 진료 이력 엑셀 다운로드 기능 추가',
    '월별 진료 통계를 확인할 수 있도록 기간별 진료 이력 엑셀 내보내기 기능을 추가해 주세요.',
    rep.id,
    asg.id,
    DATE '2026-12-20',
    CURRENT_TIMESTAMP,
    TRUE,
    rep.id,
    CURRENT_TIMESTAMP,
    asg.id,
    CURRENT_TIMESTAMP
FROM applications a
JOIN common_codes it
    ON it.code = 'FEATURE'
   AND it.group_id = (SELECT id FROM code_groups WHERE code = 'ISSUE_TYPE')
JOIN common_codes st
    ON st.code = 'RESOLVED'
   AND st.group_id = (SELECT id FROM code_groups WHERE code = 'ISSUE_STATUS')
JOIN common_codes pr
    ON pr.code = 'HIGH'
   AND pr.group_id = (SELECT id FROM code_groups WHERE code = 'ISSUE_PRIORITY')
JOIN users rep ON rep.email = 'admin@relay.local'
JOIN users asg ON asg.email = 'developer@relay.local'
WHERE a.code = 'APP_EMR'
  AND NOT EXISTS (
      SELECT 1 FROM issues WHERE issue_no = 'ISS-2026-0003'
  );


/* =========================================================
   2. Test Issue Comments
   ========================================================= */

INSERT INTO issue_comments (
    issue_id,
    author_id,
    content,
    is_internal,
    is_active,
    created_by,
    created_at,
    updated_by,
    updated_at
)
SELECT
    i.id,
    u.id,
    '재현 로그 확인했습니다. 동시 요청 시 트랜잭션 충돌 원인을 분석 중입니다.',
    FALSE,
    TRUE,
    u.id,
    CURRENT_TIMESTAMP,
    u.id,
    CURRENT_TIMESTAMP
FROM issues i
JOIN users u ON u.email = 'developer@relay.local'
WHERE i.issue_no = 'ISS-2026-0001'
  AND NOT EXISTS (
      SELECT 1
      FROM issue_comments ic
      WHERE ic.issue_id = i.id
        AND ic.content = '재현 로그 확인했습니다. 동시 요청 시 트랜잭션 충돌 원인을 분석 중입니다.'
  );

INSERT INTO issue_comments (
    issue_id,
    author_id,
    content,
    is_internal,
    is_active,
    created_by,
    created_at,
    updated_by,
    updated_at
)
SELECT
    i.id,
    u.id,
    '내부 메모: 처방 저장 API 낙관적 락 적용 여부 검토 필요',
    TRUE,
    TRUE,
    u.id,
    CURRENT_TIMESTAMP,
    u.id,
    CURRENT_TIMESTAMP
FROM issues i
JOIN users u ON u.email = 'developer@relay.local'
WHERE i.issue_no = 'ISS-2026-0001'
  AND NOT EXISTS (
      SELECT 1
      FROM issue_comments ic
      WHERE ic.issue_id = i.id
        AND ic.content = '내부 메모: 처방 저장 API 낙관적 락 적용 여부 검토 필요'
  );

INSERT INTO issue_comments (
    issue_id,
    author_id,
    content,
    is_internal,
    is_active,
    created_by,
    created_at,
    updated_by,
    updated_at
)
SELECT
    i.id,
    u.id,
    '엑셀 다운로드 기능 개발 및 검증 완료했습니다. 스테이징에서 확인 부탁드립니다.',
    FALSE,
    TRUE,
    u.id,
    CURRENT_TIMESTAMP,
    u.id,
    CURRENT_TIMESTAMP
FROM issues i
JOIN users u ON u.email = 'developer@relay.local'
WHERE i.issue_no = 'ISS-2026-0003'
  AND NOT EXISTS (
      SELECT 1
      FROM issue_comments ic
      WHERE ic.issue_id = i.id
        AND ic.content = '엑셀 다운로드 기능 개발 및 검증 완료했습니다. 스테이징에서 확인 부탁드립니다.'
  );


/* =========================================================
   3. Test Issue Histories
   ========================================================= */

INSERT INTO issue_histories (
    issue_id,
    actor_id,
    action_type,
    field_name,
    old_value,
    new_value,
    comment,
    created_at
)
SELECT
    i.id,
    u.id,
    'CREATE',
    NULL,
    NULL,
    'OPEN',
    '이슈 등록',
    CURRENT_TIMESTAMP
FROM issues i
JOIN users u ON u.email = 'employee@relay.local'
WHERE i.issue_no = 'ISS-2026-0001'
  AND NOT EXISTS (
      SELECT 1
      FROM issue_histories ih
      WHERE ih.issue_id = i.id
        AND ih.action_type = 'CREATE'
  );

INSERT INTO issue_histories (
    issue_id,
    actor_id,
    action_type,
    field_name,
    old_value,
    new_value,
    comment,
    created_at
)
SELECT
    i.id,
    u.id,
    'ASSIGN',
    'assignee_id',
    NULL,
    '김개발',
    'EMR 담당 개발자 배정',
    CURRENT_TIMESTAMP
FROM issues i
JOIN users u ON u.email = 'admin@relay.local'
WHERE i.issue_no = 'ISS-2026-0001'
  AND NOT EXISTS (
      SELECT 1
      FROM issue_histories ih
      WHERE ih.issue_id = i.id
        AND ih.action_type = 'ASSIGN'
  );

INSERT INTO issue_histories (
    issue_id,
    actor_id,
    action_type,
    field_name,
    old_value,
    new_value,
    comment,
    created_at
)
SELECT
    i.id,
    u.id,
    'STATUS_CHANGE',
    'status_id',
    'OPEN',
    'IN_PROGRESS',
    '원인 분석 및 수정 착수',
    CURRENT_TIMESTAMP
FROM issues i
JOIN users u ON u.email = 'developer@relay.local'
WHERE i.issue_no = 'ISS-2026-0001'
  AND NOT EXISTS (
      SELECT 1
      FROM issue_histories ih
      WHERE ih.issue_id = i.id
        AND ih.action_type = 'STATUS_CHANGE'
        AND ih.new_value = 'IN_PROGRESS'
  );

INSERT INTO issue_histories (
    issue_id,
    actor_id,
    action_type,
    field_name,
    old_value,
    new_value,
    comment,
    created_at
)
SELECT
    i.id,
    u.id,
    'CREATE',
    NULL,
    NULL,
    'OPEN',
    '이슈 등록',
    CURRENT_TIMESTAMP
FROM issues i
JOIN users u ON u.email = 'employee@relay.local'
WHERE i.issue_no = 'ISS-2026-0002'
  AND NOT EXISTS (
      SELECT 1
      FROM issue_histories ih
      WHERE ih.issue_id = i.id
        AND ih.action_type = 'CREATE'
  );

INSERT INTO issue_histories (
    issue_id,
    actor_id,
    action_type,
    field_name,
    old_value,
    new_value,
    comment,
    created_at
)
SELECT
    i.id,
    u.id,
    'STATUS_CHANGE',
    'status_id',
    'IN_PROGRESS',
    'RESOLVED',
    '기능 개발 및 단위 테스트 완료',
    CURRENT_TIMESTAMP
FROM issues i
JOIN users u ON u.email = 'developer@relay.local'
WHERE i.issue_no = 'ISS-2026-0003'
  AND NOT EXISTS (
      SELECT 1
      FROM issue_histories ih
      WHERE ih.issue_id = i.id
        AND ih.action_type = 'STATUS_CHANGE'
        AND ih.new_value = 'RESOLVED'
  );


/* =========================================================
   4. Test Issue Attachments
   ========================================================= */

INSERT INTO issue_attachments (
    issue_id,
    comment_id,
    uploader_id,
    original_name,
    stored_name,
    file_path,
    file_size,
    content_type,
    is_active,
    created_by,
    created_at,
    updated_by,
    updated_at
)
SELECT
    i.id,
    NULL,
    u.id,
    'emr_prescription_error.png',
    '20261223_iss_2026_0001_error.png',
    '/uploads/issues/ISS-2026-0001/20261223_iss_2026_0001_error.png',
    245760,
    'image/png',
    TRUE,
    u.id,
    CURRENT_TIMESTAMP,
    u.id,
    CURRENT_TIMESTAMP
FROM issues i
JOIN users u ON u.email = 'employee@relay.local'
WHERE i.issue_no = 'ISS-2026-0001'
  AND NOT EXISTS (
      SELECT 1
      FROM issue_attachments ia
      WHERE ia.stored_name = '20261223_iss_2026_0001_error.png'
  );

INSERT INTO issue_attachments (
    issue_id,
    comment_id,
    uploader_id,
    original_name,
    stored_name,
    file_path,
    file_size,
    content_type,
    is_active,
    created_by,
    created_at,
    updated_by,
    updated_at
)
SELECT
    i.id,
    ic.id,
    u.id,
    'emr_excel_export_sample.xlsx',
    '20261223_iss_2026_0003_sample.xlsx',
    '/uploads/issues/ISS-2026-0003/20261223_iss_2026_0003_sample.xlsx',
    48120,
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    TRUE,
    u.id,
    CURRENT_TIMESTAMP,
    u.id,
    CURRENT_TIMESTAMP
FROM issues i
JOIN users u ON u.email = 'developer@relay.local'
JOIN issue_comments ic
    ON ic.issue_id = i.id
   AND ic.author_id = u.id
WHERE i.issue_no = 'ISS-2026-0003'
  AND NOT EXISTS (
      SELECT 1
      FROM issue_attachments ia
      WHERE ia.stored_name = '20261223_iss_2026_0003_sample.xlsx'
  );
