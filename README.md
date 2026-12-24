# slime-workspace

문서 버전: main

SLIME 공개 클라이언트, 게임 서버, 에셋, 게임 엔진을 한 작업 폴더에서 관리합니다.
각 저장소는 독립적으로 커밋하고 업데이트합니다.

- [slime-frontend](https://github.com/devchan64/slime-frontend) — 클라이언트
- [slime-server](https://github.com/devchan64/slime-server) — SQLite 샘플과 PostgreSQL 게임 서버
- [slime-assets](https://github.com/devchan64/slime-assets) — 클라이언트와 게임 개발에 필요한 공개 원본
- [slime-engine](https://github.com/devchan64/slime-engine) — 공용 게임 엔진 라이브러리

## 처음 오셨다면

먼저 [공통 설치](#시작하기)를 마친 뒤 목적에 맞는 한 경로만 진행하세요.

| 하고 싶은 일 | 경로별 준비 확인 | 다음 단계 |
|---|---|---|
| 샘플 게임을 처음 플레이 | `./slime.sh doctor sample` | [SQLite 샘플](#공개-sqlite-샘플)에서 계정 생성 |
| 자체 계정으로 게임 개발 | `./slime.sh doctor game` | [PostgreSQL 최소 설정](#postgresql-자체-계정용-최소-설정)과 서비스 4개 준비 |
| 로컬 인증과 편집 도구 연동 | `./slime.sh doctor private` | [비공개 통합 환경](#비공개-통합-환경-첫-설치)에서 추가 저장소와 서비스 12개 준비 |

`doctor`는 선택한 경로에 필요한 도구와 파일을 읽고 Docker 연결을 확인합니다. 설치하거나 서비스를 시작하지 않습니다. `[필요]`가 있으면 안내된 절차를 마친 뒤 다시 실행하세요. 이 검사는 파일 존재 여부와 모드 등 사전 조건만 확인합니다. 기동 후에는 SQLite 샘플은 서버 폴더의 `docker compose ps`, TUI 서비스는 루트의 `./slime.sh dev-status`로 확인하세요.

## 시작하기

Linux에서 Git과 Python 3.10 이상의 venv·pip를 준비합니다. 서버까지 개발하려면 Python 3.12 이상을 권장합니다. 공개 플레이에는 Docker Compose와 Node.js 22, npm도 필요합니다. 아래 명령은 새 셸에서 시작합니다.

기본 설치는 위 공개 저장소 4개를 같은 경로 아래에 복제합니다. `slime-assets`는 GitHub 집계 기준 약 1.9 GiB이며 실제 다운로드 용량과 디스크 사용량은 달라질 수 있습니다. 작업 파일, npm 패키지와 Docker 이미지용 공간도 확보하세요. 프론트엔드는 이웃한 `slime-assets`에서 원장을 읽으므로 에셋 DB를 사용하지 않는 공개 샘플에도 이 저장소가 필요합니다.

```sh
git clone https://github.com/devchan64/slime-workspace.git
cd slime-workspace
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install PyYAML==6.0.3
python3 -c 'from yaml import CSafeLoader'
./slime.sh setup
./slime.sh status
```

`setup`은 [workspace.yaml](workspace.yaml)에 등록된 저장소 중 폴더가 없는 항목만 main에서 복제합니다. 기존 폴더의 브랜치와 미커밋 변경은 유지합니다. 실행 방법은 각 저장소의 README를 참고하세요.

`status`는 origin을 확인하고 브랜치, 커밋, 변경 여부를 표시합니다. 등록된 저장소가 없거나 로컬 origin 주소가 예상과 다르면 종료 코드 1을 반환합니다. 원격 접속 여부와 최신 커밋은 확인하지 않습니다. 기존 저장소의 업데이트는 각 폴더에서 변경 사항을 확인한 뒤 개별적으로 진행하세요.

첫 설치 후 새 터미널에서는 워크스페이스 루트로 이동해 `. .venv/bin/activate`를 실행합니다. `slime.sh`는 이 환경을 자동으로 찾지만 직접 실행하는 npm 명령은 현재 셸의 python3를 사용합니다. 위 import가 실패하면 LibYAML 지원 PyYAML을 설치한 뒤 진행하세요.

## 공개 SQLite 샘플

워크스페이스 루트에서 가상환경을 활성화한 상태로 시작합니다. 이 경로에서는 에셋 DB와 편집 도구가 필요 없습니다. SQLite 샘플은 아래 Compose 명령으로 실행합니다. TUI의 `api`와 `worker`는 PostgreSQL용입니다. 두 API는 기본 포트 18080을 공유하므로 동시에 실행하지 마세요.

```sh
./slime.sh doctor sample
(cd slime-server && docker compose up --build -d && docker compose ps)
```

두 서비스가 실행 중인지 확인하고 같은 루트에서 계속합니다.

```sh
# api와 worker가 실행되면 최초 한 번만 계정을 만듭니다. 비밀번호는 12~256자입니다.
(cd slime-server && docker compose exec api python -m app.community_accounts /var/lib/slime/world.sqlite3 visitor)
(cd slime-frontend && npm ci && npm run dev -- --mode community)
```

[로컬 클라이언트](http://127.0.0.1:8080/)에서 visitor로 로그인합니다. 탐사 정산 후 다시 로그인해 잔액을 확인합니다. 문제가 생기면 루트에서 `(cd slime-server && docker compose logs --tail 80 api worker)`로 두 프로세스를 확인합니다. 종료할 때는 클라이언트 터미널에서 Ctrl+C를 누른 뒤 `(cd slime-server && docker compose stop)`을 실행합니다. 다음 실행에는 루트에서 아래 명령을 사용합니다. 기존 계정과 볼륨을 유지합니다.

```sh
. .venv/bin/activate
(cd slime-server && docker compose up -d)
(cd slime-frontend && npm run dev -- --mode community)
```

## 개발 서비스 선택하기

워크스페이스 루트에서 `./slime.sh dev-commands`를 실행하면 TUI의 `STEP`과 같은 전체 시작 단계별로 작업 폴더와 명령을 표시합니다. `i` 의존성 화면에서도 전체 시작 단계와 다음 두 조건을 확인할 수 있습니다.

- **필수 의존성**(`requires`)은 선택한 서비스의 일괄 시작 계획에 자동으로 포함됩니다.
- **함께 선택 시 시작 순서**(`after`)는 두 서비스가 계획에 모두 포함될 때만 적용됩니다. 일부 서비스만 선택하면 계획의 단계 번호는 해당 대상 기준으로 다시 계산합니다.

`dev-commands`는 조회만 하며 실제 서비스 상태는 `./slime.sh dev-status`로 확인합니다. `dev.local.yaml`이 있으면 그 파일의 목록이 기본 목록을 대체합니다. 비밀번호·토큰·키 옵션, 환경 변수 할당, URL 등 민감할 수 있는 인수가 있으면 해당 인수부터 끝까지 `[REDACTED]`로 가립니다. 이 표시는 조회용이며 실제 실행 인수는 바뀌지 않습니다. 별도 표식이 없는 위치 인수와 서비스 자체 로그에는 민감한 값이 남을 수 있으므로 공유 전 확인하세요.

| 목적 | 서버 | 클라이언트 모드 |
|---|---|---|
| 공개 샘플 체험 | 위 Docker Compose 또는 서버 README의 Python 절차 | `community` |
| PostgreSQL 자체 계정 개발 | 아래 첫 실행의 game-db → worker → api | `game-dev` |
| 로컬 인증 연동 | 별도 로컬 구성의 game-db와 cognito → worker → api | `game-cognito` |

공개 기본 목록의 `frontend`는 `community`로 실행됩니다. PostgreSQL 자체 계정을 사용하려면 아래 최소 설정을 적용하세요. 터미널에서 직접 실행할 때는 PostgreSQL API가 준비된 뒤 `slime-frontend` 폴더에서 최초 한 번 `npm ci`를 실행하고 `npm run dev -- --mode game-dev`로 시작합니다. TUI와 터미널에서 같은 서비스를 중복 실행하지 마세요.

| 선택 기능 | 최초 준비와 시작 |
|---|---|
| 에셋 편집 | slime-assets에서 `./scripts/asset.sh dev install` 후 README의 DB 준비와 검사 진행. TUI의 asset-db와 assets를 사용합니다. |
| 콘텐츠 편집 | slime-server-private에서 `bash scripts/backend.sh dev setup`으로 postgres와 redis를 만든 뒤 content를 시작합니다. 기존 통합 서버의 게임 API와 중복되지 않게 `--content-only`를 유지합니다. |
| 관리 화면 | slime-workflow README에 따라 관리 환경, 렌더러와 GUI를 준비하고 gateway → gui 순으로 시작합니다. |

프론트엔드는 `vendor/`에 고정한 엔진 패키지를 사용합니다. `slime-engine`은 엔진 소스 개발용이며 별도 실행 과정이 없습니다. 별도 후원 서비스와 문서 저장소는 게임 실행에 필요하지 않습니다.

### PostgreSQL 자체 계정용 최소 설정

공개 저장소만 사용하면서 TUI에서 게임 개발 화면까지 열려면 루트에서 [최소 설정 파일](examples/dev.game.yaml)을 복사합니다. 기존 설정이 있으면 덮어쓰지 말고 필요한 항목만 대조하세요. Docker Compose, OpenSSL, sha256sum과 인접한 slime-assets가 필요합니다.

```sh
cp -n examples/dev.game.yaml dev.local.yaml
./slime.sh doctor game
```

복사되는 설정은 다음과 같습니다.

```yaml
services:
  game-db: {profile: game-db}
  worker: {profile: game-worker}
  api: {profile: game-api, after: [worker]}
  frontend:
    cwd: slime-frontend
    requires: [api]
    setup: [npm, ci]
    command: [npm, run, dev, --, --mode, game-dev]
    watch: vite
    port: 8080
```

`./slime.sh dev-commands`에서 game-dev를 확인한 뒤 `./slime.sh`를 엽니다. 아래 [첫 실행](#첫-실행) 순서대로 준비합니다. 이 구성은 비공개 저장소와 Cognito가 필요 없습니다. SQLite의 계정과 진행 정보는 PostgreSQL에 자동으로 옮겨지지 않습니다. 설정을 편집한 뒤에는 TUI를 닫았다 다시 열어야 합니다.

이 최소 설정에서 최초 준비를 마치면 `A → S → y`로 4개 서비스를 함께 시작할 수 있습니다. `frontend`만 선택하면 `worker`가 자동으로 포함되지 않으므로 먼저 실행 중인지 확인하세요. 종료할 때는 `A → X`로 대상을 확인하고 공유 중인 서비스가 없을 때만 `y`를 누릅니다.

## 구성 관리

| 파일 | 적용 범위 |
|---|---|
| [workspace.yaml](workspace.yaml) | 기본 공개 저장소 4개와 신규 복제 브랜치 |
| `workspace.local.yaml` | `setup`과 `status`가 관리할 저장소를 기본 목록에 추가 |
| `dev.local.yaml` | TUI와 `dev-commands`, `dev-status`의 기본 서비스 목록 전체를 교체 |
| [workspace.lock.yaml](workspace.lock.yaml) | 통합 검증한 커밋 조합을 기록하는 파일. 현재 `pending`이며 `setup`은 잠금 파일을 적용하지 않음 |

두 로컬 설정과 하위 저장소는 루트 Git 추적 대상에서 제외됩니다. `slime.sh`는 루트의 `.venv`를 우선 사용합니다. 인수 없이 실행하면 TUI가 열리고, `./slime.sh --help`로 명령 목록을 확인할 수 있습니다.

### 작업별 추가 저장소

비공개 통합 환경에는 공개 저장소 4개와 아래 3개가 필요합니다. 접근 권한과 Git 인증을 준비하세요. [저장소 설정 예제](examples/workspace.private.yaml)는 다음과 같습니다.

```yaml
repositories:
  slime-security: devchan64/slime-security
  slime-server-private: devchan64/slime-server-private
  slime-workflow: devchan64/slime-workflow
```

| 저장소 | 작업 범위 |
|---|---|
| `slime-security` | 로컬 Cognito와 공식 서버 전용 보호 기능 |
| `slime-server-private` | 전환 전 콘텐츠 편집 DB와 발행 서비스 유지. 신규 공통 서버 기능은 `slime-server`에서 개발 |
| `slime-workflow` | 관리 게이트웨이, GUI, 맵 편집기와 제작 도구 |

다음 3개는 담당 업무에 따라 선택합니다. 통합 서비스 12개를 시작하는 데 필요하지 않습니다. 아래에서 필요한 줄만 `workspace.local.yaml`의 기존 `repositories` 아래에 추가하세요. 처음 만드는 파일에는 `repositories:`를 한 번만 적습니다.

```yaml
repositories:
  slime-sponsor-server: devchan64/slime-sponsor-server
  slime-lore: devchan64/slime-lore
  slime-system-docs: devchan64/slime-system-docs
```

| 저장소 | 시작점 |
|---|---|
| `slime-sponsor-server` | 독립 후원 서버와 `sdk/`. 자체 README의 로컬 실행 절차를 따릅니다. 기본 포트는 18081입니다. |
| `slime-lore` | 세계관과 가람편 원고. 저장소 루트에서 `python3 scripts/check_design_docs.py`로 검사합니다. |
| `slime-system-docs` | `system/`의 시스템 명세·SYS 등록부와 `ssot/`의 수식 원장. 자체 README의 검증 절차로 의존성을 설치합니다. |

등록 후 루트에서 `./slime.sh setup`과 `./slime.sh status`를 실행합니다. 저장소를 추가해도 TUI 서비스는 자동으로 추가되지 않습니다. 문서 열람에는 서버 기동이 필요하지 않습니다.

### 게임 데이터 참조 위치

공식 맵을 검증할 때는 `slime-server/map-data.lock.yaml`을 인접한 `slime-assets` 원본과 대조합니다. 공개 전투필드 미리보기는 `slime-frontend/src/dev/community-battlefield.json`을 읽습니다. 두 경로 모두 워크스페이스의 저장소 버전을 기록하는 `workspace.lock.yaml`과 별개입니다.

## 비공개 통합 환경 첫 설치

비공개 저장소 접근 권한이 있는 개발자는 루트에서 아래 두 설정을 복사합니다. `cp -n`은 기존 파일을 건너뜁니다. 이미 사용 중인 설정이 있다면 [저장소 목록](examples/workspace.private.yaml)과 [서비스 목록](examples/dev.private.yaml)을 대조해 필요한 항목만 병합하세요.

```sh
cp -n examples/workspace.private.yaml workspace.local.yaml
cp -n examples/dev.private.yaml dev.local.yaml
```

이 구성은 12개 서비스입니다. 후원 서버, 모델 다운로드와 외부 인증 계정은 필요하지 않습니다.

**기존 환경과 분리할 때는 별도 VM이나 전용 개발 호스트를 사용하세요.** 폴더만 복제하면 고정된 Docker 프로젝트 이름과 포트가 기존 서비스에 연결될 수 있습니다. 빈 환경에서 시작하고 기존 DB 디렉터리, 비밀 파일과 `.local`은 복사하지 마세요.

### 최초 준비

Linux에서 Git, Bash, Python 3.12 이상의 venv·pip, Node.js 22와 npm, Docker Compose, curl, OpenSSL, sha256sum, tar, logrotate, flock, lsof가 필요합니다. 위 시작하기 절차로 루트 가상환경을 준비한 뒤 아래 명령을 루트에서 실행합니다. 각 단계가 성공한 뒤 다음으로 이동하세요.

```bash
. .venv/bin/activate
./slime.sh setup
./slime.sh dev-commands
(cd slime-server-private && bash scripts/backend.sh dev setup)
(cd slime-assets && ./scripts/asset.sh dev install && ./scripts/asset.sh dev setup && ./scripts/asset.sh dev check)
(cd slime-security && bash local_cognito/run.sh setup && bash local_cognito/run.sh accounts)
```

1. 앞의 두 DB 준비 명령이 편집용 PostgreSQL·Redis와 에셋 DB를 생성합니다. 에셋 검사는 Git의 HEAD를 대조하므로 Git 이력이 있는 작업 폴더에서 진행하세요.
2. 사용자 전용 test 계정이 필요하면 최초 한 번만 `(cd slime-security && bash local_cognito/run.sh accounts --configure-user)`를 실행해 비밀번호를 입력합니다. 검수용 번호 계정은 회원가입으로 생성할 수 있습니다.
3. 별도 터미널의 slime-workflow에서 [관리 도구 README](slime-workflow/README.md#시작하기)의 1~3단계를 완료합니다. 관리 환경과 hermes-mcp 설치, 프론트엔드 의존성 설치, 렌더러 설치, GUI 빌드와 `.local/content/connection.yaml` 작성까지 포함합니다. TUI의 gateway Setup만으로는 이 과정이 완료되지 않습니다. TUI로 시작할 경우 같은 서비스를 터미널에서 중복 실행하지 마세요.

### 첫 기동

루트에서 `./slime.sh doctor private`로 준비 상태를 확인하세요. 게임 DB와 인증 매핑은 아래 2단계에서 생성합니다.

루트에서 `./slime.sh`를 열고 각 서비스의 시작은 `s → y`로 진행합니다. 설치가 끝나기 전에 전체 시작을 실행하지 마세요.

1. postgres, redis, asset-db의 HEALTHY를 확인합니다. game-db를 시작해 HEALTHY가 되면 cognito를 시작하고 READY를 기다립니다.
2. api를 선택해 `u → d → y`로 게임 DB와 인증을 준비합니다. api와 worker는 이때 정지 상태여야 합니다. 인증 서비스가 준비되지 않으면 DB가 초기화된 뒤에도 인증 검사에서 실패할 수 있습니다.
3. gateway를 시작하고 아래 health 응답을 확인합니다. assets와 content를 시작하고 원장 동기화가 끝날 때까지 기다립니다. content는 `--content-only`로 실행합니다. 시작 로그의 18080 안내와 별개로 콘텐츠 API의 실제 포트는 18083입니다.
4. worker → api → frontend 순으로 시작합니다. api가 READY가 되면 gui를 시작합니다. GUI는 첫 실행 시 프론트엔드 검수 빌드를 만들기 때문에 8770 포트가 열려도 HTTP 응답까지 시간이 걸릴 수 있습니다. `l`로 빌드 진행을 확인합니다.

### 기동 확인과 종료

다른 터미널의 루트에서 실행합니다. 각 curl 명령은 HTTP 오류가 있으면 실패합니다.

```bash
./slime.sh dev-status
curl -fsS http://127.0.0.1:18765/healthz
curl -fsS http://127.0.0.1:8771/management/health
curl -fsS http://127.0.0.1:18080/readyz
curl -fsS http://127.0.0.1:8080/v1/auth/local/ready
curl -fsSL -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8770/
curl -fsS http://127.0.0.1:8791/internal/v1/content/status | python3 -c 'import json,sys; print(json.load(sys.stdin)["consumerDelivery"])'
```

[관리 화면](http://127.0.0.1:8770/)은 리디렉션 후 200, [게임 화면](http://127.0.0.1:8080/)은 game-cognito 모드로 열립니다. 에셋 전달은 `state=waiting`과 `lastSuccessAt`으로 확인합니다. `retry`와 `database-status HTTP 400`이 함께 보이면 게이트웨이가 시작할 때 읽은 연결 파일의 serviceOrigin과 assetRoot를 대조하세요. 콘텐츠 API는 인증 없는 요청에 401을 반환합니다. 인증된 확인 방법은 [콘텐츠 서버 README](slime-server-private/README.md#워크스페이스에서-콘텐츠-편집-시작)를 참고하세요.

종료할 때는 gui와 frontend, api와 worker, content와 assets 순으로 종료하고 발행 로그를 확인합니다. 그다음 gateway와 cognito를 종료하고 전용 DB와 Redis를 마지막에 정지합니다. 이후 기동에는 기존 계정과 볼륨을 유지하고 최초 설치와 전체 Setup을 생략합니다.

## 개발 서비스 TUI (Linux)

**데브 스테이지는 소스 변경을 감시하는 워치독이 실행 중인 상태입니다.** TUI는 각 서비스의 기존 워치독을 사용합니다. 먼저 각 저장소의 README에 따라 개발 의존성을 준비하세요.

```sh
./slime.sh             # 대화형 관리 화면
./slime.sh dev-status  # 서비스 상태를 한 번 출력
```

화면을 열면 2초마다 상태를 조회합니다. 서비스는 자동으로 시작되지 않습니다.

| 키 | 동작 |
|---|---|
| `u` | Setup 메뉴 열기 |
| `i` | 선택한 서비스의 생성 순서, 선행 조건, 연결 서비스와 작업별 차단 사유 확인 |
| `l` | 선택한 서비스의 로그 열기 |
| `?` 또는 `h` | 선택한 서비스의 명령·감시 조건·로그와 상태별 도움말 열기 |
| ↑ / ↓ 또는 `j` / `k` | 서비스 또는 개별 PID 선택 |
| ← / → / Enter | 하위 프로세스 접기 / 펼치기 / 전환 |
| `s` / `r` / `x` | 시작 / 재시작 / 종료 요청 |
| `y` | 요청 확인. 다른 키를 누르면 취소 |
| Space | 즉시 새로고침 |
| `q` | 서비스는 유지하고 화면만 닫기 |

도움말에서는 ↑↓ 또는 `j` / `k`로 스크롤하고 Esc, `q`, `?`, `h`로 목록에 돌아갑니다. 도움말을 보는 동안 서비스 조작 키는 작동하지 않습니다.

### 로그 보기

`l`을 누르면 최근 로그를 1초마다 갱신합니다. `Tab`으로 서비스 실행 로그, 선택한 서비스의 Setup 로그, 워크스페이스 Setup 로그를 순서대로 전환합니다. 각 파일의 마지막 32 KiB에서 최대 300줄을 표시합니다.

서비스 실행·Setup 로그는 현재 작업 디렉터리와 명령 기준으로 구분합니다. 경로 정보가 없는 기존 로그도 이전 기록으로 분류합니다. `p`를 누르면 최근 이전 기록부터 차례로 열고 마지막 기록 다음에 현재 화면으로 돌아옵니다. 워크스페이스 Setup 로그는 공통으로 유지합니다.

변경된 설정으로 처음 기록할 때 기존 파일을 `.dev-tui/<파일명>.previous-<시각>`으로 보존합니다. 같은 설정으로 다시 실행하면 현재 파일에 이어 씁니다. 터미널에서 파일 교체 후에도 따라가려면 `tail -F .dev-tui/api.log`를 사용합니다.

↑↓ 또는 PgUp/PgDn으로 이전 기록을 읽고 End로 최신 로그를 따라갑니다. Esc 또는 `q`로 목록에 돌아갑니다. 작업 중에는 목록에 대상과 경과 시간이 표시되며 다른 작업은 완료 후 실행할 수 있습니다.

### Setup 메뉴

`u`로 메뉴를 열고 대상을 검토한 뒤 `w` 또는 `d`를 누릅니다. 이어서 `y`를 눌러야 실행됩니다. Esc로 메뉴를 닫습니다.

- `w`는 워크스페이스 전체에 `./slime.sh setup`을 실행합니다. 등록된 저장소를 검사하고 없는 폴더만 복제합니다. 결과는 `.dev-tui/workspace.setup.log`에 기록됩니다.
- `d`는 선택한 서비스의 `cwd`에서 `setup` 명령을 실행합니다. 기본 프론트엔드는 `npm ci`로 의존성을 다시 설치합니다. 통합 설정의 백엔드 준비에는 DB 스키마 작업이 포함되며 GUI와 게이트웨이는 관리 환경을 공유합니다. 관련 서비스를 먼저 종료하세요. 결과는 `.dev-tui/<서비스>.service-setup.log`에 기록됩니다.

명령은 입력 없이 백그라운드에서 실행됩니다. 인증이 필요한 저장소는 터미널에서 Git 인증을 먼저 준비하세요. 실행 중에도 상태를 조회할 수 있으며 완료 후 목록 하단에 결과가 표시됩니다.

### 다중 PID 서비스 제어

기본 목록은 서비스당 한 줄입니다. 여러 PID가 있으면 ▶ 표시와 함께 접어 두며 Enter로 펼쳐 역할을 확인합니다. 한 PID가 두 역할을 겸하면 한 번만 표시합니다. 접기 상태는 TUI를 열어 둔 동안 유지됩니다.

```text
▼frontend          8080  DEV    OPEN  TUI  2개
 ├─ 실행기  1234  sh
 └─ 개발 서버  1235 :8080 수신  node
```

- 상위 행의 `s`와 `r`은 서비스 단위로 동작합니다. `x`는 TUI가 시작한 실행 그룹을 정상 종료합니다. 에셋과 분리 백엔드는 전용 종료 절차를 따릅니다.
- 하위 행에서는 실행 파일과 부모 PID를 확인할 수 있습니다. `x → y`는 선택한 PID에만 SIGTERM을 보냅니다. 실행기나 워치독이 자식을 함께 종료하거나 워치독이 서버를 다시 시작할 수 있습니다.
- 종료 확인 전에 선택한 프로세스가 사라지면 요청을 취소합니다. 종료 시점에 PID의 시작 시각과 소켓 소유 관계를 다시 검사합니다. 확인할 수 없는 PID는 제어하지 않습니다.

### 다른 터미널에서 시작한 서버 종료

1. 목록에서 서비스와 포트를 선택합니다. 예를 들어 `./slime.sh dev-status`의 `2개  1234, 1235*`에서 별표가 붙은 1235가 포트를 열고 있습니다. 목록의 하위 행에서 두 PID를 한 줄씩 확인할 수 있습니다.
2. `x`를 누르고 외부 종료 안내에 표시된 포트, PID, 실행 파일 이름을 확인합니다. `y`를 누르면 해당 프로세스에만 SIGTERM을 보냅니다. 다른 키는 취소합니다.
3. Linux에서 같은 사용자의 단일 수신 프로세스가 확인되어야 합니다. 확인 중 프로세스나 소켓이 바뀌면 종료하지 않습니다. 외부 감시기가 서버를 다시 실행할 수 있으므로 종료 후 포트 상태를 확인하세요.

### 상태 읽기

터미널에서 초록색은 감시 프로세스 또는 에셋 API가 감지되고 포트도 열린 상태입니다. 노란색은 시작 대기·포트 단독 사용·확인 요청·경고를, 빨간색은 작업 실패와 로그 오류를 표시합니다. 청록색은 제목과 진행 안내에 사용합니다. 선택한 행은 `>`와 반전으로 표시합니다.

`NO_COLOR=1 ./slime.sh`로 색상을 끌 수 있습니다. `./slime.sh dev-status` 결과를 파일이나 파이프로 보낼 때는 자동으로 색상을 제외합니다.

| MODE | 의미 |
|---|---|
| `DEV` | 작업 폴더와 명령 인수가 설정에 일치하는 워치독을 감지했습니다. 감시 PID와 포트 수신 PID가 다르면 두 번호를 모두 표시합니다. |
| `API` | 에셋 API 프로세스를 감지했습니다. 소스 워치독 집계에서 제외합니다. |
| `WAIT` | TUI가 시작한 실행기는 있지만 워치독은 아직 감지되지 않았습니다. |
| `OTHER` | 워치독과 TUI 실행기가 감지되지 않았지만 포트가 열려 있습니다. |
| `OFF` | 워치독, TUI 실행기, 열린 포트가 모두 감지되지 않았습니다. |

`TCP`의 `OPEN`은 127.0.0.1의 지정 포트에 연결됐다는 뜻입니다. `DEV`와 `OPEN`은 각각 프로세스와 연결 여부를 표시합니다. 실제 소스 변경 반영이나 앱 준비 상태까지 검사하지는 않습니다. `WAIT`가 길어지거나 시작 직후 `OFF`로 돌아오면 다른 터미널에서 로그를 확인하세요.

```sh
tail -f .dev-tui/frontend.log
```

### 에셋 서버 관리

`dev.local.yaml`을 사용한다면 [통합 설정 예제](examples/dev.private.yaml)의 `asset-db`와 `assets`를 함께 등록하세요. 기본 포트는 8791입니다. 에셋 서버의 설정을 변경했다면 `profile: assets` 아래에 같은 들여쓰기로 `port`를 지정하세요.

1. 최초 설치 시 `slime-assets`에서 `./scripts/asset.sh dev install`을 실행합니다. TUI에서 `assets`를 선택하고 `u → d → y`로 개발 DB와 계정을 준비합니다. 기존 환경은 마이그레이션이 필요할 때만 Setup을 실행하세요.
2. `s`는 `./scripts/asset.sh dev start`로 DB를 시작하고 원장을 동기화한 뒤 API와 발행·전달 워커를 실행합니다. 파일 전달에는 관리 게이트웨이가 필요합니다. DB 변경과 전달 상태를 감시하며 Python 소스 변경은 `r`로 반영합니다.
3. 에셋 종료 시에는 API 프로세스에만 종료 신호를 보냅니다. 종료 발행을 위해 실행 그룹 종료를 최대 60초 기다립니다. 시간 초과 시 강제 종료와 재기동을 보류합니다. `l`로 발행 오류와 충돌 여부를 확인하세요. DB는 계속 실행됩니다.

### 게임 서버와 인프라

[비공개 통합 설정](examples/dev.private.yaml)의 12개 서비스와 기본 포트입니다. 현재 적용된 목록은 `./slime.sh dev-commands`에서 확인하세요.

`./slime.sh dev-status`에서 `INFRA`는 Compose 서비스와 로컬 인증 서비스, `SERVER`는 API와 worker, `TOOL`은 개발 도구, `CLIENT`는 프론트엔드입니다. `DOC`는 Docker에서 관리한다는 표시입니다. 컨테이너를 제어할 때는 프로젝트·서비스·구성 파일과 포트를 대조합니다. 포트를 전달하는 Docker 프로세스에는 신호를 보내지 않습니다.

| 서비스 | 포트 | 용도 |
|---|---:|---|
| game-db | 15433 | slime-server 전용 PostgreSQL, 별도 볼륨 |
| cognito | 18765 | 선택형 비공개 개발 인증 서비스 |
| worker | 없음 | slime-server의 게임 worker |
| api | 18080 | slime-server의 PostgreSQL 게임 API |
| postgres | 15432 | 기존 콘텐츠 편집 환경의 PostgreSQL |
| redis | 16379 | 기존 편집 환경과 함께 관리하는 Redis |
| content | 18083 | 기존 편집 API와 원장 발행 worker |
| asset-db | 25432 | 에셋 전용 PostgreSQL |
| assets | 8791 | 에셋 API와 발행·전달 worker |
| gateway | 8771 | 관리 명령 게이트웨이. 준비 확인은 `/management/health` |
| gui | 8770 | [관리 화면](http://127.0.0.1:8770/). 준비 확인은 `/management/gui-health` |
| frontend | 8080 | [게임 클라이언트](http://127.0.0.1:8080/). 통합 설정에서는 `game-cognito` 모드 |

게이트웨이가 함께 시작하는 Agent Hub MCP는 기본적으로 8772와 8773을 사용합니다. 두 포트도 비워 두세요. TUI에서는 gateway 한 행으로 관리합니다.

상단 `INFRA`는 TCP 연결과 HEALTHY를 모두 확인한 컨테이너 및 READY인 로컬 인증 서비스 수, `DEV`는 감시 프로세스를 감지한 서비스 수입니다. 포트가 없는 worker의 TCP는 `N/A`로 표시합니다. 목록에서 `i`를 누르거나 `u`로 Setup을 열면 선택한 서비스의 준비 순서와 현재 의존성 상태가 표시됩니다. 개별 시작(`s`)은 선행 서비스를 자동으로 시작하지 않습니다. 일괄 시작(`S`)은 필수 의존성을 계획에 포함합니다.

#### 첫 실행

1. `game-db`에서 `s → y`를 누릅니다. `NEW`면 전용 컨테이너와 영구 볼륨을 만들고, 정지 상태라면 기존 컨테이너를 시작합니다. `HEALTHY`를 확인합니다.
2. 아래 비공개 로컬 구성을 쓸 때는 `cognito`에서 최초 한 번 `u → d → y`로 설치한 뒤 `s → y`로 시작하고 READY를 확인합니다. `api`에서 `u → d → y`로 개발 환경을 준비합니다. API와 worker가 공유하는 가상환경, 맵·삽화 검사, DB 마이그레이션, 역할 권한과 채널 초기화를 수행합니다. 자체 계정 모드에서 새 계정이 필요하면 별도 터미널에서 `cd slime-server && bash scripts/dev_game.sh account visitor`를 실행합니다.
3. `worker`, `api` 순서로 각각 `s → y`를 누릅니다. `OPEN`은 TCP 연결, `READY`는 API의 `/readyz`가 DB에서 worker와 실행 설정 일치를 확인했다는 의미입니다. 포트가 없는 worker는 프로세스 상태를 표시합니다.
4. frontend에서 최초 한 번 `u → d → y`로 npm 의존성을 설치하고 `s → y`로 시작합니다. [게임 화면](http://127.0.0.1:8080/)에서 선택한 모드의 계정으로 로그인하고 첫 캐릭터를 만듭니다. 종료는 frontend → api → worker → game-db 순으로 각각 `x → y`를 사용합니다. 다른 사용자가 공유하는 DB는 유지하세요.
5. 시작 전 `SETUP`이 표시되면 해당 서비스 설치 기록과 의존성을 확인하세요. 게임 Setup을 다시 실행할 때는 먼저 API와 worker를 종료하세요. 혼자 실행하는 API는 worker가 준비될 때까지 `HTTP 503`로 표시됩니다.

게임은 Redis, 편집 DB, 편집 API 없이 실행할 수 있습니다. 기존 계정과 플레이 데이터는 새 DB로 자동 복사하지 않습니다. 별도 편집 환경이 필요한 경우에만 `postgres`와 `redis`를 시작하고 `content`를 실행합니다. 기존 편집 API와 종료 발행은 전환 전 소유 경로를 유지합니다. `content`의 Setup은 게임 Setup과 별개입니다.

#### 개별 제어

- 컨테이너 행에서 `s`, `x`, `r`은 지정한 서비스 하나에만 적용합니다. 정지할 때 볼륨을 유지합니다. 기존 편집·에셋 DB의 컨테이너가 없으면 각각 `content`, `assets`의 Setup에서 먼저 준비합니다.
- 의존하는 게임 프로세스가 실행 중이면 DB 정지·재시작 확인창에 이름을 표시합니다. 확인 중 대상이 바뀌면 취소합니다. 편집 또는 에셋 API가 실행 중이면 해당 DB를 정지하기 전에 API 종료와 발행을 마쳐야 합니다.
- Docker 상태 조회 실패, 포트 충돌, 같은 프로젝트 안의 중복 컨테이너는 제어하지 않습니다. 상태는 `./slime.sh dev-status`, 실행 명령의 출력은 TUI의 `l`에서 확인합니다.

### 서비스 등록과 재시작

기본 목록은 인접한 공개 저장소에 따라 게임 DB와 서버, 에셋 DB와 서버, 프론트엔드를 표시합니다. 워크스페이스의 `dev.local.yaml`은 기본 목록을 대체하는 Git 제외 파일입니다. 전체 설정은 편집 도구와 개발 도구를 포함합니다.

[전체 서비스 설정 파일](examples/dev.private.yaml)을 열어 항목을 확인하세요. 새 환경에서 적용하는 방법은 [비공개 통합 환경 첫 설치](#비공개-통합-환경-첫-설치)를 따릅니다.

- `cwd`는 워크스페이스 기준 작업 폴더입니다. `command`에는 포그라운드 명령을 적습니다. `requires`는 먼저 준비할 서비스 이름 목록입니다.
- `after`는 일괄 작업에 함께 포함된 서비스 사이의 순서만 지정합니다. 전체 서비스 설정에서 `frontend`를 시작하면 `requires`에 명시한 `api`와 `cognito`가 포함됩니다. `api`의 `after`에만 있는 `worker`는 자동 추가되지 않습니다. 개별 시작·종료 조건에도 영향을 주지 않습니다.
- 설정을 읽을 때 두 목록의 미등록 서비스, 자기 참조, 목록 내 중복, 순환 의존성을 검사합니다. 사용하지 않는 서비스를 설정에서 제거하면 그 이름을 참조하는 항목도 정리하세요.
- `watch`는 워치독 스크립트 경로의 끝부분입니다. `flags`를 지정하면 해당 인수가 모두 있어야 `DEV`로 표시합니다. 게이트웨이와 GUI는 각각 `--watch`로 실행하세요.
- `OWN`이 `TUI`인 서비스는 `x`로 종료할 수 있습니다. 기본적으로 `r`은 해당 실행 그룹에 SIGTERM을 보내고 종료를 확인한 뒤 `command`를 다시 실행합니다. 다른 터미널에서 시작한 서비스도 `x`로 종료할 수 있습니다. 기본 재시작은 TUI가 시작한 서비스에만 적용됩니다.

외부 관리자가 재시작을 담당한다면 해당 서비스의 `command`와 같은 들여쓰기에 다음과 같이 `restart`를 추가하세요. 예시의 유닛 이름은 실제 환경에 맞게 바꾸세요.

```yaml
    restart: [systemctl, --user, restart, my-vite.service]
```

`restart`를 지정하면 `r`은 소유 여부와 관계없이 그 명령만 실행합니다. 실행 제한은 120초입니다. `command`와 `restart` 모두 셸을 거치지 않는 인수 배열이므로 신뢰하는 명령만 등록하세요.

### 서비스 일괄 시작과 종료

서비스 행에서 대문자 `S` 또는 `X`로 시작·종료 계획을 열고 `y`로 실행합니다. 선택 표시가 없으면 현재 서비스가 대상입니다. 전체 시작은 `A → S → y`, 전체 종료는 `A → X → y`입니다. 개별 PID는 기존 `x`로 제어합니다.

| 키 | 동작 |
|---|---|
| m / g | 현재 서비스 선택 전환 / 현재 그룹으로 선택 교체 |
| A / C | 전체 선택 / 선택 해제 |
| i | 필수 조건, 함께 실행할 때의 순서와 연결 서비스 확인 |
| Esc / b | 목록 복귀 / 진행 기록 다시 열기 |
| c / t | 진행 중단 요청 / 이전 대상의 최신 계획 재검사 |

목록의 별표는 선택한 서비스입니다. 80열 이상에서는 전체 시작 단계가, 100열 이상에서는 필수 의존성도 표시됩니다. 계획의 단계 번호는 선택한 대상에 맞춰 다시 계산합니다. 선택은 작업 후에도 유지됩니다.

실행 직전에 상태가 달라지면 계획을 다시 확인해야 합니다. 시작 시 이미 실행 중인 서비스는 준비 여부만 확인하며 Setup과 재시작을 자동 수행하지 않습니다. 외부 프로세스나 선택하지 않은 서비스가 사용하는 필수 의존성은 일괄 종료할 수 없습니다. 에셋 서비스 종료 시 발행이 진행될 수 있습니다.

실패하거나 준비 대기 시간이 초과되면 후속 실행을 중단합니다. 중단 요청은 준비 대기를 깨우고 실행 중인 개별 명령은 마칠 때까지 기다립니다. 이미 완료한 변경은 유지합니다. 원인을 해결한 후 `t → y`로 재시도하면 현재 상태를 기준으로 필요한 작업만 수행합니다.

시작 계획에는 선택한 서비스와 그 서비스의 필수 의존성을 재귀적으로 포함합니다. 종료 계획은 명시한 대상만 정렬해 공유 DB가 자동으로 포함되지 않도록 합니다. 같은 단계 안에서는 설정 파일의 나열 순서를 유지합니다.

위 12개 서비스 구성에서 전체 시작은 1단계부터, 전체 종료는 5단계부터 진행하는 순서입니다.

| 단계 | 서비스 |
|---|---|
| 1 | game-db, postgres, redis, asset-db, cognito |
| 2 | gateway |
| 3 | worker, assets, content |
| 4 | api |
| 5 | gui, frontend |

### 서비스 준비 검사

i와 Setup 화면에 준비 조건과 대기 제한 시간을 표시합니다. timeout은 일괄 시작 시 준비 대기 시간으로 기본 60초이며 1~3600 사이의 정수를 사용합니다. 기존 개별 시작은 실행기 시작 후 목록을 갱신합니다.

| 대상 | healthcheck | 준비 조건 |
|---|---|---|
| Compose 인프라 | docker | RUNNING, TCP 연결, HEALTHY |
| 게임 worker | process | 동일 감시 PID 집합을 두 번 연속 확인 |
| 게임 API | /readyz | 감시 프로세스, TCP 연결, HTTP 200 |
| 관리 게이트웨이 | /management/health | 감시 프로세스, TCP 연결, HTTP 200 |
| 개발용 Cognito | /healthz | 인증 프로세스, 포트와 로컬 HTTP 200 |
| game-cognito 프론트엔드 | cognito-login | Vite 모드와 인증 API 준비 경로 확인 |
| game-dev 프론트엔드 | game-login | Vite 실행 모드와 자체 계정 로그인 경로 확인 |
| 에셋·콘텐츠·GUI·기타 프론트엔드 | tcp | 감시 프로세스와 TCP 연결 |

일반 TCP 서비스의 healthcheck에는 로컬 HTTP 경로를 지정할 수 있습니다. 등록한 포트의 127.0.0.1로만 GET을 보내며 인증 정보를 전송하지 않습니다. HTTP 오류는 상태 코드로, 연결 실패는 NO REPLY로 표시합니다. TCP 검사는 로그인이나 원장 발행의 성공을 보장하지 않습니다.

준비 대기 함수는 0.5초 간격으로 재검사합니다. 대기 취소나 시간 초과 시 서비스를 강제 종료하거나 재시작하지 않습니다.

### 개발용 Cognito 연결

개발용 Cognito 연결은 [비공개 통합 설정](examples/dev.private.yaml)을 기준으로 합니다. 공개 기본 목록은 비공개 저장소에 의존하지 않습니다. 기존 실행 환경에서 바꿀 때는 게임 진행을 저장하고 frontend → api를 종료하고 전체 Setup이 필요한 경우에만 worker를 종료한 다음 TUI를 다시 엽니다. 기존 서비스에 연결된 브라우저와 실시간 연결은 끊깁니다. 콘텐츠 편집 서비스와 DB는 종료하지 않습니다.

1. game-db의 HEALTHY를 확인합니다. cognito에 SETUP이 표시되면 u → d → y로 준비하고 s → y로 시작합니다.
2. cognito가 READY이고 게임 Setup이 유효하면 api에서 u → a → y로 인증만 준비합니다. 이때 worker는 유지할 수 있습니다. 신규 설치나 게임 의존성 변경 시에는 worker도 종료하고 api에서 u → d → y를 실행합니다. 기존 게임 Setup과 개발 전용 계정 매핑을 함께 준비합니다. worker의 Setup만으로는 인증 연결이 준비되지 않습니다.
3. worker → api → frontend 순으로 시작합니다. api는 /readyz와 /v1/auth/local/ready를 모두 검사합니다. frontend는 game-cognito 실행 모드와 프록시를 통한 인증 경로를 검사합니다.
4. http://localhost:8080/ 에서 로그인합니다. test는 사용자 전용입니다. 검수 계정은 가입된 test00~test09만 사용합니다. 이전 게임 DB의 캐릭터와 진행 상황은 복사하지 않습니다.

MODE!는 이전 Vite 모드, AUTH MODE는 개발 인증 경로가 없는 API, AUTH ERR는 인증 서비스 연결·발급 키·DB 준비 오류를 뜻합니다. 로그인과 회원가입을 시작하기 전에도 같은 개발 인증 준비 상태를 확인합니다. cognito, api, frontend 세 행을 함께 확인하세요. 세션은 한 시간 동안 유효하며 만료 후 다시 로그인합니다.

### PostgreSQL 개발 계정 로그인

자체 계정 모드는 공개 game-api 프로필과 frontend의 npm run dev -- --mode game-dev 명령을 조합합니다. 이 경우 cognito 관련 의존성과 API 명령 재정의를 제외합니다. 인증 방식까지 전환할 때는 기존 frontend와 api를 종료하고 설정을 변경한 뒤 TUI를 다시 열어 api와 frontend를 순서대로 시작하세요. 이미 자체 계정 API를 사용하고 클라이언트 모드만 바꿨다면 frontend만 다시 시작합니다. 열려 있는 게임 화면의 메모리 세션은 사라집니다. http://localhost:8080/ 에서 개발 서버에 등록한 계정으로 로그인합니다. 기존 Cognito 계정은 자동 이전되지 않습니다. 계정 생성 절차는 첫 실행 항목에 있습니다.

- api의 READY는 게임 DB와 worker 설정 일치를 뜻합니다.
- frontend의 READY는 game-dev 모드로 실행한 Vite에서 로그인 경로로 GET을 보내 HTTP 405와 Allow 헤더의 POST를 확인했다는 뜻입니다. 비밀번호를 전송하거나 세션을 만들지 않습니다.
- MODE!는 실행 모드 불일치, MODE?는 실행 프로세스 확인 실패입니다. AUTH 오류가 표시되면 api와 Vite 프록시를 확인하세요.
- game-dev는 18765 포트의 개발용 Cognito를 사용하지 않습니다. 기본 공개 샘플은 community 모드를 유지합니다.
