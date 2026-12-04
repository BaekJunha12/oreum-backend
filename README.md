# Oreum(오름) — Backend

역할(디자인 · 프론트 · 백)끼리 일을 주고받는 협업 웹 **오름**의 API 서버예요.
Django 5.2 + Django REST framework. 프론트는 [A11y-Translator/frontend](https://github.com/A11y-Translator/frontend) 의 `oreum-main` 브랜치 `main2/` 폴더예요.

## 처음 실행

Python 3.10 이상이 필요해요.

**Windows (PowerShell)**

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r backend\requirements.txt
python backend\manage.py migrate
python backend\manage.py runserver
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
python backend/manage.py migrate
python backend/manage.py runserver
```

브라우저에서 http://localhost:8000/api/health 가 `{"status": "ok"}` 이면 켜진 거예요.

예시 사용자 · 원정대 넣기 (프론트 예시 화면과 같은 사람들, 여러 번 해도 한 벌만 생김):

```bash
python backend/manage.py seed_demo
```

`hyeseung@example.com` / `oreum-demo-1234` 처럼 로그인할 수 있어요 (명령이 목록을 보여 줘요).
관리자 화면(http://localhost:8000/admin)을 쓰려면 `python backend/manage.py createsuperuser` 로 계정을 만들어요.

클론하고 한 번만 (커밋 메시지 검사 켜기, 자세한 규칙은 [CONTRIBUTING.md](CONTRIBUTING.md)):

```bash
git config core.hooksPath .githooks
git config commit.template .gitmessage
```

## 테스트

```bash
python backend/manage.py test            # 전부
python backend/manage.py test projects   # 한 앱만
```

PR 을 열면 GitHub Actions 가 같은 테스트(`tests`)와 커밋 메시지 검사(`commit-convention`)를 돌려요.

## 폴더

| 경로 | 내용 |
|---|---|
| `backend/config/` | 설정, 주소 목록, CORS, 오류 모양, ERD 대조 테스트 도우미 |
| `backend/accounts/` | 사용자, 로그인 (Bearer 토큰) |
| `backend/workspaces/` | 팀 스페이스, 팀 스페이스 멤버 |
| `backend/projects/` | 원정대, 역할, 원정대원, 초대, `seed_demo` 명령 |
| `backend/handoffs/` | 넘겨주기 카드(요청), 카드 링크, 주고받은 기록 (C) |
| `backend/notifications/` | 알림 (카드 기록 → 받는 사람별 한 줄) |
| `backend/rooms/` | 역할 방 · 전체 방, 대화, 첨부, 읽음 위치 |
| `backend/plans/` | 기획안 파일 올리기, 루트의 구간(체크포인트), 구간 할 일 (B 진행 중) |
| `docs/db/` | ERD (테이블 설계) — [`docs/db/README.md`](docs/db/README.md) |

## 프론트와의 약속

프론트 `main2/README.md` 의 "백엔드 연결" 을 따라요.

- 주소는 `/api/` 아래, **끝에 `/` 가 없어요** (`/api/auth/login`). 프론트는 `.env.local` 에 `VITE_API_URL=http://localhost:8000/api` 만 적으면 붙어요.
- 오류는 4xx/5xx + `{ "message": "보여 줄 문구" }`. 문구가 그대로 화면 알림에 나와요. 입력 오류(400)는 `errors` 에 칸별 오류도 같이 줘요.
- 프론트 주소(`http://localhost:5183`)에서 credentials 를 포함해 부를 수 있게 CORS 를 열어 뒀어요 (`backend/config/cors.py`).
- 로그인하면 `{ token, user }` 를 주고, 그 뒤 요청은 `Authorization: Bearer <token>` 으로 와요. 토큰이 없거나 틀리면 401 → 프론트가 로그아웃해요.
- id 는 글자(`"12"`)로, JSON 칸 이름은 프론트처럼 camelCase(`deadlineAt`)로 보내요.

### 프론트 붙여 보기

1. 서버: `python backend/manage.py seed_demo` → `python backend/manage.py runserver`
2. 프론트 `main2/.env.local` 에 `VITE_API_URL=http://localhost:8000/api` → `npm run dev` 다시 켜기
3. http://localhost:5183 에서 `hyeseung@example.com` / `oreum-demo-1234` 로 로그인

지금은 로그인 · 내 정보 · 팀 스페이스 · 일정 · 넘겨주기 카드 · 방 대화 · 알림이 모두 서버 값이에요. 없는 `/api/` 주소를 부르면 프론트에 `… 아직 없는 API 예요` 같은 알림이 떠요.

## API

모두 `/api` 뒤에 붙어요. ✅ = 만듦, 나머지는 프론트(main2) 가 부르는데 아직 없는 것.

### 계정 · 팀 스페이스 (A)

| | 주소 | 요청 → 응답 | 비고 |
|---|---|---|---|
| ✅ | `POST /auth/login` | `{ email, password }` → `{ token, user }` | 틀리면 400 `이메일 또는 비밀번호가 틀렸어요` |
| ✅ | `POST /auth/register` | `{ email, password, name }` → 201 `{ token, user }` | 프론트 화면은 아직 없음 (개발용) |
| ✅ | `POST /auth/google` | `{ credential }` → `{ token, user }` | 구글 버튼이 준 ID 토큰을 확인해요. 처음이면 가입(같은 이메일 계정이 있으면 그 계정에 연결). 토큰이 틀리면 400 `invalid_google_token`, 서버에 `GOOGLE_CLIENT_ID` 가 없으면 501. 아래 "구글 로그인" |
| ✅ | `POST /auth/logout` | → 204 | 토큰을 지워요 (모든 기기에서 로그아웃) |
| ✅ | `GET /auth/me` | → `{ id, name, email, role }` | `role` = 지금 원정대에서 맡은 첫 기본 역할 |
| ✅ | `GET /workspaces` | → `[{ id, name }]` | 내가 들어가 있는 것만, 먼저 들어간 순서 |
| ✅ | `POST /workspaces` | `{ name }` → 201 `{ id, name }` | 만든 사람 = 주인(owner) |

### 원정대 · 초대 (A) — 프론트 화면이 아직 없어 모양은 임시

| | 주소 | 요청 → 응답 | 비고 |
|---|---|---|---|
| ✅ | `GET /projects` | → 내 원정대 목록 (`current: true` = 지금 원정대) | |
| ✅ | `POST /projects` | `{ name, deadlineAt, scheduleUnit?, workspaceId?, roles?: [{ label, people, role? }], myRoles? }` → 201 상세 | 만든 사람 = 리더. `roles` 가 없으면 디자인 · 프론트 · 백 1명씩 |
| ✅ | `GET /projects/<id>` | → 상세 (`roles`, `members`, 리더에게만 `invitations`) | 원정대원이 아니면 404 |
| ✅ | `DELETE /projects/<id>` | → 204 | 리더만. 일정 · 역할 · 원정대원 · 카드 · 방 · 초대까지 같이 지워요. 지금 원정대는 남은 것 중 가장 최근에 들어간 원정대로 바뀌어요 |
| ✅ | `POST /projects/<id>/invitations` | `{ email?, roleIds? }` → 201 `{ id, token, status, roles, expiresAt, … }` | 리더만. `email` 이 없으면 링크 초대. 7일 동안, 한 번 쓰면 끝 |
| ✅ | `POST /projects/<id>/invitations/<invId>/revoke` | → 초대 | 리더만, 초대 대기 중인 것만 |
| ✅ | `PUT /projects/<id>/members/<memberId>/roles` `{roles}` | → 원정대원 | 역할 통째로 바꾸기 · 리더는 누구든, 원정대원은 자기 것만 · 역할 id 는 `design` · `r1abc` · 서버 id 모두 됨 |
| ✅ | `GET /invitations/<token>` | → `{ project, invitedBy, roles, status, expiresAt }` | 로그인 전에도 볼 수 있어요 |
| ✅ | `POST /invitations/<token>/accept` | → `{ project, member }` | 원정대원이 되고 초대의 역할을 맡아요 |


### 넘겨주기 카드 (C)

| | 주소 | 요청 → 응답 | 비고 |
|---|---|---|---|
| ✅ | `GET /requests` | → `HandoffCard[]` | 지금 원정대의 카드. 원정대가 없으면 `[]` |
| ✅ | `POST /requests` | `HandoffCard` → 201 `HandoffCard` | id 는 프론트가 만들어요. 같은 id 로 다시 보내면 만든 카드를 그대로 돌려줘요 (다른 원정대가 쓴 id 면 409 `card_id_taken`) |
| ✅ | `PATCH /requests/<id>` | `{ action, card }` → `HandoffCard` | `action` 이 지금 상태에서 할 수 있는 일이고 `card.status` 가 그 결과일 때만 저장해요. 아니면 409 `card_conflict` (다른 사람이 먼저 바꿈). 기록(history)은 새 id 만 더해지고 이미 있는 기록은 안 바뀌어요 |

상태가 바뀌는 규칙 (`handoffs/services.py` 의 `TRANSITIONS`):

| 한 일 | 할 수 있는 상태 | 끝난 뒤 |
|---|---|---|
| `accept` · `acceptProposed` | requested | accepted |
| `propose` | requested | 그대로 |
| `deliver` | requested · accepted | delivered |
| `fix` | delivered | accepted |
| `confirm` | delivered | confirmed |
| `block` / `unblock` | accepted (안 막힘) / 막힘 | 그대로 |
| `comment` | 언제나 | 그대로 |

### 기획안 · 루트 (B)

| | 주소 | 요청 → 응답 | 비고 |
|---|---|---|---|
| ✅ | `GET /plan` | → `Plan { unit, date, time, hours?, roles, checkpoints, generatedFrom?, started }` | 원정대원. 구간은 베이스 캠프를 빼고 순서대로. `started` = "이 루트로 출발하기"를 눌렀는지 (false 면 프론트가 시작하기부터). 시간 단위면 `hours` = 마감까지 남은 시간. 원정대가 아직 없으면 `{ started: false }` |
| ✅ | `PUT /plan` | `Plan` → `Plan` | 리더만 (원정대가 아직 없으면 만들어 줘요). 통째로 받아서 바뀐 것만 저장해요. 구간은 **순서**로 알아봐요(최대 8개): 같은 자리는 이름만 바꾸고 뒤에서 지워요. 날짜 · 시각이 비면 마감은 그대로. `started` 를 보내면 출발 상태 저장(안 보내면 그대로), `hours` 는 받기만 해요(마감에 이미 반영). 직접 추가한 역할의 프론트 id(`r1abc`)는 그대로 기억해 돌려줘요. 할 일 · 인계 카드가 있는 역할을 빼면 409 `role_in_use`. 255자를 넘는 `generatedFrom` 은 안 남겨요 |
| ✅ | `POST /files/plan` | multipart(칸 이름 `file`) → 201 `{ id, name, size, type, pages, url? }` | 리더만 (원정대가 아직 없으면 만들어 줘요). pdf · md · txt · 이미지, 20MB 까지. 새로 올리면 이전 기획안은 `is_current = false`. `pages` 는 아직 `null`, `url` 은 안 줘요 (파일은 `backend/media/` 에 저장, git 에는 안 올라가요) |
| ✅ | `POST /route/recommend` | `{ deadline: { date, time, unit }, roles, source }` → `{ checkpoints: [{ id, name }] }` | 리더만. **지금은 AI 없이 고정 목록**(로그인 · 메인 피드 · 마이페이지 · 알림), 최대 8개. 저장은 안 해요 (프론트가 이어서 `PUT /plan`). `source` 가 링크 · 글이면 지금 쓰는 기획안으로 기록, 파일이면 `fileId` 로 올려 둔 파일을 확인 (없으면 404 `plan_file_not_found`) |

### 알림 (C)

| | 주소 | 요청 → 응답 | 비고 |
|---|---|---|---|
| ✅ | `GET /notifications` | → `Notification[]` | 새것부터 최대 200개. 카드 기록이 생기면 **맞은편 역할**을 맡은 원정대원에게 한 줄씩 생겨요 (기록한 본인은 빼요) |
| ✅ | `POST /notifications/read` | `{ ids }` → 204 | id = `카드id:기록id`. 내 알림만 읽음으로 바뀌고, 없는 id 는 넘어가요 |

### 방 대화 (C)

| | 주소 | 요청 → 응답 | 비고 |
|---|---|---|---|
| ✅ | `GET /rooms/<room>/messages` | → `RoomMessage[]` | `room` = `all` · `design` · `front` · `back`. 그 방에 쓴 메시지만 (전체 방 글을 역할 방에 함께 보여 주는 건 프론트가 해요). 원정대원은 모든 방을 읽을 수 있어요 |
| ✅ | `POST /rooms/<room>/messages` | `RoomMessage` → 201 `RoomMessage` | 전체 방은 누구나, **역할 방은 그 역할을 맡은 사람만** 말할 수 있어요. 아니면 403 `room_read_only` (부탁은 `POST /requests` 로). id 는 프론트가 만들고, 같은 id 로 다시 보내면 그대로 돌려줘요 |


### 다음에 만들 API (프론트가 이미 부르는 것)

지금은 없어요. 프론트가 부르는 1차 API(A · B · C)는 모두 있어요.

## 다른 앱이 A 를 쓰는 법

B · C 는 원정대 표를 직접 고치지 말고 `projects/services.py` 함수를 불러요. 테스트 준비는 `projects/testing.py`.

```python
from projects.services import current_project, membership, role_keys

project = current_project(request.user)          # 지금 원정대 (없으면 None)
member = membership(request.user, project)       # 원정대원 행 (없으면 None → 403/404)
role_keys(member)                                # ['design'] — 카드의 fromRole · 방 이름과 같은 값
```

시작하기에서 정한 마감 · 일정 단위 · 역할 목록은 `update_plan_settings(user, project, deadline_at=…, schedule_unit=…, roles=[…])` 로 고쳐요 (리더만, `PUT /plan` 용, A-10).
`started=True/False` 를 주면 "이 루트로 출발하기" 상태(원정대 `status` · `started_at`)도 바꿔요.

**직접 추가한 역할 (최종 프론트, 12/03)** — 시작하기에서 추가한 역할(기획 · QA)도 카드를 주고받고 자기 방(`/rooms/<역할 id>`)이 있어요.
프론트는 역할을 `'design'` · `'front'` · `'back'` 또는 자기가 만든 id(`'r1abc'`)로 가리켜요. 그 id 는 `project_roles.client_key` 에 저장해요.

```python
from projects.services import find_role, role_ref, roles_by_ref

find_role(project, 'r1abc')     # 프론트가 보낸 역할 id → 역할 (기본 키 · 프론트 id · 서버 id 모두, 없으면 None)
role_ref(role)                  # 프론트로 내보낼 id ('design' 또는 'r1abc')
roles_by_ref(project)           # { 역할 id: 역할 } — 한 번에 여러 개 찾을 때
```

```python
from projects.testing import add_to, api_as, make_project

project, leader = make_project()                       # 디자인 · 프론트 · 백 1명씩, 리더 = 디자인
front = add_to(project, 'front@example.com', 'front')  # 프론트 원정대원
api_as(front.user).get('/api/plan')                    # Bearer 토큰을 붙인 클라이언트
```

**지금 원정대** — 프론트는 `GET /plan` 처럼 원정대 id 없이 불러요. 그래서 서버가 **가장 최근에 들어간 원정대**를 지금 원정대로 봐요 (`current_project`). 원정대를 고르는 화면이 생기면 이 함수만 바꾸면 돼요.

## 다른 앱이 B 를 쓰는 법

C 도 구간 표를 직접 뒤지지 말고 `plans/services.py` 함수를 불러요. 구간(`Checkpoint`)은 원정대마다 0번(베이스 캠프)부터 이어지는 번호 `seq` 가 있어요.

```python
from plans.models import Checkpoint
from plans.services import checkpoint_by_seq, current_checkpoint

cp = current_checkpoint(project)       # 지금 구간 — 카드 · 메시지에 구간을 안 골랐을 때 기본값 (항상 하나)
cp = checkpoint_by_seq(project, 2)     # 프론트가 보낸 구간 번호 → 구간 (없으면 None)
cp.seq                                 # 프론트로 내보낼 때 쓰는 번호 (HandoffCard.checkpoint)
```

- 프론트의 카드 · 메시지는 구간을 id 가 아니라 **번호**로 가리켜요. 저장할 때는 `checkpoint_by_seq` 로 구간을 찾아 FK 에 넣고, 응답에는 `seq` 를 내보내요.
- 지금 구간 = 안 끝난 화면 구간 중 번호가 가장 작은 것 (전부 끝났으면 마지막, 화면 구간이 없으면 베이스 캠프).
- 구간을 지우면 카드 · 메시지의 `checkpoint_id` 는 비워져요 (`ON DELETE SET NULL`). 일정 저장(B-04)은 구간을 지우지 않고 이름만 바꾸도록 만들 예정이에요.

## 팀이 정할 것

| 무엇 | 지금 코드 | 바꾸면 고칠 곳 |
|---|---|---|
| 팀 스페이스 : 원정대 = 1 : 1 또는 1 : N | 1 : N (ERD 그대로) | `projects` 모델 · `current_project` |
| 원정대가 없는 사용자의 `user.role` | `design` 으로 보냄 (프론트가 세 값 말고는 로그아웃시켜서) | `accounts/payloads.py` 의 `FALLBACK_ROLE` |
| 사람 · 날짜를 이름 · 화면 글자 대신 id · ISO 날짜로 주고받기 | 원정대 API 는 id · ISO. 카드 · 방은 아직 없음 | 프론트 `types.ts` 와 같이 |
| 링크 초대를 여러 명이 쓸지 | 한 번 쓰면 끝 (ERD 의 `accepted_by` 가 한 칸) | `accept_invitation` |
| 초대는 리더만? | 리더만 | `_require_leader` |

## 브랜치

`main` ← `development` ← 작업 브랜치(`feat/…`, `fix/…`). 작업 브랜치에서 `development` 로 PR 을 열고, 테스트 · 커밋 검사가 초록불이면 머지해요.

## 환경 변수

아무것도 안 정해도 로컬에서는 돌아가요. 배포할 때만 바꾸면 돼요.

| 변수 | 뜻 | 기본값 |
|---|---|---|
| `DJANGO_SECRET_KEY` | 비밀 키 | 로컬 전용 값 (배포 때 꼭 바꾸기) |
| `DJANGO_DEBUG` | `1` 이면 개발 모드 | `1` |
| `DJANGO_ALLOWED_HOSTS` | 접속을 받을 도메인 (쉼표로 구분) | 비어 있음 = localhost 만 |
| `CORS_ALLOWED_ORIGINS` | API 를 부를 수 있는 프론트 주소 (쉼표로 구분) | `http://localhost:5183,http://127.0.0.1:5183` |
| `DB_ENGINE` | `mysql` 이면 MySQL 사용 (`DB_NAME` · `DB_USER` · `DB_PASSWORD` · `DB_HOST` · `DB_PORT`) | 비어 있음 = SQLite |
| `DATABASE_URL` | 외부 DB 주소 (`postgres://...`). 있으면 `DB_ENGINE` 보다 우선 | 비어 있음 |
| `STORAGE_BUCKET` | 기획안 파일을 S3 · R2 버킷에 저장 (`STORAGE_ENDPOINT_URL` · `STORAGE_ACCESS_KEY_ID` · `STORAGE_SECRET_ACCESS_KEY` · `STORAGE_REGION`) | 비어 있음 = `backend/media/` |
Vercel 배포 방법은 [docs/deploy/vercel.md](docs/deploy/vercel.md) 에 있어요.
| `GOOGLE_CLIENT_ID` | 구글 로그인용 OAuth 클라이언트 ID (프론트와 같은 값) | 비어 있음 = 구글 로그인 501 |

## 구글 로그인

프론트가 구글 버튼(Google Identity Services)으로 받은 ID 토큰을 서버가 확인하고, 이메일 로그인과 같은 `{ token, user }` 를 돌려줘요. 비밀 키(client secret)와 리다이렉트 주소는 쓰지 않아요.

```
프론트 구글 버튼 → 구글이 credential(JWT) 발급 → POST /api/auth/google { credential }
→ 서버: 서명 · 만료 · 발급자 · 대상(aud = GOOGLE_CLIENT_ID) · email_verified 확인
→ user_identities 에서 구글 계정(sub) 찾기 → 없으면 같은 이메일 사용자에 연결, 그것도 없으면 새로 가입
→ { token, user }  (이후 Authorization: Bearer <token>)
```

설정 (Google Cloud 콘솔 → API 및 서비스 → 사용자 인증 정보):

1. **OAuth 동의 화면**: 외부 · 테스트 모드면 "테스트 사용자" 에 팀원 Gmail 을 넣어요.
2. **OAuth 클라이언트 ID 만들기** → 유형 "웹 애플리케이션".
3. **승인된 JavaScript 원본**: `http://localhost`, `http://localhost:5183`, `http://127.0.0.1:5183` (배포하면 그 주소도). 리다이렉트 URI 는 비워 둬요.
4. 받은 클라이언트 ID(`….apps.googleusercontent.com`)를 서버와 프론트에 **같은 값**으로 넣어요.

```bash
GOOGLE_CLIENT_ID=xxxx.apps.googleusercontent.com python manage.py runserver  # 서버 (backend/ 에서)
```

- 코드: `backend/accounts/google.py` (토큰 확인 · 사용자 연결), `backend/accounts/views.py` 의 `GoogleLogin`.
- 서버가 구글 공개키를 HTTPS 로 받아 와요 (배포 서버가 바깥으로 나갈 수 있어야 해요).
- 테스트는 구글 대신 테스트용 키로 서명한 토큰을 써서 인터넷 없이 돌아가요.

