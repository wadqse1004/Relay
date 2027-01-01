# Relay

사내 통합 업무 플랫폼 (1차 MVP 완료).

## 주요 기능 (MVP)

- **인증 / 권한**: JWT Access Token 인증(`POST /api/auth/login`, `GET /api/auth/me`), `AuthContext` / `ProtectedRoute`, 역할(`roles`, `user_roles`) 기반 서버 권한 제어
- **연차 / 전자결재**: 연차 잔액 조회, 휴가 신청, 순차 결재함 조회, 승인/반려, PostgreSQL Row-Level Lock 기반 동시성·원자성 보장
- **이슈 관리**: 이슈 등록, 동적 공통코드 필터/조회, `PATCH /api/issues/{issue_id}` 상태·담당자·우선순위 변경, 상태 전이 규칙 및 `issue_histories` 변경 이력, 댓글 및 내부 메모(`is_internal`)
- **멘션 / 실시간 알림 및 알림 UX (Day 19–21, 28-B)**: `USER` / `DEPARTMENT` / `ALL` 멘션 Autocomplete, JWT 인증 Socket.IO 사용자별 Room(`user:{user_id}`), 실시간 알림 Bell/Dropdown, 단건/전체 읽음, 오프라인 재연결 REST 복구, 전체 미읽음 건수(`99+`), Python stdlib 합성 Relay 전용 알림음 3종(`relay-classic.wav`, `relay-soft.wav`, `relay-digital.wav`), 화면 우측 하단 Toast Notification(최대 3건 스택 + bounded 큐, Hover/Focus 일시정지, 클릭 시 읽음+딥링크, PRIVATE 원문 비노출), 사용자별 알림 설정 모달(`localStorage` 격리 영속화·탭 동기화·미리 듣기), 동일 브라우저 프로필 다중 탭 중복 알림 방지(`navigator.locks` + `focused > visible > fallback` 대표 탭 선출)
- **채팅 / 채널 (Day 22–25, 28-A)**: `channels`, `channel_members`, `messages`, `message_reactions` DB/ORM, Channel/Message/Thread/Reaction/Read/Mention REST API (`PATCH/DELETE /api/channels/{id}/messages/{msg_id}`, `GET/POST .../replies`, `PUT/DELETE .../reactions`, `PATCH /api/channels/{id}/read`, `GET /api/channels/{id}/mention-targets`, 마지막 멤버 탈퇴 시 자동 보관, `FOR SHARE`/`FOR UPDATE` 동시성 제어, PostgreSQL 기준 채널별 `unread_count`, 서버 authoritative `parent_reply_count`), `/chat` Slack 스타일 실시간 채팅 UI (인라인 메시지 수정/Soft Delete, 1단계 우측 스레드 패널, 8종 이모지 리액션, `@사용자`/`@부서`/`@all` 채널 멘션 자동완성·강조·실시간 알림·채널/스레드 딥링크, 공용 JWT Socket.IO, 겹침 구간 `after_id` + 로드 메시지 `ids` 재연결 복구, 스마트 스크롤, Light/Dark Mode)
- **사용자 Presence 및 조회 전용 디렉터리 (Day 26–28-A)**: `PresenceStore` Protocol (`InMemoryPresenceStore` / Lua Script 기반 `RedisPresenceStore`), `RelayAsyncRedisManager(socketio.AsyncRedisManager)` 기반 멀티 인스턴스 실시간 채팅·알림·Presence 공유, 원격 강퇴 브로드캐스트 + 수신 노드 `_handle_emit` DB 권한 최종 재검증, ZSET 만료 인덱스 + `sid_meta` + Heartbeat TTL 갱신 + 주기적 고아 세션 Sweeper(`SIGKILL` 복구), 조건부 단조 `users.last_seen_at` 영속화, Redis 장애 시 split-brain 방지(`503` / `UNKNOWN`) 및 복구 자동 재등록, `PresenceProvider`·`PresenceIndicator` (`Header`, `ChannelMemberPanel`, `MessageItem`), `/users` 조회 전용 사용자 목록(`GET /api/users/directory`, 실시간 ONLINE/OFFLINE/UNKNOWN·Last Seen 상대시간+정확시각 Tooltip·검색/필터)
- **Backlog (미구현 메뉴)**: `/departments` (사이드바 `준비 중` 표시 및 안내 페이지 연결), `/users` 등록·수정·삭제 CRUD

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
/scripts    # Asset generation scripts (Relay notification WAV sounds)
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

