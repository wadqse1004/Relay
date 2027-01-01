# MVP Phase 1

## Day 1

- [x] 프로젝트 기본 폴더 구조 생성
- [x] Git 초기화
- [x] README 생성
- [x] AGENTS.md 생성
- [x] docs 기본 구조 생성
- [x] docs/ROADMAP.md 생성
- [x] docs/DATABASE.md 생성
- [x] docs/API.md 생성
- [x] docs/ARCHITECTURE.md 생성

## Day 2

- [x] PostgreSQL Docker 컨테이너 실행
- [x] relay 데이터베이스 생성
- [x] Master 테이블 DDL 작성
- [x] departments 테이블 생성
- [x] users 테이블 생성
- [x] code_groups 테이블 생성
- [x] common_codes 테이블 생성
- [x] roles 테이블 생성
- [x] user_roles 테이블 생성
- [x] applications 테이블 생성
- [x] PK / FK / UNIQUE / INDEX 구성
- [x] Master Seed Data 작성
- [x] 테스트 사용자 / 부서 / 역할 데이터 입력
- [x] PostgreSQL 데이터 조회 검증

## Day 3

- [x] Python 가상환경 생성
- [x] FastAPI 기본 프로젝트 생성
- [x] PostgreSQL 연결 설정
- [x] SQLAlchemy 설정
- [x] Pydantic Settings 환경변수 구성
- [x] Alembic 패키지 설치
- [x] `/health` API 구현
- [x] PostgreSQL 연결 상태 확인
- [x] FastAPI Swagger 확인

## Day 4

- [x] User / Department SQLAlchemy Model 생성
- [x] Pydantic Response Schema 생성
- [x] Repository 계층 구현
- [x] Service 계층 구현
- [x] Router 계층 구현
- [x] DB Session 의존성 주입 (`Depends`)
- [x] GET `/api/users`
- [x] GET `/api/users/{user_id}`
- [x] GET `/api/departments`
- [x] PostgreSQL Seed Data 조회 테스트

## Day 5

- [x] 인증 관련 패키지 설치
- [x] JWT 환경변수 설정
- [x] 비밀번호 해싱 및 검증 함수 구현
- [x] 테스트 계정 비밀번호 해시 적용
- [x] 이메일 기반 사용자 조회 기능
- [x] Auth Request / Response Schema 생성
- [x] 로그인 Service 및 Router 구현
- [x] POST `/api/auth/login`
- [x] JWT Access Token 발급 테스트
- [x] React + TypeScript + Vite 프로젝트 생성
- [x] ESLint 초기 설정

## Day 6

- [x] React Router 설치
- [x] Axios 설치
- [x] 공통 API Client 생성
- [x] LoginPage 구현
- [x] 로그인 API 연동
- [x] JWT localStorage 저장
- [x] MainLayout 구현
- [x] Header 컴포넌트 구현
- [x] Sidebar 컴포넌트 구현
- [x] DashboardPage 생성
- [x] Router 및 Outlet 구성
- [x] FastAPI CORS 설정
- [x] 로그인 후 Dashboard 이동
- [x] 로그아웃 기능 구현
- [x] 비로그인 사용자 `/login` 리다이렉트
- [x] 새로고침 후 로그인 상태 유지 확인

## Day 7 — Frontend Polish

- [x] Relay 브랜드 이미지 추가
- [x] Light Mode용 Relay 로고 추가
- [x] Dark Mode용 Relay 로고 추가
- [x] Relay Symbol / App Icon 추가
- [x] Favicon 변경
- [x] 브라우저 Title 변경
- [x] LoginPage Relay 브랜딩 적용
- [x] Sidebar Relay 로고 적용
- [x] 로그인 아이디 저장 기능
- [x] 저장된 이메일 자동 불러오기
- [x] 기본 테스트 비밀번호 제거
- [x] Light / Dark 테마 구현
- [x] ThemeContext 생성
- [x] ThemeProvider 생성
- [x] useTheme Custom Hook 생성
- [x] CSS Variables 기반 공통 테마 구성
- [x] 테마 localStorage 저장 및 복원
- [x] 테마별 Relay 로고 자동 변경
- [x] LoginPage 테마 적용
- [x] Dashboard / Layout 테마 적용
- [x] 새로고침 후 테마 유지 확인

## Day 8 — Approval Database & Basic API

- [x] 전자결재 공통코드 Seed 추가
- [x] `approval_documents` 테이블 생성
- [x] `approval_lines` 테이블 생성
- [x] `approval_histories` 테이블 생성
- [x] 결재 관련 FK / INDEX 구성
- [x] ApprovalDocument SQLAlchemy Model 생성
- [x] ApprovalLine SQLAlchemy Model 생성
- [x] ApprovalHistory SQLAlchemy Model 생성
- [x] Approval Request / Response Schema 생성
- [x] Approval Repository 구현
- [x] 공통코드 ID 조회 기능 구현
- [x] Repository `flush()` 기반 저장 구조 적용
- [x] Approval Service 구현
- [x] 결재문서 / 결재선 / 이력 단일 Transaction 처리
- [x] 실패 시 Rollback 처리
- [x] POST `/api/approvals` 구현
- [x] Swagger 결재문서 생성 테스트
- [x] DBeaver에서 결재문서 1건 / 결재선 2건 / 이력 1건 저장 확인

## Day 9 — Leave Request & Approval API

- [x] `leave_requests` 테이블 생성
- [x] `leave_balances` 테이블 생성
- [x] `leave_adjustments` 테이블 생성
- [x] 휴가 유형 공통코드 `LEAVE_TYPE` 추가
- [x] 연차 / 오전반차 / 오후반차 / 병가 / 기타 Seed 추가
- [x] LeaveRequest SQLAlchemy Model 생성
- [x] LeaveBalance SQLAlchemy Model 생성
- [x] LeaveAdjustment SQLAlchemy Model 생성
- [x] ORM Metadata 등록
- [x] Leave Request / Response Schema 생성
- [x] Leave Repository 구현
- [x] 연차 잔액 조회 기능 구현
- [x] 연차 신청 생성 API 구현
- [x] 연차 신청 시 전자결재 문서 자동 생성
- [x] 결재선 자동 생성
- [x] 상신 이력 자동 생성
- [x] 연차 신청 / 결재문서 / 결재선 / 이력 단일 Transaction 처리
- [x] 승인 API 구현
- [x] 반려 API 구현
- [x] 결재선 순서(sequence) 검증
- [x] 1차 승인 후 문서 PENDING 유지 확인
- [x] 최종 승인 후 문서 APPROVED 변경 확인
- [x] 승인 이력 누적 확인
- [x] 최종 승인 시 연차 사용일수 / 잔여일수 갱신
- [x] DBeaver를 통한 데이터 검증
- [x] MainLayout 구조 개선
- [x] Sidebar가 Header 영역까지 이어지도록 레이아웃 수정

