# slime-workspace

문서 버전: main

SLIME 공개 클라이언트, 게임 서버, 에셋, 게임 엔진, 개발 도구를 한 작업 폴더에서 관리합니다.
각 저장소는 독립적으로 커밋하고 업데이트합니다.

- [slime-frontend](https://github.com/devchan64/slime-frontend) — 클라이언트
- [slime-server](https://github.com/devchan64/slime-server) — SQLite 샘플과 PostgreSQL 게임 서버
- [slime-assets](https://github.com/devchan64/slime-assets) — 클라이언트와 게임 개발에 필요한 공개 원본
- [slime-engine](https://github.com/devchan64/slime-engine) — 공용 게임 엔진 라이브러리
- [slime-workflow](https://github.com/devchan64/slime-workflow) — 워크플로 GUI, 맵 편집기와 제작 도구

## 처음 오셨다면

먼저 [공통 설치](#시작하기)를 마친 뒤 목적에 맞는 한 경로만 진행하세요.

| 하고 싶은 일 | 경로별 준비 확인 | 다음 단계 |
|---|---|---|
| 샘플 게임을 처음 플레이 | `./slime.sh doctor sample` | [SQLite 샘플](#공개-sqlite-샘플)에서 계정 생성 |
| 자체 계정으로 게임 개발 | `./slime.sh doctor game` | [PostgreSQL 최소 설정](#postgresql-자체-계정용-최소-설정)과 서비스 4개 준비 |
| 워크플로 GUI와 맵 편집기 실행 | [워크플로 설치와 기동](#워크플로-설치와-기동) | TUI에서 gui 일괄 시작으로 gateway와 gui 기동 |

`doctor`는 선택한 경로에 필요한 도구와 파일을 읽고 Docker 연결을 확인합니다. 설치하거나 서비스를 시작하지 않습니다. `[필요]`가 있으면 안내된 절차를 마친 뒤 다시 실행하세요. 이 검사는 파일 존재 여부와 모드 등 사전 조건만 확인합니다. 기동 후에는 SQLite 샘플은 서버 폴더의 `docker compose ps`, TUI 서비스는 루트의 `./slime.sh dev-status`로 확인하세요.

## 코드 변경을 시작할 때

먼저 [공통 작업 지침](AGENTS.md)과 변경할 저장소의 `AGENTS.md`를 읽습니다. 아래 경로는 각 저장소의 루트 기준입니다. 설치와 실행이 목적이라면 [시작하기](#시작하기)로 이동하세요.

| 변경할 동작 | 처음 읽을 코드 | 변경 전후에 대조할 내용 |
|---|---|---|
| 설치·버전 고정·기동 준비 | [저장소 목록](workspace.yaml) → [설치와 잠금 확인](scripts/workspace.py) → [준비 검사](scripts/doctor.py) | [고정 커밋](workspace.lock.yaml)과 실제 체크아웃을 구분합니다. [환경 준비 검사 사례](scripts/test_game_setup.py)에서 변경 후 다시 설치해야 하는 조건을 확인합니다. |
| 로그인·화면·터미널 | [프론트엔드 업무별 안내](https://github.com/devchan64/slime-frontend/blob/main/docs/onboarding.md) → `src/main.tsx` 또는 `scripts/text-client.mjs` | 실행 모드와 상태 소유자를 확인합니다. 세션 전환 중 지연된 응답이 새 캐릭터에 반영되는지, 재시도에 원래 요청이 쓰이는지 확인합니다. |
| 게임 명령·저장·정산 | [서버 코드 안내](https://github.com/devchan64/slime-server/blob/main/README.md#서버-코드를-처음-읽을-때) → `app/community_world.py` 또는 `app/application/` | SQLite 샘플에서는 탐사 접수와 정산을 나눠 봅니다. `tests/test_community_receipts.py`에서 재접속과 중복 지급 방지를 확인합니다. PostgreSQL의 도메인 의존 방향은 `tests/test_domain_boundaries.py`에서 확인합니다. |
| 공용 계산·렌더링 | [엔진 패키지 안내](https://github.com/devchan64/slime-engine/blob/main/README.md) → `python/slime_engine/` 또는 `src/` | 게임별 입력은 호출부에서 찾습니다. 전투 이동은 `python/tests/test_battle_routes.py`, 공개 모듈 경계는 `tests/entrypoints.test.mjs`에서 확인합니다. |
| 에셋 조회·등록·발행 | [에셋 서비스 안내](https://github.com/devchan64/slime-assets/blob/main/asset_service/ONBOARDING.md) → `asset_service/ledger_sync.py` | `run_local_ledger_sync`가 읽는 DB·파일 이력과 발행 대기 상태를 `asset_service/test_ledger_sync.py`에서 대조합니다. 조회와 발행의 부작용을 구분합니다. |
| 관리 화면·제작 명령 | [관리 UI 안내](https://github.com/devchan64/slime-workflow/blob/main/docs/management-ui.md) → `gui/managementCommand.js` → `workflow/common/management_gateway.py` | `execute_management_command`의 서비스 선택과 실패 응답을 `workflow/tests/test_management_dispatch.py`에서 확인합니다. |

여러 저장소에 걸친 변경은 다음 순서로 검토합니다.

1. 사용자 입력에서 출발해 실제 값을 쓰는 함수를 찾습니다. 요청이 실패했을 때 이미 저장된 값과 다시 실행할 수 있는 단계를 기록합니다.
2. 값의 소유 저장소에서 정상 처리와 실패·재시도를 먼저 확인합니다. 예를 들어 이동 제한을 바꿀 때는 서버가 전달하는 맵 설정과 엔진의 이동 판정을 구분합니다.
3. 소비자가 사용하는 API 응답, 발행본 또는 잠금 버전으로 연결을 확인합니다. 렌더러는 엔진 → 프론트엔드의 `packages/` → 워크플로 순서로 따라갑니다. 생성물의 수정 위치는 원본 저장소에서 찾습니다.

## 시작하기

Linux에서 Git과 Python 3.10 이상의 venv·pip를 준비합니다. 서버까지 개발하려면 Python 3.12 이상을 권장합니다. 공개 플레이에는 Docker Compose와 Node.js 22, npm도 필요합니다. 아래 명령은 새 셸에서 시작합니다.

기본 설치는 위 공개 저장소 5개를 같은 경로 아래에 복제합니다. `slime-assets`는 GitHub 집계 기준 약 1.9 GiB이며 실제 다운로드 용량과 디스크 사용량은 달라질 수 있습니다. 작업 파일, npm 패키지와 Docker 이미지용 공간도 확보하세요. 프론트엔드는 이웃한 `slime-assets`에서 원장을 읽으므로 에셋 DB를 사용하지 않는 공개 샘플에도 이 저장소가 필요합니다.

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

통합 검증한 공개 저장소 5개의 버전을 재현하려면 새 작업 폴더에서 위 설치 명령 중 `./slime.sh setup` 대신 `./slime.sh setup --locked`를 실행하세요. [잠금 파일](workspace.lock.yaml)에 기록한 커밋이 각 원격 저장소에 있어야 합니다. 누락된 저장소는 해당 커밋으로 복제합니다(detached HEAD). `workspace.local.yaml`의 추가 저장소는 제외합니다. 기존 폴더는 변경하지 않으며 커밋이 다르거나 미커밋 작업이 있으면 종료 코드 1을 반환합니다. 잠금 파일은 공개 샘플 빌드, SQLite 탐사 정산·재접속, 엔진, 게임 발행과 맵·삽화 원본 검사를 통과한 조합으로 갱신합니다.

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

## 워크플로 설치와 기동

[공통 설치](#시작하기) 후 Linux에서 Bash, curl, tar, Python 3.14와 venv·pip, Node.js 22, npm을 준비하세요. Agent Hub의 Hermes MCP 설치에는 Python 3.14가 필요합니다. 신규 설치 시 공통 설치의 가상환경도 `python3.14 -m venv .venv`로 만드세요. 기본 설정에서는 8770~8773 포트가 비어 있어야 합니다. 파일 조회용 관리 화면에는 게임 서버, 에셋 DB, 별도 연결 파일이나 GPU가 필요 없습니다.

GUI는 첫 기동 때 프론트엔드 검수 빌드(`npm run build:review`)를 자동 실행합니다. 이때 `logrotate`와 `flock`이 필요합니다. 아래 명령을 **TUI를 실행할 셸에서** 먼저 확인하세요. 설치되어 있어도 일반 사용자 PATH에 `/usr/sbin`이 없으면 검수 빌드가 실패합니다.

```bash
export PATH="$PATH:/usr/sbin:/sbin"
command -v logrotate && command -v flock
```

두 경로가 모두 출력되지 않으면 Ubuntu·Debian에서 `sudo apt-get update && sudo apt-get install logrotate util-linux`를 실행한 뒤 다시 확인하세요. 설치와 기동은 일반 사용자로 진행합니다.

### Setup 메뉴로 바로 설치하기

1. 루트에서 `./slime.sh`를 실행하고 **gateway** 행에서 `u → f`를 누릅니다. 설치 목록을 확인하고 `y`로 승인합니다. 관리 Python 환경과 Hermes MCP 중 누락된 항목을 준비합니다.
2. 완료 후 **gui** 행에서 `u → f → y`를 실행합니다. 관리 환경, 프론트엔드 의존성, 필드·전투 렌더러, GUI 의존성과 번들 중 빠진 항목을 순서대로 설치합니다. `npm ci`는 표시된 폴더의 `node_modules`를 교체합니다. 렌더러의 검증 기준인 `manifest.yaml`이 없으면 Git 인덱스에서 누락된 파일만 복원합니다. 렌더러는 아래 지정 커밋에서 임시로 빌드하며 `SLIME_RENDERER_RELEASE_PATH`를 지정하면 해당 배포본을 사용합니다.
3. `l → Tab`으로 설치 로그를 확인하세요. 실패하면 다음 단계로 넘어가지 않습니다. 원인을 해결한 뒤 `u`에서 다시 확인하세요. 실행기 권한만 복구했다면 `u → f`를 다시 눌러 남은 항목을 설치하세요.
4. 두 행의 필수 누락이 사라지면 수동 설치 단계를 건너뛰고 **gui**에서 `c → m → s → y`로 시작합니다. 아래 3단계의 준비 상태와 HTTP 응답을 확인하세요.

`f`는 현재 서비스의 누락 항목만 처리합니다. 설치 전에 gateway와 gui가 중지되어야 하며 프론트엔드 의존성을 설치할 때는 해당 프론트엔드도 중지해야 합니다. 서비스는 자동으로 종료하거나 시작하지 않습니다. 저장소 복제는 `u → w`, 기존 관리 환경 재설치는 `u → d`를 사용하세요. 시스템 도구는 위 절차로 준비하세요. 같은 실행기를 쓰는 로컬 설정에도 적용됩니다.

| 대상 | 시작 전 확인 |
|---|---|
| 공통 | 실행 스크립트와 관리 Python의 실행 권한 |
| gateway | Agent Hub용 Hermes MCP Python |
| gui | 관리 UI Python, Node.js와 npm, 필드·전투 렌더러 파일 |
| review | 관리 UI Python, Node.js와 npm, 프런트엔드 원본 |
| 최초 검수 빌드 | 프론트엔드 Vite, logrotate, flock |

프론트엔드 경로는 `--frontend-repo`, `FRONTEND_REPOSITORY_PATH`, 인접한 `slime-frontend` 순으로 선택합니다. 상대 경로는 `slime-workflow` 기준입니다. `--ui-bundle`로 검수 번들을 제공하면 원본은 확인하고 검수 빌드 도구 검사는 생략합니다.

GUI 의존성과 번들은 감시기도 자동 설치·빌드할 수 있어 시작을 차단하지 않습니다. 검수 캐시 기록이 있으면 Vite·logrotate·flock 누락도 시작을 차단하지 않습니다. `f`를 누르면 이 경우에도 누락된 GUI 의존성·번들과 Vite를 설치합니다. 캐시 재사용 여부는 검수 서비스가 소스와 대조해 결정하므로 다시 빌드할 때는 세 항목이 필요합니다. 파일 검사로 패키지 정상 동작이나 렌더러 해시까지 보장하지는 않습니다.

필수 항목이 빠지면 개별 시작·재시작과 일괄 시작 계획을 차단합니다. 이미 실행 중인 서비스는 일괄 시작 시 그대로 유지하고 준비 상태만 확인합니다. 종료는 설치 검사로 차단하지 않습니다.

### 1. 관리 환경 설치

워크스페이스 루트에서 Bash로 시작합니다. 아래 설치와 빌드는 같은 터미널에서 순서대로 실행하세요. 메뉴 설치를 마쳤다면 이 수동 절차는 생략하세요. TUI의 `d`는 첫 번째 setup 명령만 실행합니다. 게이트웨이와 함께 시작하는 Agent Hub에는 hermes-mcp 설치도 필요합니다.

```bash
cd slime-workflow
./scripts/workflow.sh setup --scope management
./scripts/workflow.sh setup --scope hermes-mcp
. .venv/bin/activate
python3 -c 'from yaml import CSafeLoader'
npm ci --prefix ../slime-frontend
```

### 2. 필드와 전투 렌더러 설치

채택된 렌더러와 해시가 일치하도록 두 저장소의 지정 커밋을 별도 디렉터리에 추출해 빌드합니다. 전체 Git 이력이 필요합니다. 렌더러 버전이 바뀌었거나 배포본이 있으면 [렌더러 설치 안내](https://github.com/devchan64/slime-workflow#2-렌더러-설치)에서 해당 버전의 절차를 따르세요.

```bash
(
  set -eo pipefail
  . .venv/bin/activate
  mkdir -p .tmp
  build_root=$(mktemp -d "$PWD/.tmp/renderer.XXXXXXXX")
  mkdir "$build_root/slime-frontend" "$build_root/slime-assets"
  git -C ../slime-frontend archive b23e066cde6ffff60156885850768882566ff5d0 | tar -xf - -C "$build_root/slime-frontend"
  git -C ../slime-assets archive e7d9f83ee6fc1cea2235a6c64659b4c86b932b00 | tar -xf - -C "$build_root/slime-assets"
  npm ci --prefix "$build_root/slime-frontend"
  npm --prefix "$build_root/slime-frontend" run build:field-renderer
  npm --prefix "$build_root/slime-frontend" run build:battle-renderer
  SLIME_RENDERER_RELEASE_PATH="$build_root/slime-frontend/.tmp" ./scripts/workflow.sh setup --scope renderer
)
```

### 3. GUI 빌드와 기동

```bash
npm ci --prefix gui
npm run build --prefix gui
./scripts/workflow.sh doctor
deactivate
cd ..
./slime.sh dev-commands
./slime.sh
```

`doctor` 결과에서 `management_python`, `management_ui_python`, `frontend_source`, `hermes_mcp`가 모두 `present`인지 확인하세요. 이미지 생성 패키지나 모델의 누락은 관리 화면 기동을 막지 않습니다. Docker에 연결하지 않은 환경에서 DB 행에 `DOCKER?`가 표시되어도 워크플로만 실행할 수 있습니다.

1. 목록에 `gateway`, `gui`, `review`가 보이는지 확인하세요. 없다면 `slime-workflow/scripts/workflow.sh`가 있는지, `dev.local.yaml`이 기본 목록을 교체했는지 확인하세요. PostgreSQL 최소 설정은 게임 서비스 4개만 표시합니다.
2. 공개 기본 목록에서 `c`로 선택을 해제하고 `gui` 행에서 `m → s`를 누르세요. `gateway → gui` 순서를 확인하고 `y`로 시작합니다. 개별 시작은 선택을 해제한 뒤 gateway에서 `s → y`를 누르고 준비된 뒤 gui에서 반복합니다.
3. 게이트웨이와 GUI가 모두 `READY`인지 확인하세요. GUI는 검수 서비스의 준비를 기다리지 않습니다. 시간 초과 시 `l`로 GUI 로그를 확인하세요.

기동 후에는 아래 [준비 상태 확인](#준비-상태-확인) 명령으로 관리 화면 응답을 확인하세요. 종료할 때는 Esc로 목록에 돌아와 `gui` 행에서 `g → x`를 누르고 `gui → gateway` 두 서비스만 표시되는지 확인한 뒤 `y`를 누르세요. `q`는 TUI만 닫습니다. 다음에는 새 셸에서 위 PATH와 두 명령을 확인하고 루트에서 `./slime.sh`를 열어 1~3번을 반복하세요.

검수 빌드는 `review` 행에서 독립적으로 시작·중지합니다. [검수 모니터](http://127.0.0.1:8770/management/frame/review-monitor/)에서 진행 상황과 마지막 성공 시각을 확인하세요. GUI는 첫 발행 전에도 기본 관리 도구를 제공하며 검수 실패 시 이전 발행본을 유지합니다.

검수 서비스가 응답하더라도 빌드 실패(`FAILED`), 한국어 라벨 누락(`LABELS 숫자`), 상태 조회 오류가 발생하면 `./slime.sh` 상단에 경고가 표시됩니다. 터미널 알림음은 장애가 시작될 때 한 번 울립니다. 재시도 중에는 경고를 유지하고, 라벨 누락 없이 게시되거나 서비스를 중지하면 해제합니다. 자동 조회가 켜져 있으면 조회 주기에 맞춰 갱신합니다. `review` 행을 선택하고 `l`을 누르면 로그를 확인할 수 있습니다.

### 기존 로컬 설정에 워크플로 추가 (선택)

`dev.local.yaml`이 없으면 워크플로 실행기가 있는 경우 세 서비스가 자동 등록됩니다. 이 경우 아래 YAML을 만들 필요가 없습니다.

파일이 있으면 기본 목록 전체를 대체합니다. 기존 `services:` 아래에 빠진 항목만 병합하세요. 아래 예시만 저장하면 게임과 에셋 서비스가 목록에서 사라집니다. 이미 등록한 서비스의 `requires`와 `after`는 유지하고 GUI의 `requires`에 `gateway`를 포함하세요. `after`는 함께 선택한 서비스의 순서만 지정합니다.

```yaml
services:
  gateway:
    cwd: slime-workflow
    port: 8771
    command: [./scripts/workflow.sh, gateway, --watch]
    setup: [./scripts/workflow.sh, setup, --scope, management]
    watch: gateway/server.py
    flags: [--watch]
    healthcheck: /management/health
  review:
    cwd: slime-workflow
    port: 8786
    command: [./scripts/workflow.sh, review, --watch]
    setup: [./scripts/workflow.sh, setup, --scope, management]
    watch: review/service.py
    flags: [--watch]
    healthcheck: /management/review-health
  gui:
    cwd: slime-workflow
    port: 8770
    command: [./scripts/workflow.sh, gui, --watch, --external-review]
    setup: [./scripts/workflow.sh, setup, --scope, management]
    watch: gui/serve.py
    flags: [--watch]
    requires: [gateway]
    healthcheck: /management/gui-health
    timeout: 600
```

저장한 뒤 루트에서 `./slime.sh dev-commands`로 세 실행 명령과 기존 서비스가 모두 표시되는지 확인하세요. 설정을 다시 읽으려면 TUI를 닫고 다시 여세요.

### 포트 변경 (선택)

포트를 변경할 때는 기존 설정에서 GUI와 게이트웨이를 순서대로 종료하고 TUI를 닫으세요. 로컬 설정의 `gateway.port`를 수정하거나 아래처럼 셸에서 지정할 수 있습니다. 환경변수가 우선하며 실행·감시·준비 검사와 GUI 연결에 함께 적용됩니다.

```bash
export MANAGEMENT_GATEWAY_PORT=18871
./slime.sh dev-commands
./slime.sh
```

GUI는 8770으로 고정됩니다. 게이트웨이는 1024~65535 범위에서 다른 서비스 및 Agent Hub MCP 포트와 겹치지 않게 선택하세요. MCP 기본값은 Codex 8772, Antigravity 8773입니다. 직접 지정한 `--port`는 해당 서비스 포트와 일치해야 합니다. GUI의 `--gateway-url` 또는 `SLIME_MANAGEMENT_GATEWAY_URL`을 지정했다면 `http://127.0.0.1:18871`처럼 게이트웨이 포트에 맞추세요. 생략하면 TUI가 연결 주소를 정합니다.

### 준비 상태 확인

다른 터미널에서 확인할 때는 셸에 지정한 환경변수를 그 터미널에도 동일하게 설정하세요. YAML에서만 포트를 변경했다면 아래 `8771`을 해당 값으로 바꾸세요.

다른 터미널의 워크스페이스 루트에서 아래 명령을 실행하세요. 처음 두 HTTP 검사는 TUI의 서비스 준비 상태를 확인합니다. 마지막 검사는 GUI의 리디렉션을 따라 실제 관리 화면이 제공되는지 별도로 확인합니다. 세 응답이 모두 200이면 [관리 화면](http://127.0.0.1:8770/)을 엽니다.

```sh
./slime.sh dev-status
curl -fsS -o /dev/null -w '%{http_code}\n' "http://127.0.0.1:${MANAGEMENT_GATEWAY_PORT:-8771}/management/health"
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8770/management/gui-health
curl -fsSL -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8770/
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

공개 기본 목록의 `frontend`는 `community`로 실행됩니다. PostgreSQL 자체 계정을 사용하려면 아래 최소 설정을 적용하세요. 터미널에서 직접 실행할 때는 PostgreSQL API가 준비된 뒤 `slime-frontend` 폴더에서 최초 한 번 `npm ci`를 실행하고 `npm run dev -- --mode game-dev`로 시작합니다. TUI와 터미널에서 같은 서비스를 중복 실행하지 마세요.

| 선택 기능 | 최초 준비와 시작 |
|---|---|
| 에셋 편집 | slime-assets에서 `./scripts/asset.sh dev install` 후 README의 DB 준비와 검사 진행. TUI의 asset-db와 assets를 사용합니다. |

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

`./slime.sh dev-commands`에서 game-dev를 확인한 뒤 `./slime.sh`를 엽니다. 아래 [첫 실행](#첫-실행) 순서대로 준비합니다. 공개 저장소만으로 실행할 수 있습니다. SQLite의 계정과 진행 정보는 PostgreSQL에 자동으로 옮겨지지 않습니다. 설정을 편집한 뒤에는 TUI를 닫았다 다시 열어야 합니다.

이 최소 설정에서 최초 준비를 마치면 미선택 상태에서 `a → s → y`로 4개 서비스를 함께 시작할 수 있습니다. `frontend`만 선택하면 `worker`가 자동으로 포함되지 않으므로 먼저 실행 중인지 확인하세요. 종료할 때는 전체 선택 상태에서 `x`로 대상을 확인하고 공유 중인 서비스가 없을 때만 `y`를 누릅니다.

## 구성 관리

| 파일 | 적용 범위 |
|---|---|
| [workspace.yaml](workspace.yaml) | 기본 공개 저장소 5개와 신규 복제 브랜치 |
| `workspace.local.yaml` | `setup`과 `status`가 관리할 저장소를 기본 목록에 추가 |
| `dev.local.yaml` | TUI와 `dev-commands`, `dev-status`의 기본 서비스 목록 전체를 교체 |
| [workspace.lock.yaml](workspace.lock.yaml) | 통합 검증한 커밋 조합을 기록하는 파일. `setup --locked`로 적용 |

두 로컬 설정과 하위 저장소는 루트 Git 추적 대상에서 제외됩니다. `slime.sh`는 루트의 `.venv`를 우선 사용합니다. 인수 없이 실행하면 TUI가 열리고, `./slime.sh --help`로 명령 목록을 확인할 수 있습니다.

추가 저장소의 목록과 설치 절차는 접근 권한이 있는 개발자에게 별도로 안내합니다. 공개 설치에는 추가 설정이 필요하지 않습니다.

### 게임 데이터 참조 위치

공식 맵을 검증할 때는 `slime-server/map-data.lock.yaml`을 인접한 `slime-assets` 원본과 대조합니다. 공개 전투필드 미리보기는 `slime-frontend/src/dev/community-battlefield.json`을 읽습니다. 두 경로 모두 워크스페이스의 저장소 버전을 기록하는 `workspace.lock.yaml`과 별개입니다.

## 개발 서비스 TUI (Linux)

**데브 스테이지에서는 편집 내용을 저장하면 개발용 게임 DB에 실시간으로 반영되어야 합니다.** 별도 배포나 서버 재시작 없이 게임에서 다시 조회했을 때 저장한 내용이 보여야 합니다. 편집 DB 저장과 게임 반영을 구분하고, 게임에서 읽은 값까지 대조한 뒤 반영 완료로 기록합니다.

TUI는 소스 변경을 감시하는 각 서비스의 기존 워치독을 사용합니다. 워치독 실행 여부만으로는 게임 반영을 확인할 수 없습니다. 먼저 각 저장소의 README에 따라 개발 의존성을 준비하세요.

```sh
./slime.sh             # 대화형 관리 화면
./slime.sh dev-status  # 서비스 상태를 한 번 출력
```

`slime.sh`의 명령, `doctor` 모드와 TUI 영문 단축키는 대소문자를 구분하지 않습니다. 예를 들어 `./slime.sh DEV-STATUS`와 `./slime.sh dev-status`는 같습니다.

`./setup.sh`로도 같은 관리 화면을 열 수 있습니다. 기본 설정에서 목록은 조회 완료 3초 후 다시 조회합니다. Space로 자동 갱신을 꺼도 진행 중인 조회는 완료됩니다. Setup 메뉴와 실행 확인 중에는 정기 조회를 시작하지 않습니다. 서비스 Setup은 상태 조회 중에도 입력할 수 있으며 실행 직전에 관련 서비스 상태를 다시 검사합니다. 서비스는 자동으로 시작되지 않습니다.

| 키 | 동작 |
|---|---|
| `u` | Setup 메뉴 열기 |
| `i` | 선택한 서비스의 생성 순서, 선행 조건, 연결 서비스와 작업별 차단 사유 확인 |
| `l` | 선택한 서비스의 로그 열기 |
| `?` 또는 `h` | 선택한 서비스의 명령·감시 조건·로그와 상태별 도움말 열기 |
| ↑ / ↓ 또는 `j` / `k` | 서비스 또는 개별 PID 선택 |
| Home / End | 목록의 처음 / 끝으로 이동 |
| PgUp / PgDn 또는 p / n | 모니터링 목록의 이전 / 다음 페이지로 이동. Home / End는 처음 / 끝 행 선택 |
| ← / → / Enter | 하위 프로세스 접기 / 펼치기 / 전환 |
| `s` / `r` / `x` | 시작 / 재시작 / 종료 요청 |
| `y` | 요청 확인. 다른 키를 누르면 취소 |
| Space | 목록과 로그에서 자동 갱신 ON/OFF |
| `[` / `]` | 현재 화면의 갱신 주기 단축 / 연장 |
| `q` | 서비스는 유지하고 화면만 닫기 |

목록은 1·2·3·5·10·15·30·60초 중 선택할 수 있습니다. 로그는 0.2초와 0.5초도 지원하며 기본값은 0.5초입니다. 갱신을 꺼도 주기를 조절할 수 있습니다.

복사하려면 로그 화면에서 Space로 OFF로 전환한 뒤 드래그하세요. 위로 스크롤해도 갱신이 멈춥니다. Space 또는 End로 최신 로그를 다시 따라갑니다. 목록과 로그에서 직접 선택한 갱신 상태와 주기는 각각 `.dev-tui/refresh.json`에 즉시 저장되어 다음 실행에도 유지됩니다. 위로 스크롤할 때의 일시 정지는 저장하지 않습니다. OFF로 로그를 열면 최신 내용을 한 번 표시한 뒤 화면을 고정합니다.

왼쪽 위의 `1/3쪽`은 현재 페이지와 전체 페이지 수입니다. 창 크기나 PID 펼침 상태가 바뀌면 선택한 행이 보이도록 페이지가 다시 계산됩니다. 페이지를 넘겨도 일괄 작업 표시는 유지됩니다. 전체선택은 모든 페이지에 적용됩니다.

첫 조회와 정기 갱신 모두 확인이 끝난 서비스부터 해당 행과 PID 정보를 갱신합니다. 응답을 기다리는 동안 첫 조회에서는 `...`를 표시하고 이후에는 직전 상태를 유지합니다. 조회 중에도 ↑↓, `j` / `k`, Home / End, PgUp / PgDn으로 이동할 수 있습니다. 조회가 끝나면 선택한 서비스가 유지됩니다. 이번 갱신에서 확인이 끝난 서비스는 즉시 조작할 수 있으며, 일괄 계획도 대상과 관련 서비스의 확인이 끝나면 열 수 있습니다. 직전 상태만 표시된 서비스는 새 조작 요청을 받지 않습니다. 시작·재시작에 필요한 선행 서비스나 종료·재시작에 영향을 받는 연결 서비스가 아직 조회 중이면 해당 이름이 표시됩니다. 조회가 끝난 뒤 다시 요청하세요.

도움말에서는 ↑↓ 또는 `j` / `k`로 스크롤하고 Esc, `q`, `?`, `h`로 목록에 돌아갑니다. 도움말을 보는 동안 서비스 조작 키는 작동하지 않습니다.

### 로그 보기

`l`을 누르면 최근 로그를 1초마다 갱신합니다. `Tab`으로 서비스 실행 로그, 선택한 서비스의 Setup 로그, 워크스페이스 Setup 로그를 순서대로 전환합니다. 각 파일의 마지막 32 KiB에서 최대 300줄을 표시합니다.

서비스 실행·Setup 로그는 현재 작업 디렉터리와 명령 기준으로 구분합니다. 경로 정보가 없는 기존 로그도 이전 기록으로 분류합니다. `p`를 누르면 최근 이전 기록부터 차례로 열고 마지막 기록 다음에 현재 화면으로 돌아옵니다. 워크스페이스 Setup 로그는 공통으로 유지합니다.

변경된 설정으로 처음 기록할 때 기존 파일을 `.dev-tui/<파일명>.previous-<시각>`으로 보존합니다. 같은 설정으로 다시 실행하면 현재 파일에 이어 씁니다. 터미널에서 파일 교체 후에도 따라가려면 `tail -F .dev-tui/api.log`를 사용합니다.

↑↓ 또는 PgUp/PgDn으로 이전 기록을 읽고 End로 최신 로그를 따라갑니다. Esc 또는 `q`로 목록에 돌아갑니다. 작업 중에는 목록에 대상과 경과 시간이 표시되며 다른 작업은 완료 후 실행할 수 있습니다.

### Setup 메뉴

`u`로 메뉴를 열고 대상을 검토한 뒤 `w`, `d` 또는 `f`를 누릅니다. 이어서 `y`를 눌러야 실행됩니다. Esc로 메뉴를 닫습니다.

- `f`는 [gateway와 gui의 누락 항목](#setup-메뉴로-바로-설치하기)을 설치합니다.
- `w`는 워크스페이스 전체에 `./slime.sh setup`을 실행합니다. 등록된 저장소를 검사하고 없는 폴더만 복제합니다. 결과는 `.dev-tui/workspace.setup.log`에 기록됩니다.
- `d`는 선택한 서비스의 `cwd`에서 `setup` 명령을 실행합니다. 기본 프론트엔드는 `npm ci`로 의존성을 다시 설치합니다. 게임 서버 준비에는 DB 스키마 작업이 포함됩니다. 관련 서비스를 먼저 종료하세요. 결과는 `.dev-tui/<서비스>.service-setup.log`에 기록됩니다.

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

`dev.local.yaml`을 사용한다면 `asset-db`와 `assets`를 함께 등록하세요. 기본 포트는 8791입니다. 에셋 서버의 설정을 변경했다면 `profile: assets` 아래에 같은 들여쓰기로 `port`를 지정하세요.

1. 최초 설치 시 `slime-assets`에서 `./scripts/asset.sh dev install`을 실행합니다. TUI에서 `assets`를 선택하고 `u → d → y`로 개발 DB와 계정을 준비합니다. 기존 환경은 마이그레이션이 필요할 때만 Setup을 실행하세요.
2. `s`는 `./scripts/asset.sh dev start`로 DB를 시작하고 원장을 동기화한 뒤 API와 발행·전달 워커를 실행합니다. 파일 전달에는 관리 게이트웨이가 필요합니다. DB 변경과 전달 상태를 감시하며 Python 소스 변경은 `r`로 반영합니다.
3. 에셋 종료 시에는 API 프로세스에만 종료 신호를 보냅니다. 종료 발행을 위해 실행 그룹 종료를 최대 60초 기다립니다. 시간 초과 시 강제 종료와 재기동을 보류합니다. `l`로 발행 오류와 충돌 여부를 확인하세요. DB는 계속 실행됩니다.

### 게임 서버와 인프라

공개 기본 목록의 포트입니다. [게임 개발 설정](examples/dev.game.yaml)은 이 중 game-db, worker, api, frontend를 사용합니다.

| 서비스 | 포트 | 용도 |
|---|---:|---|
| game-db | 15433 | 게임 전용 PostgreSQL |
| worker | 없음 | 게임 결과 정산 |
| api | 18080 | PostgreSQL 게임 API |
| frontend | 8080 | 게임 클라이언트 |
| asset-db | 25432 | 선택형 에셋 PostgreSQL |
| assets | 8791 | 선택형 에셋 API |
| gateway | 8771 | 관리 명령 게이트웨이 |
| review | 8786 | 검수 빌드와 상태 조회 |
| gui | 8770 | 관리 화면과 맵 편집기 |

실제 목록은 `./slime.sh dev-commands`에서 확인합니다. `DOC`는 Docker가 관리하는 서비스입니다. 선택 표시 없이 `s`를 누르면 현재 서비스만 시작합니다. `m`, `g`, `a`로 선택한 뒤 `s`를 누르면 필수 의존성을 계획에 포함합니다.

#### TUI 인프라 서비스의 역할

자체 계정으로 PostgreSQL 게임을 실행할 때 아래 네 서비스 중 필요한 것은 `game-db`뿐입니다. 콘텐츠와 에셋을 편집할 때는 해당 편집 서비스의 저장소를 추가로 시작합니다.

TUI의 DB 표시명은 `도메인-db-엔진` 순서입니다. 설정 파일과 명령에서는 기존 서비스 ID를 사용합니다. 좁은 화면에서는 목록에 ID를 표시합니다.

| TUI 표시명 | 서비스 ID | 역할과 저장 데이터 | 사용하는 서비스 |
|---|---|---|---|
| `game-db-postgres` | `game-db` | 게임 전용 PostgreSQL입니다. 플레이어, 소지품, 스토리 진행 상태와 전투 결과를 저장합니다. | `api`, `worker` |
| `content-db-postgres` | `postgres` | 콘텐츠 편집용 PostgreSQL입니다. 편집 중인 게임 규칙과 콘텐츠 원장 데이터를 저장합니다. | `content` |
| `content-db-redis` | `redis` | 콘텐츠 편집 환경의 메시지 전달용 서비스입니다. 현재 로컬 설정에서 `content`를 시작하려면 Redis도 준비돼 있어야 합니다. | `content` |
| `asset-db-postgres` | `asset-db` | 에셋 편집용 PostgreSQL입니다. 맵·이미지·음원 등의 등록 정보와 버전을 관리합니다. 발행된 에셋 파일은 이 DB 없이 읽을 수 있습니다. | `assets` |

`postgres`와 `redis`는 콘텐츠 편집 환경을 등록한 경우에 표시됩니다. 실제 포트는 `./slime.sh dev-commands`에서 확인하세요. `postgres`가 실행 중이어도 게임 API와 worker에는 별도의 `game-db`가 필요합니다.

편집을 마칠 때는 발행이 끝날 때까지 저장소를 유지하세요. `content`의 종료 발행이 끝난 뒤 `postgres`와 `redis`를 종료하고, `assets`의 발행이 끝난 뒤 `asset-db`를 종료합니다.

#### 첫 실행

1. `game-db`에서 `s → y`를 누릅니다. `NEW`면 전용 컨테이너와 영구 볼륨을 만들고, 정지 상태라면 기존 컨테이너를 시작합니다. `HEALTHY`를 확인합니다.
2. `api`에서 `u → d → y`로 개발 환경을 준비합니다. API와 worker가 공유하는 가상환경, 맵·삽화 검사, DB 마이그레이션, 역할 권한과 채널 초기화를 수행합니다. 자체 계정 모드에서 새 계정이 필요하면 별도 터미널에서 `cd slime-server && bash scripts/dev_game.sh account visitor`를 실행합니다.
3. `worker`, `api` 순서로 각각 `s → y`를 누릅니다. `OPEN`은 TCP 연결, `READY`는 API의 `/readyz`가 DB에서 worker와 실행 설정 일치를 확인했다는 의미입니다. 포트가 없는 worker는 프로세스 상태를 표시합니다.
4. frontend에서 최초 한 번 `u → d → y`로 npm 의존성을 설치하고 `s → y`로 시작합니다. [게임 화면](http://127.0.0.1:8080/)에서 선택한 모드의 계정으로 로그인하고 첫 캐릭터를 만듭니다. 종료는 frontend → api → worker → game-db 순으로 각각 `x → y`를 사용합니다. 다른 사용자가 공유하는 DB는 유지하세요.
5. 시작 전 `SETUP`이 표시되면 해당 서비스 설치 기록과 의존성을 확인하세요. 게임 Setup을 다시 실행할 때는 먼저 API와 worker를 종료하세요. 혼자 실행하는 API는 worker가 준비될 때까지 `HTTP 503`로 표시됩니다.

게임은 Redis, 편집 DB, 편집 API 없이 실행할 수 있습니다. 기존 계정과 플레이 데이터는 새 DB로 자동 복사하지 않습니다.

#### 개별 제어

- 컨테이너 행에서 `s`, `x`, `r`은 지정한 서비스 하나에만 적용합니다. 정지할 때 볼륨을 유지합니다. 에셋 DB가 없으면 `assets`의 Setup에서 먼저 준비합니다.
- 의존하는 게임 프로세스가 실행 중이면 DB 정지·재시작 확인창에 이름을 표시합니다. 확인 중 대상이 바뀌면 취소합니다. 편집 또는 에셋 API가 실행 중이면 해당 DB를 정지하기 전에 API 종료와 발행을 마쳐야 합니다.
- Docker 상태 조회 실패, 포트 충돌, 같은 프로젝트 안의 중복 컨테이너는 제어하지 않습니다. 상태는 `./slime.sh dev-status`, 실행 명령의 출력은 TUI의 `l`에서 확인합니다.

### 서비스 등록과 재시작

기본 목록은 인접한 공개 저장소에 따라 게임 DB와 서버, 에셋 DB와 서버, 관리 게이트웨이와 GUI, 프론트엔드를 표시합니다. 워크스페이스의 `dev.local.yaml`은 기본 목록을 대체하는 Git 제외 파일입니다.

- `cwd`는 워크스페이스 기준 작업 폴더입니다. `command`에는 포그라운드 명령을 적습니다. `requires`는 먼저 준비할 서비스 이름 목록입니다.
- `after`는 일괄 작업에 함께 포함된 서비스 사이의 순서만 지정합니다. 게임 개발 설정에서 `frontend`를 일괄 시작하면 `requires`에 명시한 `api`가 포함됩니다. `api`의 `after`에만 있는 `worker`는 자동 추가되지 않습니다. 개별 시작·종료 조건에도 영향을 주지 않습니다.
- 설정을 읽을 때 두 목록의 미등록 서비스, 자기 참조, 목록 내 중복, 순환 의존성을 검사합니다. 사용하지 않는 서비스를 설정에서 제거하면 그 이름을 참조하는 항목도 정리하세요.
- `watch`는 워치독 스크립트 경로의 끝부분입니다. `flags`를 지정하면 해당 인수가 모두 있어야 `DEV`로 표시합니다.
- `OWN`이 `TUI`인 서비스는 `x`로 종료할 수 있습니다. 기본적으로 `r`은 해당 실행 그룹에 SIGTERM을 보내고 종료를 확인한 뒤 `command`를 다시 실행합니다. 다른 터미널에서 시작한 서비스도 `x`로 종료할 수 있습니다. 기본 재시작은 TUI가 시작한 서비스에만 적용됩니다.

외부 관리자가 재시작을 담당한다면 해당 서비스의 `command`와 같은 들여쓰기에 다음과 같이 `restart`를 추가하세요. 예시의 유닛 이름은 실제 환경에 맞게 바꾸세요.

```yaml
    restart: [systemctl, --user, restart, my-vite.service]
```

`restart`를 지정하면 `r`은 소유 여부와 관계없이 그 명령만 실행합니다. 실행 제한은 120초입니다. `command`와 `restart` 모두 셸을 거치지 않는 인수 배열이므로 신뢰하는 명령만 등록하세요.

### 서비스 일괄 시작과 종료

서비스 행에서 `s`는 시작, `x`는 종료입니다. 별표가 없으면 현재 서비스만 조작하고, 별표가 하나라도 있으면 선택한 서비스의 일괄 계획을 엽니다. 대상을 확인하고 `y`로 실행합니다. `r`은 현재 서비스만 재시작하며, 개별 PID 행의 `x`는 해당 프로세스만 종료합니다.

`a`는 미선택·부분 선택 상태에서 전체를 선택하고 전체 선택 상태에서 모두 해제합니다. 미선택 상태에서 전체 시작은 `a → s → y`, 전체 종료는 `a → x → y`입니다. 이미 전체가 선택돼 있으면 `a`를 생략하세요. Setup 메뉴의 `a`는 기존 인증 준비 기능입니다.

| 키 | 동작 |
|---|---|
| m / g | 현재 서비스 선택 전환 / 현재 그룹으로 선택 교체 |
| a / c | 전체 선택 전환 / 선택 해제 |
| i | 필수 조건, 함께 실행할 때의 순서와 연결 서비스 확인 |
| Esc / b | 목록 복귀 / 진행 기록 다시 열기 |
| c / t | 진행 중단 요청 / 이전 대상의 최신 계획 재검사 |

목록의 별표는 선택한 서비스입니다. 80열 이상에서는 전체 시작 단계가, 100열 이상에서는 필수 의존성도 표시됩니다. 계획의 단계 번호는 선택한 대상에 맞춰 다시 계산합니다. 선택은 작업 후에도 유지됩니다.

실행 직전에 상태가 달라지면 계획을 다시 확인해야 합니다. 시작 시 이미 실행 중인 서비스는 준비 여부만 확인하며 Setup과 재시작을 자동 수행하지 않습니다. 외부 프로세스나 선택하지 않은 서비스가 사용하는 필수 의존성은 일괄 종료할 수 없습니다. 에셋 서비스 종료 시 발행이 진행될 수 있습니다.

실패하거나 준비 대기 시간이 초과되면 후속 실행을 중단합니다. 중단 요청은 준비 대기를 깨우고 실행 중인 개별 명령은 마칠 때까지 기다립니다. 이미 완료한 변경은 유지합니다. 원인을 해결한 후 `t → y`로 재시도하면 현재 상태를 기준으로 필요한 작업만 수행합니다.

시작 계획에는 선택한 서비스와 그 서비스의 필수 의존성을 재귀적으로 포함합니다. 종료 계획은 명시한 대상만 정렬해 공유 DB가 자동으로 포함되지 않도록 합니다. 같은 단계 안에서는 설정 파일의 나열 순서를 유지합니다.

[게임 개발 설정](examples/dev.game.yaml)의 전체 시작 순서는 game-db → worker → api → frontend입니다. 전체 종료는 역순입니다.

### 서비스 준비 검사

i와 Setup 화면에 준비 조건과 대기 제한 시간을 표시합니다. timeout은 일괄 시작 시 준비 대기 시간으로 기본 60초이며 1~3600 사이의 정수를 사용합니다. 기존 개별 시작은 실행기 시작 후 목록을 갱신합니다.

| 대상 | healthcheck | 준비 조건 |
|---|---|---|
| Compose 인프라 | docker | RUNNING, TCP 연결, HEALTHY |
| 게임 worker | process | 동일 감시 PID 집합을 두 번 연속 확인 |
| review | /management/review-health | HTTP 200은 감시 프로세스의 응답이며 빌드 결과는 state로 확인 |
| gateway | /management/health | 감시 프로세스, TCP 연결, HTTP 200 |
| gui | /management/gui-health | 감시 프로세스, TCP 연결, HTTP 200 |
| 게임 API | /readyz | 감시 프로세스, TCP 연결, HTTP 200 |
| game-dev 프론트엔드 | game-login | Vite 실행 모드와 자체 계정 로그인 경로 확인 |
| 에셋·기타 프론트엔드 | tcp | 감시 프로세스와 TCP 연결 |

일반 TCP 서비스의 healthcheck에는 로컬 HTTP 경로를 지정할 수 있습니다. 등록한 포트의 127.0.0.1로만 GET을 보내며 인증 정보를 전송하지 않습니다. HTTP 오류는 상태 코드로, 연결 실패는 NO REPLY로 표시합니다. TCP 검사는 로그인이나 원장 발행의 성공을 보장하지 않습니다.

준비 대기 함수는 0.5초 간격으로 재검사합니다. 대기 취소나 시간 초과 시 서비스를 강제 종료하거나 재시작하지 않습니다.

### PostgreSQL 개발 계정 로그인

[게임 개발 설정](examples/dev.game.yaml)을 적용하고 [첫 실행](#첫-실행)에서 만든 계정으로 http://localhost:8080/ 에 로그인합니다.

- api의 READY는 게임 DB와 worker 설정 일치를 뜻합니다.
- frontend의 READY는 game-dev 모드로 실행한 Vite에서 로그인 경로로 GET을 보내 HTTP 405와 Allow 헤더의 POST를 확인했다는 뜻입니다. 비밀번호를 전송하거나 세션을 만들지 않습니다.
- MODE!는 실행 모드 불일치, MODE?는 실행 프로세스 확인 실패입니다. AUTH 오류가 표시되면 api와 Vite 프록시를 확인하세요.