### 2. PostgreSQL 및 Redis 실행
```bash
docker start Relay
# 분산 Presence / Socket.IO 모드 사용 시 (Redis 7.4.2-alpine, 127.0.0.1:6379, 휘발성 모드)
docker compose -f docker-compose.redis.yml up -d
docker exec Relay-Redis redis-cli ping
```

### 3. Backend 실행 (단일 InMemory 모드 vs 멀티 인스턴스 Redis 모드)
```bash
# 단일 서버 (기본 InMemory 모드)
cd backend
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# 멀티 인스턴스 (Redis 모드 — 터미널 2개에서 각각 실행)
PRESENCE_STORE_BACKEND=redis SOCKETIO_MANAGER_BACKEND=redis INSTANCE_ID=node-a \
  .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000

PRESENCE_STORE_BACKEND=redis SOCKETIO_MANAGER_BACKEND=redis INSTANCE_ID=node-b \
  .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8001
```

### 4. Frontend 실행
```bash
cd frontend
npm run dev
```

## 테스트 실행 방법

### Backend 통합 / 권한 / Socket.IO / 동시성 / 채팅 / Presence / Redis 분산 / 안정화 / UAT 테스트
PostgreSQL `Relay` 및 Redis `Relay-Redis` 컨테이너가 실행 중이어야 하며, 테스트 생성 데이터 및 테스트 전용 Redis Key Prefix는 종료 시 자동 정리됩니다 (`backend/tests/` 13개 스위트, 69개 테스트).
```bash
cd backend
.venv/bin/python -m compileall -q app tests
# 전체 테스트 (기존 67개 + Day 28-B WAV 음원 무결성 2개)
.venv/bin/python -m unittest discover -s tests -v

# Redis 분산, 안정화, UAT 회귀 및 알림음 자산 테스트만 개별 실행
.venv/bin/python -m unittest tests/test_redis_presence.py tests/test_distributed_socketio.py tests/test_stabilization_and_security.py tests/test_uat_feedback.py tests/test_notification_sound_assets.py -v
```

### Frontend 단위 테스트 / 정적 검사 / 빌드
`vitest` 12개 테스트 파일(66개 테스트), ESLint, TypeScript + Vite Build(라우트 기반 `React.lazy` 코드 스플리팅 적용, 메인 번들 `465 kB` / 500 kB 경고 0건)를 실행합니다.
```bash
cd frontend
npm test
npm run lint
npm run build
```

### 다중 브라우저 E2E 테스트
PostgreSQL `Relay`, Redis `Relay-Redis`(분산 E2E), Docker(격리 Redis 장애 복구 테스트) 및 Google Chrome 설치(`CHROME_BIN`으로 경로 지정 가능)가 필요합니다.
```bash
# 알림 UX 통합 E2E (Day 28-B: 3종 WAV 정적 제공, 채팅/스레드/이슈 Toast+알림음 딥링크, 설정 모달·미리듣기·새로고침 유지, 동일 프로필 다중 탭 중복 방지·인계, Redis 장애 복구 과거 알림 무알림, 계정 격리·PRIVATE 보호)
backend/.venv/bin/python tests/e2e/test_notification_ux_e2e.py

# UAT 피드백 통합 E2E (Day 28-A: 스레드 답글 수 1개 정확성, 채팅 멘션·딥링크·강퇴 격리, /users 디렉터리·Last Seen, 미읽음, 다중 탭 교차 노드 Presence)
backend/.venv/bin/python tests/e2e/test_uat_feedback_e2e.py

# 통합 협업 및 Redis 장애 무새로고침 복구 E2E (Day 28: 직원·개발자·관리자 전 업무 흐름 + 2-Backend/격리 Redis stop/start 복구 + 계정 격리)
backend/.venv/bin/python tests/e2e/test_collaboration_integration_e2e.py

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

# 멀티 인스턴스 분산 E2E (Backend 8000/8001 + Frontend 5173/5174 + Chrome 2세션: 교차 노드 Presence/채팅/알림/원격 강퇴/SIGKILL 고아 정리)
backend/.venv/bin/python tests/e2e/test_distributed_e2e.py
```