## Day 10 — Leave UI

- [x] 연차 잔액 조회 API 추가
- [x] LeaveBalance Response Schema 생성
- [x] 프론트 Leave 타입 정의
- [x] 프론트 Leave API 모듈 생성
- [x] LeavePage 생성
- [x] 총 연차 / 사용 연차 / 잔여 연차 카드 구현
- [x] 연차 신청 폼 구현
- [x] 휴가 유형 선택 UI 구현
- [x] 시작일 / 종료일 입력 구현
- [x] 사용 일수 입력 구현
- [x] 사유 입력 구현
- [x] 1차 / 2차 결재자 선택 구현
- [x] 중복 결재자 선택 방지
- [x] POST `/api/leaves` 연동
- [x] 연차 신청 성공 메시지 처리
- [x] 연차 신청 후 잔액 재조회
- [x] 내 연차 신청 목록 조회 API 구현
- [x] 결재 상태 포함 신청 목록 조회
- [x] 신청 목록 프론트 연동
- [x] PENDING / APPROVED / REJECTED 상태 표시
- [x] 신청 후 연차 목록 자동 갱신
- [x] React Effect 경고 정리
- [x] Sidebar 연차 메뉴 연결
- [x] Light / Dark 테마에서 LeavePage 동작 확인

## Day 11 — Approval Inbox & Approve / Reject UI

- [x] 결재함 조회 API 구현
- [x] 결재자별 대기 문서 조회
- [x] 현재 결재 순서(sequence)에 해당하는 문서만 노출
- [x] 이전 결재자 미처리 문서 inbox 제외
- [x] 신청자 이름 조회를 위한 User Join 추가
- [x] 결재함 응답에 신청자 이름 포함
- [x] 휴가 문서 상세 조회를 위한 LeaveRequest Join 추가
- [x] 휴가 유형 / 시작일 / 종료일 / 사용일수 / 사유 응답 추가
- [x] ApprovalInboxPage 생성
- [x] 결재 대기 목록 UI 구현
- [x] 문서 선택 기능 구현
- [x] 결재 상세 정보 표시
- [x] 신청자 이름 표시
- [x] 휴가 상세 정보 표시
- [x] 결재 의견 입력 UI 구현
- [x] 승인 API 프론트 연동
- [x] 반려 API 프론트 연동
- [x] 승인 / 반려 후 결재함 자동 갱신
- [x] 1차 승인 후 2차 결재함 노출 확인
- [x] 최종 승인 후 문서 APPROVED 확인
- [x] 최종 승인 후 연차 잔액 차감 확인
- [x] 반려 후 문서 REJECTED 확인
- [x] React Effect 경고 정리

## Day 12 — Issue Database

- [x] `issues` 테이블 DDL 작성 및 생성
- [x] `issue_comments` 테이블 DDL 작성 및 생성
- [x] `issue_histories` 테이블 DDL 작성 및 생성
- [x] `issue_attachments` 테이블 DDL 작성 및 생성
- [x] Issue 관련 FK / UNIQUE / INDEX 구성
- [x] `ISSUE_TYPE` 공통코드 Seed 추가 (`BUG`, `IMPROVEMENT`, `FEATURE`, `INQUIRY`)
- [x] `ISSUE_STATUS` 공통코드 Seed 추가 (`OPEN`, `IN_PROGRESS`, `IN_REVIEW`, `RESOLVED`, `CLOSED`, `HOLD`)
- [x] `ISSUE_PRIORITY` 공통코드 Seed 추가 (`LOW`, `MEDIUM`, `HIGH`, `URGENT`)
- [x] `Application` SQLAlchemy Model 생성
- [x] `Issue` SQLAlchemy Model 생성
- [x] `IssueComment` SQLAlchemy Model 생성
- [x] `IssueHistory` SQLAlchemy Model 생성
- [x] `IssueAttachment` SQLAlchemy Model 생성
- [x] `app/models/__init__.py` ORM Metadata 등록
- [x] 테스트용 Issue / Comment / History / Attachment Seed 작성 (`005_issue_test_seed.sql`)
- [x] PostgreSQL 스키마 / Seed / JOIN / ORM 조회 검증

## Day 13 — Issue API & Basic Filtering

- [x] `approval_service.py` 비-휴가 결재문서 최종 승인 시 `balance` 참조 버그 수정 및 회귀 검증
- [x] Issue Pydantic Schema 생성 (`IssueCreate`, `IssueUpdate`, `IssueListResponse`, `IssueDetailResponse`)
- [x] Issue Repository 구현 (`flush()` 기반 Issue/History 추가, 공통코드/사용자/애플리케이션 조회)
- [x] Issue 목록 단일 및 복수 조건 조합 필터 구현 (`status`, `issue_type`, `priority`, `assignee_id`, `reporter_id`, `application_id`)
- [x] Issue Service 구현 (이슈 번호 생성, 기본 상태 `OPEN`, 공통코드 및 사용자/애플리케이션 검증)
- [x] Issue 생성 시 `issue_histories` `CREATE` 이력 단일 Transaction 처리 및 실패 시 Rollback
- [x] POST `/api/issues` 구현
- [x] GET `/api/issues` 구현 (공통코드 `code` 기반 Query Parameter 필터)
- [x] GET `/api/issues/{issue_id}` 구현 (미존재 시 404)
- [x] FastAPI Router 등록 (`main.py`) 및 OpenAPI 확인
- [x] BUG / FEATURE 생성, 단일·복수 필터, 404/400 예외, PostgreSQL/ORM `CREATE` 이력 검증

## Day 14 — Issue Create & List UI

