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
- Collaboration / Chat (`channels`, `channel_members`, `messages`, `message_reactions`)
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

- `NOTIFICATION_TYPE`: `ISSUE_MENTION`, `CHAT_MENTION` (Day 28-A 추가; `notifications` 테이블 스키마 변경 없이 `entity_type='CHAT_MESSAGE'`, `entity_id=messages.id`와 `LEFT OUTER JOIN messages`로 `channel_id`/`parent_message_id` 딥링크 메타데이터 제공)

## Chat / Channel Domain

DDL: `database/ddl/006_chat.sql`
Common Code Seed: `database/seed/007_chat_seed.sql`

### Tables

- `channels`: 채팅 채널 마스터 (`name`, `description`, `channel_type_id` → `common_codes`, `is_archived`, `archived_at`, `is_active`, 감사 컬럼; `chk_channels_name_not_blank`)
- `channel_members`: 채널-사용자 멤버십 및 읽음 위치 (`channel_id`, `user_id`, `role_id` → `common_codes`, `joined_at`, `left_at`, `last_read_message_id`, `last_read_at`, `is_active`; `UNIQUE (channel_id, user_id)`, 복합 FK `(channel_id, last_read_message_id) → messages(channel_id, id)`)
- `messages`: 채널 메시지 (`channel_id`, `sender_id`, `message_type_id` → `common_codes`, `content`, `parent_message_id`, `is_edited`, `edited_at`, `is_deleted`, `deleted_at`, `is_active`; `UNIQUE (channel_id, id)`, 복합 FK `(channel_id, parent_message_id) → messages(channel_id, id)`, `chk_messages_content_valid` 1..4000자, `chk_messages_parent_not_self`)
- `message_reactions`: 메시지 리액션 기반 테이블 (`message_id`, `user_id`, `emoji`, `is_active`; `UNIQUE (message_id, user_id, emoji)`, `chk_message_reactions_emoji_not_blank`)

### Key Indexes

- `idx_channels_type_active (channel_type_id, is_active)`
- `idx_channels_active_archived (is_active, is_archived)`
- `idx_channel_members_user_active (user_id, is_active)`
- `idx_channel_members_channel_active (channel_id, is_active)`
- `idx_messages_channel_created_id (channel_id, created_at DESC, id DESC)` (Cursor 페이지네이션용)
- `idx_messages_channel_id_desc (channel_id, id DESC)`
- `idx_messages_parent_id (parent_message_id) WHERE parent_message_id IS NOT NULL`
- `idx_message_reactions_message_active (message_id, is_active)`

### Chat Common Code Groups

- `CHANNEL_TYPE`: `PUBLIC`, `PRIVATE`, `DIRECT`
- `CHANNEL_ROLE`: `OWNER`, `ADMIN`, `MEMBER`
- `MESSAGE_TYPE`: `TEXT`, `SYSTEM`

## User Presence (Last Seen)

DDL: `database/ddl/007_presence.sql`

### Columns Added

- `users.last_seen_at` (`TIMESTAMP`, nullable, UTC): 마지막 유효 Socket.IO 세션 종료 시각을 영속화하여 서버 재시작 후에도 `OFFLINE` 사용자의 마지막 접속 시각을 조회한다. Socket heartbeat마다 갱신하지 않고, 마지막 유효 세션이 종료되어 `ONLINE → OFFLINE` 전환이 확정될 때만 조건부 단조 증가 `UPDATE`로 1회 갱신한다. (실제 PostgreSQL 컬럼 타입은 `timestamp without time zone`이며, PostgreSQL 세션 TimeZone `Etc/UTC` 기준으로 naive UTC 값을 저장·직렬화한다.)

## Schema Initialization Order (Day 29 / Day 30 Reproducibility)

현재 저장소는 `alembic` 패키지가 설치되어 있으나 마이그레이션 스크립트 대신 순차 DDL/Seed SQL 파일로 스키마를 관리한다. 신규 DB 컨테이너(Day 29) 및 격리 테스트 DB(Day 30) 초기화 시 아래 순서를 준수한다.

1. DDL 순차 실행:
   - `database/ddl/001_master.sql`
   - `database/ddl/002_approval.sql`
   - `database/ddl/003_leave.sql`
   - `database/ddl/004_issue.sql`
   - `database/ddl/005_notification.sql`
   - `database/ddl/006_chat.sql`
   - `database/ddl/007_presence.sql`
2. Seed 순차 실행 (멱등성 지원):
   - `database/seed/001_master_seed.sql`
   - `database/seed/002_approval_seed.sql`
   - `database/seed/003_leave_seed.sql`
   - `database/seed/004_issue_seed.sql`
   - `database/seed/005_issue_test_seed.sql` (개발/테스트용 기본 이슈 5건)
   - `database/seed/006_notification_seed.sql`
   - `database/seed/007_chat_seed.sql`