## 분산 아키텍처 기술 선택 (Day 27)
- **Redis 도입 이유 및 PostgreSQL과 책임 분리**: 다중 백엔드 인스턴스 간 휘발성 접속 세션(Presence) 공유와 서버 간 Socket.IO 이벤트 중계는 메모리 속도·TTL 관리에 특화된 Redis가 담당하고, 업무 데이터(이슈·결재·메시지·멤버십·`users.last_seen_at`)의 영속 Source of Truth는 PostgreSQL이 유지한다.
- **Redis Pub/Sub vs Redis Streams 트레이드오프**: 실시간 알림/채팅/Presence 팬아웃에는 `python-socketio` `AsyncRedisManager`와 자연스럽게 통합되고 지연이 낮은 Redis Pub/Sub(at-most-once)를 선택했다. Pub/Sub는 오프라인/장애 중 유실된 이벤트를 재전달하지 않으므로(Redis Streams/Consumer Group과의 트레이드오프), 클라이언트는 재연결 시 PostgreSQL 기반 REST API(`after_id` + `ids` + `/api/notifications` + `/api/presence`)로 최종 정합성을 복구한다.
- **Redis Key 설계 및 TTL/Sweeper 정책**: `{prefix}:presence:session:{sid}`(HASH, `PEXPIRE=TTL*2`), `sid_meta`(HASH, `sid -> "{uid}|{inst}"`, session HASH 물리 만료 시 고아 인덱스 정리 보장), `user:{uid}:sessions`(SET), `online`(SET), `instance:{inst}`(SET), `expiry`(ZSET, score=`expires_at_ms`), `rev:{uid}`(STRING), `generation`(STRING, `SETNX` 기반 Redis 재시작 세대 구분자). Set 내부 개별 SID 자동 만료 불가 및 HASH 선만료 문제를 해결하기 위해 `expiry` ZSET + `sid_meta` + 주기적 Heartbeat 갱신(`15s`) + Sweeper(`10s`, 기본 TTL `45s`, `online` SET 자체 치유 포함)를 결합했다.
- **Lua Script 선택 이유**: Redis 단일 스레드에서 서버 `TIME`과 함께 세션 등록/제거/갱신/만료 정리, `revision` 증가 및 `generation` 발급을 원자적으로 실행하여 다중 인스턴스 동시 접속·종료·정리 경쟁과 호스트 시계 오차·Redis 재시작 세대 역전을 원천 차단했다.
- **분산 Room 접근 제어**: 강퇴 커밋 후 `relay_evict_user_channel` 제어 메시지를 원격 노드에 전파할 뿐만 아니라, 모든 노드의 `RelayAsyncRedisManager._handle_emit`에서 로컬 소켓 전달 직전 PostgreSQL 활성 멤버십과 JWT 만료 여부를 최종 재검증하여 Pub/Sub 경쟁 조건으로 인한 비멤버 이벤트 유출을 차단한다. (단, 이미 네트워크로 송신된 이벤트의 사후 회수는 불가하며, 강퇴 커밋 이후 생성되는 신규 이벤트 차단을 보장한다.)
- **Redis 장애 및 복구 정책 (Day 27–28)**: Redis 모드에서 장애 발생 시 `InMemoryPresenceStore`로 자동 폴백하지 않아 split-brain을 방지한다. `GET /api/presence`는 `503`을 반환하고 연결된 클라이언트에 `presence:status {available: false, scope: "realtime"}`를 전송해 `UNKNOWN`으로 표시하며, PostgreSQL 업무 REST API는 그대로 유지된다. Redis 복구 시 Heartbeat 루프가 유효 로컬 세션을 재등록하고 `available: true`를 전파하면, Frontend는 **브라우저 새로고침 없이** `PresenceProvider`(Snapshot), `ChatPage`(authoritative 최신 페이지 + `after_id` 브리징 + 로드 메시지 `ids` 재동기화 + 열린 스레드 + 강퇴 감지), `useNotifications`(알림 목록 및 `unread_count`)를 단일 in-flight 가드로 자동 복구한다.
- **Last Seen 정합성 정책**: 마지막 유효 세션 종료 또는 TTL 만료 감지 시각(Redis 서버 `TIME`, `SIGKILL` 시에는 실제 종료 시각이 아닌 만료 감지 시각)을 `WHERE last_seen_at IS NULL OR last_seen_at < :ts` 조건부 단조 `UPDATE`(실패 시 1회 재시도)로 저장한다. Redis 전이와 PostgreSQL `UPDATE`는 단일 분산 트랜잭션이 아니므로 DB 재시도까지 실패하거나 전이 직후 프로세스가 강제 종료되면 Last Seen이 일시 누락·지연될 수 있으며, 다음 정상/만료 종료 시 최신 시각으로 수렴한다.
- **향후 Day 29 Docker / Nginx Load Balancer 전제 조건**:
  - Socket.IO `polling` → `websocket` 업그레이드 핸드셰이크를 위해 Nginx `Upgrade`/`Connection` 헤더 전달 및 Sticky Session(`ip_hash` 또는 쿠키 기반, 혹은 WebSocket 전용 transport) 설정 필요.
  - 컨테이너 간 시간 정합성을 위해 Backend/PostgreSQL 컨테이너에 `TZ=UTC` 통일 권장 (`database/ddl/001~007.sql` + `database/seed/001~007.sql` 순차 초기화).
  - 운영 환경(`APP_ENV=production`)에서는 32자 이상의 안전한 `JWT_SECRET_KEY` 및 실제 도메인 기준 `CORS_ORIGINS` 설정 필수.