- [x] 최소 조회 전용 `GET /api/applications` API 추가 (`Router → Service → Repository → DB`)
- [x] 프론트엔드 Issue 타입 정의 (`frontend/src/types/issue.ts`)
- [x] 프론트엔드 Issue API 모듈 구현 (`createIssue`, `getIssues`, `getIssue`, `getIssueUsers`, `getIssueApplications`)
- [x] `IssuesPage` 이슈 등록 폼 구현 (프로그램, 유형, 우선순위, 담당자 선택, 완료 예정일, 제목, 설명)
- [x] `IssuesPage` 이슈 목록 테이블 구현 (이슈 번호, 유형, 제목, 상태, 우선순위, 프로그램, 등록자, 담당자, 등록일)
- [x] 상태 / 유형 / 우선순위 / 담당자 단일 및 복수 필터 연동 및 필터 초기화 구현
- [x] 이슈 등록 후 목록 자동 재조회 및 성공/오류 메시지 처리
- [x] Router(`/issues`) 및 Sidebar(`이슈 관리`) 메뉴 연결
- [x] Light / Dark 테마 CSS 변수 기반 스타일 적용
- [x] ESLint / TypeScript / Vite Build 및 헤드리스 Chrome E2E 연동 검증

## Day 15 — Issue Detail, Comments & History

- [x] 최소 조회 전용 `GET /api/common-codes/{group_code}` API 추가 (`Router → Service → Repository → DB`)
- [x] `LeavePage.tsx` `LEAVE_TYPE` DB PK 하드코딩 제거 (`GET /api/common-codes/LEAVE_TYPE` 동적 조회) 및 연차 신청 회귀 검증
- [x] Issue Comment / History Pydantic Schema 추가 (`IssueCommentCreate`, `IssueCommentResponse`, `IssueHistoryResponse`)
- [x] Issue Comment / History Repository 구현 (`flush()` 기반 저장, `created_at ASC, id ASC` 정렬 JOIN 조회)
- [x] Issue Comment / History Service 구현 (미존재 이슈 404, 빈 댓글/미존재 사용자 검증, 단일 Transaction `commit`/`rollback`)
- [x] POST `/api/issues/{issue_id}/comments`, GET `/api/issues/{issue_id}/comments` 구현
- [x] GET `/api/issues/{issue_id}/histories` 구현 (`action`, `actor_name`, `before_value`, `after_value`, `comment`, `created_at`)
- [x] `IssueDetailPanel` 구현 및 `IssuesPage` 행 선택 상세 패널 연결 (12개 상세 항목 표시)
- [x] 상세 패널 내 댓글 목록 조회 / 신규 댓글 등록 / 자동 재조회 구현
- [x] 상세 패널 내 변경 이력 리스트(`CREATE` 등 action, actor, 변경 전/후 값, 시간) 표시
- [x] Light / Dark 테마 스타일 적용, ESLint / TypeScript / Vite Build / `py_compile` 및 E2E 검증

## Day 16 — Mention Foundation

- [x] `users` / `departments` 기존 DB·ORM 구조 확인 (신규 DB 테이블 없이 기반 설계)
- [x] Mention Pydantic Schema 정의 (`MentionTargetType`, `MentionTargetItem`, `MentionInput`)
- [x] Mention Repository 구현 (활성 사용자/부서 검색, 부서별·전체 활성 사용자 ID 조회)
- [x] Mention Service 구현 (`search_mention_targets`, `deduplicate_mentions`, `resolve_mention_recipients`)
- [x] Recipient Resolution 규칙 구현 (`USER` / `DEPARTMENT` / `ALL`, 작성자 제외, 비활성 사용자 제외, 중복 제거)
- [x] GET `/api/mentions/targets` API 구현 (`q`, `current_user_id`, `limit`) 및 Router 등록
- [x] POST `/api/issues/{issue_id}/comments` 구조화 `mentions[]` 연동 및 기존 요청 하위 호환 유지
- [x] 프론트엔드 Mention 타입 및 API 모듈 구현 (`types/mention.ts`, `api/mention.ts`)
- [x] `IssueDetailPanel` 댓글 `@` Autocomplete UI 구현 (`USER` / `DEPARTMENT` / `ALL` 구분, 마우스·키보드 탐색, 구조화 `mentions[]` 전송)
- [x] Light / Dark 테마 스타일 적용, Validation/Resolution 9종 테스트 및 헤드리스 Chrome E2E 검증

## Day 17 — Notification DB & API

- [x] `notifications` 테이블 DDL 작성 및 생성 (`database/ddl/005_notification.sql`)
- [x] `NOTIFICATION_TYPE` 공통코드 그룹 및 `ISSUE_MENTION` 코드 Seed 추가 (`database/seed/006_notification_seed.sql`)
- [x] `Notification` SQLAlchemy Model 생성 및 `app/models/__init__.py` 등록
- [x] Mention → Notification 생성 단일 Transaction 연동 (`issue_service` → `mention_service` → `notification_service`)
- [x] Notification Pydantic Schema / Repository / Service / Router 구현 (`Router → Service → Repository → DB`)
- [x] GET `/api/notifications` 구현 (`recipient_id`, `unread_only`, `limit`, 최신순 정렬)
- [x] PATCH `/api/notifications/{notification_id}/read` 구현 (본인 검증 403, 멱등 읽음 처리, `read_at` 기록)
- [x] PATCH `/api/notifications/read-all` 구현 (수신자 미읽음 알림 전체 읽음 처리)
- [x] 프론트엔드 최소 Notification 타입 및 API 모듈 준비 (`types/notification.ts`, `api/notification.ts`)
- [x] Mention 알림 생성 8종, 강제 실패 트랜잭션 롤백, Notification API 및 정적 검사 검증
- [x] `docs/DATABASE.md` Notification Domain 반영

## Day 18 — Realtime Notification Transport (Socket.IO)

- [x] `python-socketio` (Backend) 및 `socket.io-client` (Frontend) 의존성 추가
- [x] Socket.IO ASGI 서버 구현 (`backend/app/core/socketio_server.py`) 및 `app/main.py` 통합 (`ASGIApp`)
- [x] 연결 시 `auth.user_id` 검증 (미존재/비활성 사용자 거부) 및 `user:{user_id}` Room join / disconnect 로깅
- [x] DB Transaction과 실시간 전송 분리 (`issue_service` `db.commit()` 이후 best-effort `notification:new` emit)
- [x] emit 실패 시 로깅만 수행하고 커밋된 DB 트랜잭션은 롤백하지 않도록 격리
- [x] 프론트엔드 Socket.IO 클라이언트 모듈 구현 (`frontend/src/api/socket.ts`, StrictMode/HMR 중복 연결·리스너 방어)
- [x] 다중 사용자 연결/거부, `USER`/`DEPARTMENT`/`ALL`/중복 실시간 수신 격리, 오프라인·실패 복원력, 기존 REST 및 정적 검사 검증

