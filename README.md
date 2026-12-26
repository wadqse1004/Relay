# Relay

사내 통합 업무 플랫폼 (1차 MVP 완료).

## 주요 기능 (MVP)

- **인증 / 권한**: JWT Access Token 인증(`POST /api/auth/login`, `GET /api/auth/me`), `AuthContext` / `ProtectedRoute`, 역할(`roles`, `user_roles`) 기반 서버 권한 제어
- **연차 / 전자결재**: 연차 잔액 조회, 휴가 신청, 순차 결재함 조회, 승인/반려, PostgreSQL Row-Level Lock 기반 동시성·원자성 보장
- **이슈 관리**: 이슈 등록, 동적 공통코드 필터/조회, `PATCH /api/issues/{issue_id}` 상태·담당자·우선순위 변경, 상태 전이 규칙 및 `issue_histories` 변경 이력, 댓글 및 내부 메모(`is_internal`)
- **멘션 / 실시간 알림**: `USER` / `DEPARTMENT` / `ALL` 멘션 Autocomplete, JWT 인증 Socket.IO 사용자별 Room(`user:{user_id}`), 실시간 알림 Bell/Dropdown, 단건/전체 읽음, 오프라인 재연결 REST 복구, 전체 미읽음 건수(`99+`)
- **채팅 / 채널 (Day 22–25)**: `channels`, `channel_members`, `messages`, `message_reactions` DB/ORM, Channel/Message/Thread/Reaction/Read REST API (`PATCH/DELETE /api/channels/{id}/messages/{msg_id}`, `GET/POST .../replies`, `PUT/DELETE .../reactions`, `PATCH /api/channels/{id}/read`, 마지막 멤버 탈퇴 시 자동 보관, `FOR SHARE`/`FOR UPDATE` 동시성 제어, PostgreSQL 기준 채널별 `unread_count`), `/chat` Slack 스타일 실시간 채팅 UI (인라인 메시지 수정/Soft Delete, 1단계 우측 스레드 패널, 8종 이모지 리액션, 공용 JWT Socket.IO `chat:message:new`/`updated`/`deleted`/`chat:thread:reply:new`/`chat:reaction:updated`/`chat:unread:updated`/`sync`/`chat:channel:removed`/`chat:read:updated`, 겹침 구간 `after_id` + 로드 메시지 `ids` 재연결 복구, 스마트 스크롤, Light/Dark Mode)
- **사용자 Presence (Day 26)**: `PresenceStore` Protocol + 원자적 `InMemoryPresenceStore` (Day 27 Redis 교체 대응), 다중 세션(SID) 기반 `ONLINE`/`OFFLINE` 전환, 마지막 세션 종료 시 UTC `users.last_seen_at` 영속화, `GET /api/presence`·`GET /api/presence/{user_id}` REST API, `presence:authenticated` Room `presence:updated` 실시간 이벤트, `PresenceProvider`·`PresenceIndicator` (`Header`, `ChannelMemberPanel`, `MessageItem`, 조회 불가 시 `UNKNOWN` 구분)
- **Backlog (미구현 메뉴)**: `/users`, `/departments` (사이드바 `준비 중` 표시 및 안내 페이지 연결)

## Tech Stack

- **Frontend**: React 19, TypeScript, Vite, React Router, Axios, Socket.IO Client, Vitest
- **Backend**: Python 3.13, FastAPI, SQLAlchemy 2, Pydantic, python-socketio, python-jose
- **Database**: PostgreSQL

## Repository Structure

```text
/frontend   # React + TypeScript + Vite
/backend    # FastAPI + SQLAlchemy + Socket.IO ASGI
/database   # PostgreSQL DDL & Seed SQL
/tests/e2e  # Multi-browser Headless Chrome E2E tests
/docs       # AGENTS.md, ROADMAP.md, DATABASE.md
```

## 핵심 업무 정책 (Day 21 확정)

### 이슈 상태 전이 규칙 (`ISSUE_STATUS`)
- `OPEN` → `IN_PROGRESS`, `HOLD`, `CLOSED`
- `IN_PROGRESS` → `OPEN`, `IN_REVIEW`, `RESOLVED`, `HOLD`
- `IN_REVIEW` → `IN_PROGRESS`, `RESOLVED`, `HOLD`
- `RESOLVED` → `CLOSED`, `IN_PROGRESS`, `OPEN` (재오픈 시 `resolved_at`/`closed_at` 초기화)
- `HOLD` → `OPEN`, `IN_PROGRESS`, `CLOSED`
- `CLOSED` → `OPEN` (`MANAGER` / `SYSTEM_ADMIN`만 재오픈 허용, 재오픈 시 `resolved_at`/`closed_at` 초기화)

### 역할별 권한 정책
| 기능 | `EMPLOYEE` | `DEVELOPER` | `MANAGER` / `SYSTEM_ADMIN` |
| --- | :---: | :---: | :---: |
| 이슈 조회 / 등록 / 일반 댓글 | O | O | O |
| 이슈 수정 (상태·담당자·우선순위) | X (`403`) | O (`CLOSED → OPEN` 제외) | O (전체) |
| 내부 메모(`is_internal`) 조회·작성·멘션 수신 | X (비노출/`403`/알림 제외) | O | O |
| `@all` 전체 멘션 | X (미노출/`403`) | X (미노출/`403`) | O |

