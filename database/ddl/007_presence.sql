/* =========================================================
   Relay - User Presence (Last Seen)
   File: 007_presence.sql

   설명:
   - 사용자의 마지막 유효 Socket 연결 종료 시각(UTC)을 영속화한다.
   - 기존 users 테이블의 TIMESTAMP(UTC) 컬럼 정책을 유지한다.
   - 서버 재시작 후에도 OFFLINE 사용자의 마지막 접속 시각을 조회할 수 있다.
   ========================================================= */

ALTER TABLE users
ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMP;