## Day 19 — Realtime Notification UI

- [x] REST(`VITE_API_BASE_URL`) 및 Socket(`VITE_SOCKET_URL` fallback `API_BASE_URL`) 서버 URL 환경변수 통일
- [x] `useNotifications` Custom Hook 구현 (초기 REST 로드, Socket `notification:new` 실시간 수신, `notification.id` 기준 dedupe 및 REST/Socket 병합)
- [x] `NotificationBell` 컴포넌트 구현 (인라인 SVG Bell, unread badge 0 숨김 / 99+ 제한, Dropdown 목록)
- [x] 단건 읽음 처리(`PATCH /api/notifications/{id}/read`, 이미 읽음 시 중복 호출 방지, 실패 시 상태 유지)
- [x] 전체 읽음 처리(`모두 읽음` → `PATCH /api/notifications/read-all`, unread 0일 때 비활성화)
- [x] `ISSUE` 알림 클릭 시 `/issues?issueId={entity_id}` 이동 및 `IssueDetailPanel` 자동 오픈 연동
- [x] `Header` 알림 Bell 배치 및 로그아웃 시 Socket 연결 정리
- [x] Light / Dark 테마 스타일 적용, 다중 탭 실시간 수신/격리·오프라인/실패 복원력·기존 페이지 회귀 E2E 및 `lint`/`build` 검증

## Day 20 — Mention / Notification Integration

- [x] `Role` / `UserRole` ORM 모델 추가 및 JWT Access Token 검증 (`decode_access_token`, `authenticate_access_token`, `get_current_user`) 구현
- [x] `GET /api/auth/me` 구현 (비밀번호/해시 제외, 부서명 및 활성 역할 목록 포함) 및 비활성 사용자 로그인·API 접근 차단
- [x] `AuthContext` / `AuthProvider` / `useAuth` 구현 및 Axios `Authorization: Bearer` 요청·401 응답 인터셉터 구성
- [x] `ProtectedRoute` 개선 (모듈 로드 1회 평가 제거, 인증 초기화 중 loading 처리, 로그인/로그아웃 즉시 반영, 만료 토큰 차단)
- [x] Leave / Approval / Issue / Mention / Notification 및 기존 조회 API(`users`, `departments`, `applications`, `common-codes`) `CurrentUser` 연동 및 타인 ID 위조 차단
- [x] 프론트엔드 사용자 ID 하드코딩(`CURRENT_REPORTER_ID`, 임시 `approverId`/`userId`, `getTemporaryCurrentUserId`, `relay_temp_user_id`) 전면 제거
- [x] Socket.IO 핸드셰이크 JWT 인증 전환 (REST 공통 검증 재사용, `auth.user_id`/query string `user_id` 제거, 연결 중 만료 세션 emit 전 차단)
- [x] `GET /api/notifications/unread-count` 추가 및 `useNotifications` 재연결 REST 복구·전체 미읽음 건수(`99+`)·읽음 상태 race condition 정합성 개선
- [x] `IssueDetailPanel` span 기반 Mention 추적(`mentionTracker.ts`) 및 칩 부서명 표시로 동명이인·본문 편집·삭제 오전송 방지
- [x] 재실행 가능한 Backend/Socket.IO 통합 테스트 보존 (`backend/tests/`), 다중 브라우저 E2E·보안·회귀·`py_compile`·`lint`·`build` 검증 완료

## Day 21 — MVP Integration & Stabilization

- [x] `PATCH /api/issues/{issue_id}` 구현 (상태 변경, 담당자 배정/해제, 우선순위 변경, 단일 트랜잭션 및 실패 시 전체 rollback)
- [x] `ISSUE_STATUS` 상태 전이 규칙 및 `resolved_at`/`closed_at` 정합성·재오픈 정책(`CLOSED → OPEN`은 `MANAGER`/`SYSTEM_ADMIN` 전용) 구현
- [x] 실제 변경된 필드만 `issue_histories`(`STATUS_CHANGE`, `ASSIGN`, `PRIORITY_CHANGE`) INSERT ONLY 기록 (동일 값 요청 시 불필요 이력 방지)
- [x] 역할 기반 권한 검증(`backend/app/core/permissions.py`) 구현: 이슈 수정(`DEVELOPER`/`MANAGER`/`SYSTEM_ADMIN`), 내부 메모(`is_internal`) 열람·작성 및 알림 격리, `@all` 멘션(`MANAGER`/`SYSTEM_ADMIN` 전용)
- [x] `IssueDetailPanel` 상태·담당자·우선순위 수정 UI, 내부 메모 토글, `IssuesPage` 공통코드 동적 조회(`GET /api/common-codes/ISSUE_*`) 및 필터 정합성 유지 구현
- [x] Approval / Leave PostgreSQL Row-Level Lock(`approval_documents → approval_lines → leave_balances` `FOR UPDATE`) 및 조건부 원자 연차 차감으로 동시 승인·반려·중복 차감·음수 잔액 방지
- [x] FastAPI / Socket.IO CORS Origin 환경변수(`CORS_ORIGINS`) 통합, 운영 환경(`APP_ENV=production`) 약한 `JWT_SECRET_KEY` 검증, `.env.example` 추가
- [x] 미구현 메뉴 `/users`, `/departments` 비활성화 배지 및 `ComingSoonPage` 안내 처리 (Backlog 유지)
- [x] Backend 통합·권한·병렬 동시성 테스트(21/21), Frontend Vitest 단위 테스트(14/14), 다중 브라우저 MVP E2E 테스트(`tests/e2e/test_mvp_e2e.py`) 보존 및 전체 통과
- [x] `README.md`, `docs/AGENTS.md`, `docs/ROADMAP.md` 문서 정비 및 1차 MVP 완료

## Day 22 — Chat / Channel Database & REST API