### 결재 / 연차 동시성 제어
- Lock 획득 순서 고정: `approval_documents` → `approval_lines (sequence ASC, id ASC)` → `leave_balances` (`SELECT ... FOR UPDATE`)
- 최종 승인 시 `leave_balances` 조건부 원자 차감(`remaining_days >= days`)으로 중복 차감 및 음수 잔액 방지

## 로컬 개발 환경 설정 및 실행

### 1. 환경변수 준비
```bash
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env
```
- `backend/.env` 주요 변수:
  - `APP_ENV`: `development` 또는 `production` (`production`에서는 32자 이상 안전한 `JWT_SECRET_KEY` 필수)
  - `DATABASE_URL`: PostgreSQL 연결 문자열
  - `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`
  - `CORS_ORIGINS`: 쉼표 구분 허용 Origin 목록 (FastAPI 및 Socket.IO 공통 적용)
- `frontend/.env` 주요 변수:
  - `VITE_API_BASE_URL`: 백엔드 REST 기본 URL (기본값 `http://127.0.0.1:8000`)
  - `VITE_SOCKET_URL`: 선택적 Socket.IO URL 오버라이드 (미설정 시 `VITE_API_BASE_URL` 사용)

### 2. PostgreSQL 실행
```bash
docker start Relay
```

### 3. Backend 실행
```bash
cd backend
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 4. Frontend 실행
```bash
cd frontend
npm run dev
```

## 테스트 실행 방법

### Backend 통합 / 권한 / Socket.IO / 동시성 / 채팅 / Presence 테스트
PostgreSQL `Relay` 컨테이너가 실행 중이어야 하며, 테스트 생성 데이터는 종료 시 자동 정리됩니다 (`backend/tests/` 8개 스위트, 47개 테스트).
```bash
cd backend
.venv/bin/python -m compileall -q app tests
.venv/bin/python -m unittest discover -s tests -v
```

### Frontend 단위 테스트 / 정적 검사 / 빌드
`vitest` 7개 테스트 파일(38개 테스트), ESLint, TypeScript + Vite Build를 실행합니다.
```bash
cd frontend
npm test
npm run lint
npm run build
```

### 다중 브라우저 E2E 테스트
PostgreSQL `Relay` 컨테이너 실행 및 Google Chrome 설치(`CHROME_BIN`으로 경로 지정 가능)가 필요합니다.
```bash
# 기존 MVP 통합 E2E (연차/결재/이슈/멘션/알림/권한/회귀)
backend/.venv/bin/python tests/e2e/test_mvp_e2e.py

# 채팅 UI & 채널 관리 E2E (공개/비공개 채널, 초대/탈퇴, 페이지네이션, 읽음 위치, Light/Dark)
backend/.venv/bin/python tests/e2e/test_chat_ui_e2e.py

# 실시간 채팅 Socket.IO E2E (3브라우저 양방향 수신, 채널 격리, 미읽음 배지, 오프라인 재연결 복구, 강퇴 차단, 공용 소켓 알림 회귀)
backend/.venv/bin/python tests/e2e/test_realtime_chat_e2e.py

# 채팅 고급 기능 E2E (메시지 수정/Soft Delete, 스레드 답글, 이모지 리액션, 오프라인 변경 재연결 복구, 비공개·강퇴 격리)
backend/.venv/bin/python tests/e2e/test_chat_advanced_e2e.py

# 사용자 Presence E2E (기본 ONLINE/OFFLINE+Last Seen, 다중 세션 유지/종료, 네트워크 단절 heartbeat 감지 및 재연결 복구, 기존 기능 공존)
backend/.venv/bin/python tests/e2e/test_presence_e2e.py
```

## 남은 기술부채 및 Day 27 Redis 전환 계획
- **Day 27 Redis 전환 대상**: `InMemoryPresenceStore` → `RedisPresenceStore` (`PresenceStore` Protocol 구현체 교체), `socketio.AsyncServer` → `AsyncRedisManager` 연동
- **분산 환경 추가 해결 과제**: 인스턴스 비정상 종료(SIGKILL/OOM) 시 잔존 SID 정리용 Redis TTL/heartbeat 갱신 전략, 멀티 노드 간 원자적 `ONLINE`/`OFFLINE` 전환(Lua 스크립트 또는 Redis 트랜잭션), `last_seen_at` 단조 증가 보장
- **단일 프로세스 Presence 제한사항**: 네트워크 단절 시 `SOCKETIO_PING_INTERVAL`+`SOCKETIO_PING_TIMEOUT` 범위 내 감지 지연 발생, 서버 비정상 종료 시 `disconnect` 핸들러 미실행으로 정확한 종료 시각(`last_seen_at`) 기록 불가 (단, 재시작 시 인메모리 스토어 초기화로 오래된 `ONLINE` 영구 잔존은 방지)
- Refresh Token 및 Token Rotation 도입, `HttpOnly; Secure; SameSite` 쿠키 저장 및 서버 측 토큰 폐기 정책 검토
- Socket.IO 장기 연결 중 사용자 비활성화 및 토큰 만료 즉시 감지 강화
- 재연결 복구 보장 범위: 현재 화면에 로드된 메시지(`ids` 동기화) + 열린 스레드 + 5건 겹침 `after_id` 신규 메시지만 자동 동기화하며, 미로드 과거 페이지의 변경 사항은 해당 페이지 진입 시 REST로 조회됨
- `passlib 1.7.4` + `bcrypt 4.3` 버전 조회 경고 정리
