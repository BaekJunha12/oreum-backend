# Vercel 배포

백엔드(이 저장소)와 프론트(A11y-Translator/frontend `main2/`)를 **Vercel 프로젝트 2개**로 올리고,
프론트가 `/api/*` 요청을 백엔드로 넘겨 줘요. 브라우저에는 주소가 하나로 보여서 CORS 설정이 필요 없어요.

```
브라우저 ── https://oreum.vercel.app ──┬─ /api/*  ──(rewrite)──▶ https://oreum-api.vercel.app/api/*  (Django, 이 저장소)
                                      └─ 그 밖   ──────────────▶ 프론트 정적 파일 (Vite 빌드)
```

## 왜 이렇게 했나

| 로컬 | Vercel | 바꾼 것 |
|---|---|---|
| SQLite 파일 (`db.sqlite3`) | 함수가 여러 개 뜨고 꺼져서 파일 DB 가 공유·보존되지 않아요 | `DATABASE_URL` 이 있으면 그 DB(Postgres) 사용 |
| 기획안 파일을 `backend/media/` 에 저장 | `/tmp` 말고는 쓸 수 없어요 | Vercel 에선 `/tmp/oreum-media` (임시). 오래 보관하려면 `STORAGE_BUCKET` (S3 · R2) |
| `/admin` 화면 파일 | 빌드 때 모아서 CDN 으로 | `STATIC_ROOT = backend/staticfiles` |
| 접속 허용 도메인 | 배포마다 주소가 달라요 | Vercel 이 주는 `VERCEL_URL` 등을 자동 허용 |

기획안 파일은 지금 업로드할 때 글자(`text_content`)를 DB 에 남기고, 파일을 다시 읽는 곳은 없어요.
그래서 시연만 할 거면 `STORAGE_BUCKET` 없이 `/tmp` 로도 충분해요. AI 가 파일 원본을 읽게 되면 그때 버킷을 붙여요.

## 1. 데이터베이스 (Neon Postgres)

1. Vercel 대시보드 → 백엔드 프로젝트 → **Storage** → **Neon** 연결 → `DATABASE_URL` 이 자동으로 들어가요
2. 함수와 DB 를 가까운 지역에 두세요 (Vercel 함수 지역: Settings → Functions → Region, 서울은 `icn1`)
3. 테이블과 예시 데이터는 **내 Mac 에서** 한 번 만들어요

```bash
cd ~/Documents/github/a11y/oreum-backend/backend   # manage.py 가 있는 폴더
source ../.venv/bin/activate                        # 로컬 가상환경
pip install -r requirements.txt                     # psycopg 등 새 패키지 설치
export DATABASE_URL='postgres://...neon.tech/neondb?sslmode=require'  # Neon 대시보드의 연결 문자열 (pooler 가 아닌 주소 권장)
python manage.py migrate                            # 테이블 만들기
DJANGO_DEBUG=1 python manage.py seed_demo           # 시연용 예시 데이터 (DEBUG=0 이면 --force 필요)
unset DATABASE_URL                                  # 로컬 SQLite 로 돌아가기
```

모델이 바뀐 PR 을 머지할 때마다 `migrate` 를 다시 돌려요.

## 2. 백엔드 프로젝트

```bash
npm i -g vercel                                     # Vercel CLI (한 번만)
cd ~/Documents/github/a11y/oreum-backend            # 저장소 맨 위
vercel link                                         # 새 프로젝트 만들기, 이름 예: oreum-api
```

대시보드 → Settings → General → **Root Directory = `backend`** (Vercel 이 `manage.py` 를 찾아 Django 로 띄워요)

| 환경 변수 | 값 | 비고 |
|---|---|---|
| `DATABASE_URL` | Neon 연결 문자열 | Storage 연결 시 자동 |
| `DJANGO_SECRET_KEY` | 긴 무작위 문자열 | `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `DJANGO_DEBUG` | `0` | |
| `DJANGO_ALLOWED_HOSTS` | (선택) 직접 연결한 도메인 | `*.vercel.app` 주소는 자동 허용 |
| `GOOGLE_CLIENT_ID` | (PR #18 머지 후) 구글 클라이언트 id | |
| `STORAGE_BUCKET` 외 | (선택) 아래 "파일 저장소" | |

```bash
vercel env add DJANGO_SECRET_KEY production         # 값 붙여넣기
vercel env add DJANGO_DEBUG production              # 0
vercel --prod                                       # 배포
curl https://oreum-api.vercel.app/api/health        # {"status":"ok"} 면 성공
```

GitHub 연결(Settings → Git)을 해 두면 `development` 에 머지할 때마다 자동 배포돼요 (Production Branch 를 `development` 로).

## 3. 프론트 프로젝트

프론트 저장소 `main2/vercel.json` 에 [`frontend-vercel.json`](frontend-vercel.json) 내용을 넣고 (`oreum-api` 는 백엔드 프로젝트 주소로),
프론트가 API 를 부르는 주소를 같은 주소의 `/api` 로 두세요 (다른 도메인을 적으면 CORS 가 필요해져요).
Vercel 에서 Root Directory = `main2`, Framework = Vite 로 만들면 돼요.

## 4. (선택) 파일 저장소

| 환경 변수 | 예 (Cloudflare R2) |
|---|---|
| `STORAGE_BUCKET` | `oreum-plans` |
| `STORAGE_ENDPOINT_URL` | `https://<계정 id>.r2.cloudflarestorage.com` (AWS S3 면 비움) |
| `STORAGE_ACCESS_KEY_ID` / `STORAGE_SECRET_ACCESS_KEY` | 버킷 API 토큰 |
| `STORAGE_REGION` | R2 는 `auto`, S3 는 `ap-northeast-2` 등 |

버킷은 비공개로 두세요. 파일은 공개 주소로 열지 않아요.

## 알아 둘 제한

- **요청 크기 4.5MB**: Vercel 함수가 받는 요청 본문 한도예요. 기획안 파일 한도(20MB)보다 작아서, 4.5MB 넘는 파일은 Django 에 닿기 전에 `413` 으로 막혀요. 프론트에서 미리 막아 주면 좋아요.
- **첫 요청이 느릴 수 있어요**: 한동안 요청이 없으면 함수가 꺼졌다가 다시 떠요.
- **실시간 연결 없음**: 대화방·알림은 지금처럼 주기적으로 불러오는(REST) 방식이라 문제없어요.

## 참고

- Django on Vercel: https://vercel.com/docs/frameworks/full-stack/django
- Python 런타임: https://vercel.com/docs/functions/runtimes/python
- 함수 제한: https://vercel.com/docs/functions/limitations
- 한 프로젝트에 프론트·백엔드 같이 (Beta, 한 저장소 필요): https://vercel.com/docs/services