- [x] 채팅 도메인 DDL 작성 및 PostgreSQL 적용 (`database/ddl/006_chat.sql`: `channels`, `channel_members`, `messages`, `message_reactions`, 복합 FK·UNIQUE·CHECK·Cursor 인덱스)
- [x] 채팅 공통코드 멱등 Seed 작성 및 적용 (`database/seed/007_chat_seed.sql`: `CHANNEL_TYPE`, `CHANNEL_ROLE`, `MESSAGE_TYPE`)
- [x] SQLAlchemy ORM 모델 구현 및 metadata 등록 (`Channel`, `ChannelMember`, `Message`, `MessageReaction`)
- [x] Channel REST API 구현 (`POST/GET /api/channels`, `GET /api/channels/{id}`, `GET/POST /api/channels/{id}/members`, `DELETE /api/channels/{id}/members/{user_id}`)
- [x] 확정 채널 정책 반영 (`PUBLIC`/`PRIVATE` 생성 및 접근 제어, 비공개 채널 비노출, `OWNER`/`ADMIN`/`MEMBER` 초대·강퇴·탈퇴·재가입, 마지막 관리자 탈퇴 차단, 동시 가입 Row Lock + UNIQUE 제어)
- [x] Message REST API 구현 (`POST/GET /api/channels/{id}/messages`, JWT `CurrentUser` 작성자 강제, 빈/초과 길이·보관 채널 차단, `(created_at, id)` 튜플 Cursor 기반 결정적 페이지네이션)
- [x] Frontend Day 23 UI 기반 모듈 추가 (`frontend/src/types/chat.ts`, `frontend/src/api/chat.ts`)
- [x] Chat 통합·권한·동시 가입·복합 FK·페이지네이션 테스트 보존 (`backend/tests/test_chat_channel_and_messages.py`) 및 전체 MVP 회귀 검증 완료

## Day 23 — Chat UI & Channel Management

- [x] 마지막 멤버 탈퇴 시 채널 자동 보관(`is_archived=TRUE`, `archived_at` 기록)으로 관리자 없는 채널 방지
- [x] `PATCH /api/channels/{channel_id}/read` 읽음 위치 갱신 API 구현 (`CurrentUser`, 동일 채널 메시지 검증, `(created_at, id)` 역행 방지, `FOR SHARE`/`FOR UPDATE` 동시성 제어)
- [x] 메시지 작성 vs 멤버 강퇴 동시성 보강 (`channels FOR SHARE → channel_members FOR SHARE` 락 순서 통일) 및 병렬 테스트 추가
- [x] `/chat` 라우트 및 Sidebar `채팅` 메뉴 연결, 책임 분리형 Chat UI 컴포넌트 9종 구현 (`ChatPage`, `ChannelSidebar`, `ChannelHeader`, `ChannelCreateModal`, `ChannelBrowseModal`, `ChannelMemberPanel`, `MessageList`, `MessageItem`, `MessageComposer`)
- [x] 채널 생성/탐색/참여/초대/강퇴/자진 탈퇴(확인 UI 및 마지막 관리자 차단 안내), 보관 채널 읽기 전용 UI 구현
- [x] `before_id` Cursor 기반 `이전 메시지 더 보기` + prepend 시 스크롤 위치 유지, 메시지 ID 중복 제거, 채널 전환 비동기 epoch 경쟁 조건 방어
- [x] 한글 IME 조합 중 Enter 오동작 방지, Shift+Enter 줄바꿈, 공백/4000자 검증, 전송 실패 시 입력 보존, 안전한 텍스트 렌더링(XSS 방어)
- [x] 채널 로드 및 메시지 전송 시 중복/역행 방지 읽음 위치 자동 갱신 연동 및 실패 격리
- [x] Light / Dark Mode 스타일·반응형 레이아웃·Modal Escape 접근성 적용 및 Backend(30/30)·Frontend(22/22)·Chat UI/MVP E2E 전체 검증 완료

## Day 24 — Realtime Chat with Socket.IO

- [x] 기존 Socket.IO 서버 확장: 채널 Room(`channel:{channel_id}`) 추가 및 `chat:channel:join`, `chat:channel:leave`, `chat:message:new`, `chat:unread:updated`, `chat:channel:removed`, `chat:read:updated` 이벤트 구현
- [x] 채널 Room 접근 제어: JWT 세션·활성 사용자·활성 채널·활성 멤버십 검증 (공개 채널 미참여자 및 비공개 채널 비멤버 모두 차단)
- [x] 멤버 탈퇴/강퇴 커밋 후 해당 사용자의 모든 Socket 세션에서 채널 Room 제거 및 `chat:message:new` emit 직전 DB 기반 활성 멤버십/토큰 만료 재검증(경쟁 조건 유출 방어)
- [x] `POST /api/channels/{channel_id}/messages` 단일 DB `commit()` 이후 best-effort `chat:message:new` / `chat:unread:updated` emit 적용 (rollback 시 emit 0건, emit 실패 시 DB 메시지 보존)
- [x] 채널별 PostgreSQL 기준 `unread_count` 단일 SQL 서브쿼리 조회 추가 (N+1 방지, 본인 작성 메시지 제외, 다중 탭 `chat:read:updated` 동기화)
- [x] 프론트엔드 공유 JWT Socket.IO 싱글톤(`frontend/src/api/socket.ts`) 확장: `NotificationBell`과 `ChatPage` 간 단일 연결 공유, StrictMode/HMR 중복 리스너 방지, 로그아웃/계정 전환 상태 정리
- [x] `ChatPage` / `ChannelSidebar` / `MessageList` 실시간 연동: `message.id` 중복 제거, 초기 REST vs Socket 경쟁 버퍼링, 스마트 스크롤(이전 메시지 열람 중 강제 스크롤 방지 및 새 메시지 배너), 비활성 탭/스크롤 상단 시 조기 읽음 방지, 연결 상태 표시
- [x] Socket 재연결 시 채널 Room 재검증, 겹침 구간(`5`건) 기반 `after_id` 순차 복구 및 서버 `unread_count` 재동기화 구현
- [x] Backend Socket.IO Chat 테스트(`backend/tests/test_socketio_chat.py`, 37/37), Frontend 실시간 단위 테스트(`ChatPage.test.tsx`, 28/28), 3-브라우저 Realtime Chat E2E(`tests/e2e/test_realtime_chat_e2e.py`) 및 기존 Chat UI/MVP E2E 회귀 검증 완료

## Day 25 — Chat Advanced Features