## 남은 기술부채 및 운영 배포 전 필수 검토 항목
- **[운영 배포 차단 보안 항목]** Refresh Token 및 Token Rotation 도입, `localStorage` JWT 저장 대신 `HttpOnly; Secure; SameSite` 쿠키 인증(CSRF 방어 포함) 및 로그아웃/비활성화 시 서버 측 토큰 폐기 정책(Blacklist/Revocation)
- 단일 Redis 인스턴스 SPOF (운영 고가용성 구성 시 Redis Sentinel/Cluster 검토)
- Redis 장애 중 Pub/Sub로 유실된 실시간 이벤트는 복구 후 클라이언트 REST 재동기화로 보완됨 (Transactional Outbox / Streams 미도입)
- 재연결 복구 보장 범위: 현재 화면에 로드된 메시지(`ids` 동기화) + 열린 스레드 + 최신 30건 윈도우(`mode="redis"`) 및 5건 겹침 `after_id` 신규 메시지만 자동 동기화하며, 미로드 과거 페이지의 변경 사항은 해당 페이지 진입 시 REST로 조회됨
- 백엔드 업무 타임스탬프(`datetime.now()` naive 로컬)와 `users.last_seen_at`(naive UTC) 간 타임존 정책 통일 (Day 29 컨테이너 `TZ=UTC` 적용 권장)
- `passlib 1.7.4` + `bcrypt 4.3` 버전 조회 경고 정리 및 Day 30 CI 전용 격리 테스트 DB 분리 구성
