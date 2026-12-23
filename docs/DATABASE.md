# Database Design

DBMS: PostgreSQL

## Naming Rules

- Table: snake_case
- Column: snake_case
- PK: id
- FK: {entity}\_id
- Boolean: is_xxx
- Created: created_by, created_at
- Updated: updated_by, updated_at

## PK Rule

Use:

BIGINT GENERATED ALWAYS AS IDENTITY

## Common Code

- code_groups
- common_codes

## Core Domains

- Organization / Master (`departments`, `users`, `code_groups`, `common_codes`, `roles`, `user_roles`, `applications`)
- Approval / Leave (`approval_documents`, `approval_lines`, `approval_histories`, `leave_requests`, `leave_balances`, `leave_adjustments`)
- Issue Tracking (`issues`, `issue_comments`, `issue_histories`, `issue_attachments`)
- Collaboration
- Notification (`notifications`)
- Audit

## Issue Tracking Domain

DDL: `database/ddl/004_issue.sql`
Common Code Seed: `database/seed/004_issue_seed.sql`
Test Data Seed: `database/seed/005_issue_test_seed.sql`

### Tables

- `issues`: 사내 프로그램(`applications`) 단위 이슈 마스터 (`issue_no` UNIQUE, `issue_type_id`, `status_id`, `priority_id`, `reporter_id`, `assignee_id`, `due_date`, `resolved_at`, `closed_at`)
- `issue_comments`: 이슈 댓글 및 내부 메모 (`issue_id`, `author_id`, `content`, `is_internal`)
- `issue_histories`: 이슈 생성/담당자 배정/상태 변경 등 불변 이력 (`issue_id`, `actor_id`, `action_type`, `field_name`, `old_value`, `new_value`, `comment`, `created_at`)
- `issue_attachments`: 이슈 및 댓글 첨부파일 메타데이터 (`issue_id`, `comment_id`, `uploader_id`, `original_name`, `stored_name` UNIQUE, `file_path`, `file_size`, `content_type`)

### Issue Common Code Groups

- `ISSUE_TYPE`: `BUG`, `IMPROVEMENT`, `FEATURE`, `INQUIRY`
- `ISSUE_STATUS`: `OPEN`, `IN_PROGRESS`, `IN_REVIEW`, `RESOLVED`, `CLOSED`, `HOLD`
- `ISSUE_PRIORITY`: `LOW`, `MEDIUM`, `HIGH`, `URGENT`

## Notification Domain

DDL: `database/ddl/005_notification.sql`
Common Code Seed: `database/seed/006_notification_seed.sql`

### Tables

- `notifications`: 수신자(`recipient_id`)별 알림 저장 (`sender_id`, `notification_type_id` → `common_codes`, `title`, `message`, `entity_type`, `entity_id`, `is_read`, `read_at`, `is_active`)

### Notification Common Code Groups

- `NOTIFICATION_TYPE`: `ISSUE_MENTION`