- [x] 메시지 수정 API (`PATCH /api/channels/{channel_id}/messages/{message_id}`) 구현: 작성자 본인·활성 멤버 검증, 삭제·보관 채널 차단, 4000자/공백 검증, 동일 본문 멱등성(이벤트 미발생), `is_edited`/`edited_at` 갱신 및 `created_at` 보존
- [x] 메시지 Soft Delete API (`DELETE /api/channels/{channel_id}/messages/{message_id}`) 구현: 작성자 본인·반복 삭제 멱등성, REST/Socket/스레드 미리보기 어디에도 원본 본문 미노출, 삭제 후 수정·신규 답글·리액션 차단, 삭제 메시지의 채널 미읽음 제외 및 `chat:unread:sync` 동기화
- [x] 1단계 스레드 답글 API (`GET/POST /api/channels/{channel_id}/messages/{message_id}/replies`) 구현: 중첩 스레드·타 채널 부모·삭제된 부모 신규 답글 차단, 기존 답글 조회 허용, 일반 채널 메시지 목록·미읽음·읽음 포인터에서 답글 분리, 배치 집계로 N+1 없는 `reply_count` 제공
- [x] 이모지 리액션 API (`PUT/DELETE /api/channels/{channel_id}/messages/{message_id}/reactions`) 구현: 멱등 추가/제거, PostgreSQL `ON CONFLICT (message_id, user_id, emoji)` 동시성 중복 방지, N+1 없는 배치 집계(`count`, `reacted_by_me`), 일반 메시지 및 스레드 답글 공통 지원
- [x] Socket.IO 실시간 동기화 확장: `chat:message:updated`, `chat:message:deleted`, `chat:thread:reply:new`, `chat:reaction:updated`(사용자 중립 집계 payload), `chat:unread:sync` 모두 DB `commit()` 이후 권한 재검증 후 best-effort emit
- [x] 재연결 복구 안정화: 기존 `after_id` 신규 메시지 복구 + `GET /api/channels/{channel_id}/messages?ids=...` 로드 메시지 일괄 재동기화 + 열린 스레드 재동기화로 오프라인 중 수정·삭제·리액션·`reply_count` 복구(기존 `before_id` 페이지 및 스크롤 위치 유지)
- [x] Frontend UI 구현: `MessageItem` 인라인 수정/삭제 확인/삭제 안내/8종 이모지 리액션 칩·피커, `ThreadPanel` 및 `useChatThread` 커스텀 훅(`ChannelMemberPanel`과 상호 배타 레이아웃, `MessageComposer` 재사용, 채널 전환 상태 정리, 역순/삭제 후 지연 수정 방어)
- [x] Backend 고급 채팅 테스트(`backend/tests/test_chat_advanced.py`, 43/43), Frontend 단위 테스트(`chatMessages.test.ts` + `ChatPage.test.tsx`, 34/34), 3-브라우저 고급 채팅 E2E(`tests/e2e/test_chat_advanced_e2e.py`) 및 전체 MVP/Chat UI/Realtime E2E 회귀 검증 완료

## Day 26 — User Presence

- [x] `users.last_seen_at` UTC 컬럼 DDL 작성 및 PostgreSQL 멱등 적용 (`database/ddl/007_presence.sql`), `User` ORM 및 `docs/DATABASE.md` 반영
- [x] Day 27 Redis 교체를 고려한 `PresenceStore` Protocol 및 원자적(`RLock`) `InMemoryPresenceStore` 구현 (`backend/app/core/presence_store.py`)
- [x] `PresenceRepository`, `PresenceService`, `PresenceRouter`(`GET /api/presence`, `GET /api/presence/{user_id}`, 배치 `user_ids` 조회, N+1 방지, JWT `CurrentUser` 필수) 구현
- [x] 기존 공용 Socket.IO 서버 연동: `presence:authenticated` Room, `connect`/`disconnect` 및 만료·비활성 세션 정리 경로에서 `PresenceStore` 동기화, 최초 `ONLINE`/최종 `OFFLINE` 전환 시에만 `presence:updated` best-effort 발행(중복 이벤트 및 PII 차단)
- [x] 다중 세션(복수 탭/기기) 정합성 및 지연된 이전 SID disconnect 방어, 마지막 세션 종료 시에만 `users.last_seen_at` 영속화 (heartbeat 중 DB UPDATE 금지)
- [x] Frontend 공용 Socket(`socket.ts`) 확장 및 `PresenceProvider` / `usePresence` / `presenceState.ts` 구현 (초기 REST Snapshot vs Socket 경쟁 조건 방어, 역순 이벤트 무시, 재연결 Snapshot 재동기화, 조회 불가 시 임의 OFFLINE 대신 `UNKNOWN` 구분, 로그아웃/계정 전환 상태 정리, StrictMode 중복 방지)
- [x] `PresenceIndicator` 컴포넌트 구현 및 `Header`·`ChannelMemberPanel`(OFFLINE Last Seen 표시)·`MessageItem` 적용 (Light/Dark Mode 및 접근성 `aria-label` 지원)
- [x] Backend Presence 테스트(`backend/tests/test_presence.py`, 47/47), Frontend 단위 테스트(`PresenceContext.test.tsx`, 38/38), 3-브라우저 Presence E2E(`tests/e2e/test_presence_e2e.py`) 및 기존 4종 E2E 회귀 검증 완료

## Day 27 — Redis & Distributed Presence

- [x] Docker 기반 개발용 Redis 컨테이너 구성 ([docker-compose.redis.yml](file:///Users/parksj/Documents/Relay/docker-compose.redis.yml): `Relay-Redis`, `redis:7.4.2-alpine`, `127.0.0.1:6379` 바인딩, `--save "" --appendonly no` 휘발성 정책, `unless-stopped`, `PING` healthcheck)
- [x] `redis==5.3.1` 추가 및 `config.py`/`.env.example` 분산 설정(`PRESENCE_STORE_BACKEND`, `SOCKETIO_MANAGER_BACKEND`, `REDIS_URL`, `REDIS_KEY_PREFIX`, `REDIS_SOCKETIO_CHANNEL`, TTL/Heartbeat/Sweep/Timeout, `INSTANCE_ID`) 반영
- [x] `RedisPresenceStore` 구현 (`backend/app/core/redis_presence_store.py`): 기존 `PresenceStore` Protocol 구현, Redis 서버 `TIME` + 단조 `revision` 기반 6종 Lua Script로 다중 인스턴스 원자적 `ONLINE`/`OFFLINE` 전이·TTL 갱신·고아 세션 정리·자체 치유 조회(`KEYS *`/`FLUSHDB` 미사용)
- [x] `users.last_seen_at` 조건부 단조 증가 `UPDATE` (`last_seen_at IS NULL OR last_seen_at < :ts`) 및 DB 실패 재시도 적용
- [x] `RelayAsyncRedisManager(socketio.AsyncRedisManager)` 구현: 멀티 인스턴스 전 이벤트(`notification:new`, `chat:*`, `presence:updated`) Pub/Sub 연동, `relay_evict_user_channel` 원격 강퇴 브로드캐스트, 수신 측 노드 `_handle_emit` 직전 PostgreSQL 기반 로컬 Room 최종 권한 재검증으로 원격 강퇴 경쟁 조건 유출 차단
- [x] FastAPI `lifespan` 기반 Heartbeat TTL 갱신(로컬 유효 SID 전용, JWT 만료/비활성 세션 정리, DB 미갱신) 및 주기적 고아 세션 Sweeper 구현 (`SIGKILL`/OOM 종료 복구)
- [x] Redis 장애/복구 정책 구현: Redis 모드에서 InMemory 자동 전환(split-brain) 금지, Presence `503` 및 `presence:status {available: false}`로 Frontend `UNKNOWN` 처리, PostgreSQL 업무 REST 보존, Redis 복구 시 유효 로컬 세션 재등록 및 Snapshot 재동기화
- [x] Frontend `PresenceProvider`/`presenceState.ts` 분산 `revision` 역순 방어 및 Socket 유지 중 Redis 장애 `UNKNOWN`/복구 재동기화 반영
- [x] 실제 Redis + 독립 2개 Backend 프로세스 테스트(`test_redis_presence.py`, `test_distributed_socketio.py`, 총 Backend 57/57), Frontend(39/39), 2-Backend + 2-Chrome 멀티 인스턴스 E2E(`test_distributed_e2e.py`) 및 기존 5종 E2E 전체 회귀 검증 완료

## Day 28 — Collaboration Integration & Stabilization

- [x] 전체 코드·DB·Redis·문서·의존성 점검 및 P0/P1/P2 분류 완료
- [x] **[P0] Redis 장애 중 Socket 유지 상태 복구 경로 통합**: `presence:status {available: true, scope: "realtime"}` 기반 `onRealtimeRecovered`로 `ChatPage`(신규·수정·삭제·리액션·스레드·채널 `unread_count`·강퇴 감지)·`useNotifications`(알림·`unread_count`)·`PresenceProvider`(Snapshot)가 브라우저 새로고침 없이 자동 복구되도록 구현 및 `RelayAsyncRedisManager._thread()` 재시도 보강
- [x] **[P0] Redis 세션 HASH 물리 만료 고아 키 정리**: `{prefix}:presence:sid_meta` 보조 인덱스 및 `_SWEEP_EXPIRED_LUA` 자체 치유 패스 추가로 `session:{sid}` `PEXPIRE` 만료 이후에도 `user:{uid}:sessions`/`instance:{inst}`/`online` 고아 잔류 차단
- [x] **[P0] Redis 재시작 `generation` 세대 구분 + Snapshot `revision`**: `{prefix}:presence:generation` (`SETNX`) 및 단일 Lua Snapshot 메타 조회(`get_snapshot_metadata`)로 Redis 재시작·시계 오차 상황의 지연 이벤트 역행 차단
- [x] **[P0] 5건 초과 커밋 역전 복구 보강**: `ChatPage` Redis 복구 시 authoritative 최신 페이지(`limit=30`) 우선 조회 + `after_id` 브리징 + `ids` 일괄 동기화 적용 및 재현/회귀 테스트 추가
- [x] **[P0] API 보안 하드닝**: `approval_service.create_approval_document` 500 예외 원문(`str(e)`) 마스킹, `leave_service.create_leave_request` `LEAVE_TYPE` 유효성·활성 결재자·셀프 결재 차단(`400`) 검증 추가
- [x] **[P1] Backend N+1 & 이벤트 루프 블로킹 개선**: `user_repository.find_active_user_ids` 배치 조회 도입 및 `socketio_server.py` 동기 Redis/DB 호출 `asyncio.to_thread` 오프로딩
- [x] **[P1] UI/UX & 번들 최적화**: `LeavePage`/`ApprovalInboxPage` 중복 제출 방지 및 접근성(`role="alert"/"status"`, `LoginPage` `htmlFor`/`id`) 보강, 라우트 기반 `React.lazy`/`Suspense` 코드 스플리팅으로 메인 번들 `515.03 kB → 438.08 kB` (Vite 500 kB 경고 해소)
- [x] **[P1] Frontend 의존성 보안 패치**: Major 변경 없이 `npm audit fix` 적용으로 17건 취약점(Critical 2, High 5, Moderate 10) → 0건 해소
- [x] DB 스키마·문서 정합성 검증(`users.last_seen_at` 실제 `TIMESTAMP` UTC 확인 및 DDL/Seed 순차 초기화 가이드 반영)
- [x] 전체 회귀 및 신규 통합 테스트 통과: Backend **63/63 PASS**, Frontend **43/43 PASS** (`lint`/`build` PASS), E2E **7/7 스위트 PASS** (신규 `tests/e2e/test_collaboration_integration_e2e.py` Scenarios A–E 포함)

## Day 28-A — UAT Feedback & Product Polish

- [x] **[UAT-001] 스레드 답글 수 중복 표시 수정**: `POST .../replies` 및 `DELETE .../messages/{id}` 응답에 서버 authoritative `parent_reply_count` 추가, `ChatPage`/`useChatThread`의 증감(`+1`/`-1`) 대신 authoritative 멱등 갱신 + reply ID 중복 방어 적용 (REST/Socket 순서 역전·중복 이벤트·다중 탭·동시 작성 회귀 검증 완료)
- [x] **[UAT-002] 채팅 멘션 기능 구현**: `NOTIFICATION_TYPE: CHAT_MENTION` 멱등 Seed 추가(테이블 스키마 무변경), `GET /api/channels/{channel_id}/mention-targets` 및 메시지/스레드 답글 `mentions[]` 연동 (`USER` 활성 채널 멤버 한정, `DEPARTMENT` 부서∩채널 멤버 교집합, `@all` 채널 `OWNER`/`ADMIN` 전용, 작성자 제외·중복 제거, 수정 시 재알림 미발송, 단일 DB 트랜잭션·롤백 정합성, `PRIVATE` 원문 비노출, 알림 클릭 딥링크 `/chat?channelId=...&messageId=...&threadParentId=...` 및 강퇴 채널 접근 차단)
- [x] **[UAT-003] 조회 전용 사용자 목록 화면(`/users`) 구현**: `GET /api/users/directory` 최소 공개 정보 API(생년월일·이메일·인증 정보 제외, N+1 없는 배치 조회), `UsersPage` + `PresenceProvider` 연동(전체/온라인/오프라인/확인 불가 집계, 이름·사번·부서 검색, 접속 상태 필터, Light/Dark 테마, 사이드바 `사용자 목록` 활성화; `/departments` 및 CRUD 제외 유지)
- [x] **[UAT-004] 마지막 접속 시간 표시 고도화**: `ONLINE`("현재 접속 중"), `OFFLINE`+`last_seen_at`(상대 시간 + 로컬 정확 시각 Tooltip), `OFFLINE`+`NULL`("접속 기록 없음"), `UNKNOWN`("접속 상태 확인 불가")을 `UsersPage` 및 `ChannelMemberPanel`에 일관 적용
- [x] **[UAT-005 / UAT-006] 읽음·미읽음 및 다중 탭 Presence 검증**: 교차 채널 미읽음 증가/읽음 초기화/본인·삭제·스레드 제외 및 동일 사용자 다중 브라우저(Node A + Node B) Presence 유지/종료·Last Seen 정합성 E2E 및 단위 검증 완료
- [x] 전체 회귀 및 UAT 테스트 통과: Backend **67/67 PASS**, Frontend **47/47 PASS** (`lint`/`build` PASS), E2E **8/8 스위트 PASS** (신규 `tests/e2e/test_uat_feedback_e2e.py` 포함)

## Day 28-B — Notification UX Enhancement

- [x] **[UAT-007] Relay 전용 독자 알림음 3종 합성 및 검증**: Python 표준 라이브러리(`wave`, `math`, `struct`) 기반 재생성 스크립트([generate_notification_sounds.py](file:///Users/parksj/Documents/Relay/scripts/generate_notification_sounds.py))로 외부 음원·다운로드·Discord 복제 없이 Mono 16-bit 44,100 Hz PCM WAV 3종 생성(`relay-classic.wav` 0.38s/33.5 KB, `relay-soft.wav` 0.50s/44.1 KB, `relay-digital.wav` 0.28s/24.7 KB; 클리핑 0건, RMS 균형 0.16, 경계 페이드 무클릭) 및 정적 제공·헤더 무결성 테스트 추가
- [x] **실시간 알림음 모듈(`notificationSound.ts` / `useNotificationSound.ts`)**: 선택 음원·볼륨(0~100%) 재생, 1초 Cooldown 및 동일 음원 중첩·ID 중복 방지, 미리 듣기(DB 알림 미생성), 브라우저 자동재생 정책(`NotAllowedError`) 안전 처리(Unhandled Promise Rejection 0건), 로그아웃/계정 전환 시 재생·상태 정리
- [x] **[UAT-008] 화면 우측 하단 Toast Notification(`NotificationToastContainer.tsx`)**: Slide-up 등장/Slide-down 퇴장 애니메이션, `prefers-reduced-motion` 및 `aria-live="polite"` 접근성, 포커스 비탈취, Hover/Focus 자동 종료 타이머 일시정지·재개, 수동 닫기/자동 종료 시 읽음 미처리, 클릭 시 `NotificationBell`과 공유 `markAsRead` + 이슈/채팅/스레드 딥링크 이동, 최대 3건 동시 표시 + 최대 10건 bounded 큐, 안전한 텍스트 렌더링(PRIVATE 채널 원문 비노출·HTML 미주입), Light/Dark 테마 및 반응형 지원
- [x] **[UAT-009 / UAT-010] 사용자별 알림 설정(`NotificationSettingsModal.tsx` / `notificationSettings.ts`)**: Header 및 NotificationBell 드롭다운에서 접근, 알림음 ON/OFF·3종 음원·볼륨·미리 듣기·Toast ON/OFF·유지 시간(3/5/10초)·기본값 복원, `localStorage`(`relay:notification-settings:{user_id}`) 기반 사용자별 격리 영속화(DB 스키마 무변경), `storage` 이벤트 + `BroadcastChannel` 동일 브라우저 탭 설정 동기화, 손상 JSON/범위 초과 값 안전 복구
- [x] **[UAT-011] 동일 브라우저 다중 탭 중복 알림 방지(`notificationTabCoordinator.ts`)**: 기존 공유 Socket.IO 단일 연결 유지, `NotificationProvider` 기반 `useNotifications` 상태 공유 및 실시간 `notification:new`(`ISSUE_MENTION`/`CHAT_MENTION`) 전용 트리거 분리(초기 로그인·새로고침·Socket 재연결·Redis 장애 복구 REST 동기화 시 음원/Toast 미발생), `navigator.locks` Web Locks API + bounded `localStorage` Claim + `BroadcastChannel` + 탭 우선순위(`focused > visible > fallback`)로 다중 탭 중 대표 1개 탭에서만 알림음/Toast 실행 및 대표 탭 종료 시 자동 인계
- [x] 전체 검증 통과: Backend **69/69 PASS**(WAV 무결성 2건 포함), Frontend **66/66 PASS** (`lint`/`build` PASS), E2E **9/9 스위트 PASS** (신규 `tests/e2e/test_notification_ux_e2e.py` Scenarios A–F 포함; Day 28-A + Day 28-B 통합 사용자 수동 검수 대기)

## Backlog (Post-MVP)

- [ ] Day 29: 전체 서비스 Docker Compose + Nginx Load Balancer (WebSocket Upgrade, Sticky Session, `TZ=UTC`) 배포 구성
- [ ] Day 30: CI/CD 파이프라인 및 격리된 테스트 DB 자동 초기화 구성
- [ ] Day 31: 최종 문서 정비, 데모 시나리오 및 릴리스 체크리스트
- [ ] **[운영 배포 전 필수 보안 백로그]** Refresh Token + Rotation, `HttpOnly; Secure; SameSite` 쿠키 인증(CSRF 방어 포함), 로그아웃 서버 측 토큰 폐기 정책, `passlib 1.7.4`/`bcrypt 4.3` 경고 해소
- [ ] DIRECT / DM 채널, 파일 첨부, 메시지 전문 검색, 관리자 강제 메시지 삭제, 스레드 전용 읽음 포인터/알림 구독
- [ ] `/users` 임직원 관리 CRUD(신규 등록·수정·삭제) / `/departments` 부서 관리 화면 및 CRUD
- [ ] Mention 영속 테이블 / 메시지 수정 원문 감사 이력 / Redis Cluster·Sentinel 고가용성 / `ChatPage.tsx` 추가 커스텀 훅 분리








