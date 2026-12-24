# slime-workspace

SLIME 공개 클라이언트, 커뮤니티 서버, 게임 엔진을 한 작업 폴더에서 관리합니다.
각 저장소는 독립적으로 커밋하고 업데이트합니다.

- [slime-frontend](https://github.com/devchan64/slime-frontend) — 클라이언트
- [slime-server](https://github.com/devchan64/slime-server) — 커뮤니티 서버
- [slime-engine](https://github.com/devchan64/slime-engine) — 공용 게임 엔진 라이브러리

## 시작하기

Git, Python 3.9 이상, PyYAML이 필요합니다.

```sh
git clone https://github.com/devchan64/slime-workspace.git
cd slime-workspace
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install PyYAML
./slime.sh setup
./slime.sh status
```

`setup`은 [workspace.yaml](workspace.yaml)에 등록된 저장소 중 폴더가 없는 항목만 main에서 복제합니다. 기존 폴더의 브랜치와 미커밋 변경은 유지합니다. 실행 방법은 각 저장소의 README를 참고하세요.

`status`는 origin을 확인하고 브랜치, 커밋, 변경 여부를 표시합니다. 저장소가 없거나 연결에 문제가 있으면 종료 코드 1을 반환합니다.

## 구성 관리

같은 소유자의 추가 저장소는 workspace.local.yaml의 repositories 항목에 같은 형식으로 등록할 수 있습니다. 로컬 설정과 하위 저장소는 루트 Git 추적 대상에서 제외됩니다.

workspace.lock.yaml의 pending은 아직 통합 검증된 커밋 조합이 없다는 뜻입니다. setup은 잠금 파일을 적용하지 않습니다.

`./slime.sh`는 워크스페이스의 `.venv`를 우선 사용합니다. 인수 없이 실행하면 TUI를 열고, `./slime.sh --help`로 명령 목록을 표시합니다.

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
| `l` | 선택한 서비스의 로그 열기 |
| `?` 또는 `h` | 선택한 서비스의 명령·감시 조건·로그와 상태별 도움말 열기 |
| ↑ / ↓ 또는 `j` / `k` | 서비스 선택 |
| `s` / `r` / `x` | 시작 / 재시작 / 종료 요청 |
| `y` | 요청 확인. 다른 키를 누르면 취소 |
| Space | 즉시 새로고침 |
| `q` | 서비스는 유지하고 화면만 닫기 |

도움말에서는 ↑↓ 또는 `j` / `k`로 스크롤하고 Esc, `q`, `?`, `h`로 목록에 돌아갑니다. 도움말을 보는 동안 서비스 조작 키는 작동하지 않습니다.

### 로그 보기

`l`을 누르면 최근 로그를 1초마다 갱신합니다. `Tab`으로 서비스 실행 로그, 선택한 서비스의 Setup 로그, 워크스페이스 Setup 로그를 순서대로 전환합니다. 각 파일의 마지막 32 KiB에서 최대 300줄을 표시합니다.

↑↓ 또는 PgUp/PgDn으로 이전 기록을 읽고 End로 최신 로그를 따라갑니다. Esc 또는 `q`로 목록에 돌아갑니다. 작업 중에는 목록에 대상과 경과 시간이 표시되며 다른 작업은 완료 후 실행할 수 있습니다.

### Setup 메뉴

`u`로 메뉴를 열고 대상을 검토한 뒤 `w` 또는 `d`를 누릅니다. 이어서 `y`를 눌러야 실행됩니다. Esc로 메뉴를 닫습니다.

- `w`는 워크스페이스 전체에 `./slime.sh setup`을 실행합니다. 등록된 저장소를 검사하고 없는 폴더만 복제합니다. 결과는 `.dev-tui/workspace.setup.log`에 기록됩니다.
- `d`는 선택한 서비스의 `cwd`에서 `setup` 명령을 실행합니다. 기본 프론트엔드는 `npm ci`로 의존성을 다시 설치합니다. 아래 예시의 백엔드 준비에는 DB 스키마 작업이 포함되며 GUI와 게이트웨이는 관리 환경을 공유합니다. 관련 서비스를 먼저 종료하세요. 결과는 `.dev-tui/<서비스>.service-setup.log`에 기록됩니다.

명령은 입력 없이 백그라운드에서 실행됩니다. 인증이 필요한 저장소는 터미널에서 Git 인증을 먼저 준비하세요. 실행 중에도 상태를 조회할 수 있으며 완료 후 목록 하단에 결과가 표시됩니다.

### 상태 읽기

터미널에서 초록색은 감시 프로세스 또는 에셋 API가 감지되고 포트도 열린 상태입니다. 노란색은 시작 대기·포트 단독 사용·확인 요청·경고를, 빨간색은 작업 실패와 로그 오류를 표시합니다. 청록색은 제목과 진행 안내에 사용합니다. 선택한 행은 `>`와 반전으로 표시합니다.

`NO_COLOR=1 ./slime.sh`로 색상을 끌 수 있습니다. `./slime.sh dev-status` 결과를 파일이나 파이프로 보낼 때는 자동으로 색상을 제외합니다.

| MODE | 의미 |
|---|---|
| `DEV` | 작업 폴더와 명령 인수가 설정에 일치하는 워치독을 감지했습니다. `PID`에서 프로세스 번호를 확인할 수 있습니다. |
| `API` | 에셋 API 프로세스를 감지했습니다. 소스 워치독 집계에서 제외합니다. |
| `WAIT` | TUI가 시작한 실행기는 있지만 워치독은 아직 감지되지 않았습니다. |
| `OTHER` | 워치독과 TUI 실행기가 감지되지 않았지만 포트가 열려 있습니다. |
| `OFF` | 워치독, TUI 실행기, 열린 포트가 모두 감지되지 않았습니다. |

`TCP`의 `OPEN`은 127.0.0.1의 지정 포트에 연결됐다는 뜻입니다. `DEV`와 `OPEN`은 각각 프로세스와 연결 여부를 표시합니다. 실제 소스 변경 반영이나 앱 준비 상태까지 검사하지는 않습니다. `WAIT`가 길어지거나 시작 직후 `OFF`로 돌아오면 다른 터미널에서 로그를 확인하세요.

```sh
tail -f .dev-tui/frontend.log
```

### 에셋 서버 관리

`dev.local.yaml`을 사용한다면 아래 예시처럼 `services`에 `assets` 항목을 추가하세요. 기본 포트는 8791입니다. 에셋 서버의 설정을 변경했다면 `profile: assets` 아래에 같은 들여쓰기로 `port`를 지정하세요.

1. 최초 설치 시 `slime-assets`에서 `./scripts/asset.sh dev install`을 실행합니다. TUI에서 `assets`를 선택하고 `u → d → y`로 개발 DB와 계정을 준비합니다. 기존 환경은 마이그레이션이 필요할 때만 Setup을 실행하세요.
2. `s`는 `./scripts/asset.sh dev start`로 DB를 시작하고 원장을 동기화한 뒤 API와 발행·전달 워커를 실행합니다. 파일 전달에는 관리 게이트웨이가 필요합니다. DB 변경과 전달 상태를 감시하며 Python 소스 변경은 `r`로 반영합니다.
3. `x`와 기본 `r`은 TUI가 시작한 에셋 API에만 종료 신호를 보냅니다. 종료 발행을 위해 실행 그룹 종료를 최대 60초 기다립니다. 시간 초과 시 강제 종료와 재기동을 보류합니다. `l`로 발행 오류와 충돌 여부를 확인하세요. DB는 계속 실행됩니다.

### 서비스 등록과 재시작

기본 목록에는 Vite community 모드가 있으며, 인접한 `slime-assets/scripts/asset.sh`가 있으면 에셋 서버도 표시합니다. 워크스페이스 루트에 `dev.local.yaml`을 만들면 기본 목록 전체를 대체합니다. 이 파일은 Git에서 제외됩니다. 아래 예시는 관련 저장소를 모두 갖춘 로컬 개발 환경용입니다. 사용하는 서비스만 남기고 TUI를 다시 열어 적용하세요.

```yaml
services:
  frontend:
    cwd: slime-frontend
    setup: [npm, ci]
    command: [npm, run, dev]
    watch: vite
    port: 8080
  content:
    cwd: slime-server-private
    setup: [bash, scripts/backend.sh, dev, setup]
    command: [./scripts/backend.sh, dev, start, --watch, --content-only]
    watch: scripts/dev_server.py
    flags: [--content-only]
    port: 18083
  api:
    cwd: slime-server-private
    setup: [bash, scripts/backend.sh, dev, setup]
    command: [./scripts/backend.sh, dev, start, --watch, --api-only]
    watch: scripts/dev_server.py
    flags: [--api-only]
    port: 18080
  gateway:
    cwd: slime-workflow
    setup: [./scripts/workflow.sh, setup, --scope, management]
    command: [./scripts/workflow.sh, gateway, --watch]
    watch: gateway/server.py
    flags: [--watch]
    port: 8771
  gui:
    cwd: slime-workflow
    setup: [./scripts/workflow.sh, setup, --scope, management]
    command: [./scripts/workflow.sh, gui, --watch]
    watch: gui/serve.py
    flags: [--watch]
    port: 8770
  assets:
    profile: assets
```

- `cwd`는 워크스페이스 기준 작업 폴더입니다. `command`에는 포그라운드 실행 명령을 적습니다. 위 구성에서 `content`(18083)는 콘텐츠 편집 API와 원장 발행 워커를, `api`(18080)는 게임 API와 게임 worker를 관리합니다. 같은 DB와 Setup을 공유합니다. 최초 실행은 `content`의 동기화가 끝난 뒤 `api`를 시작하세요. 새 원장 세대를 게임에 반영하려면 `api`를 재시작하세요.
- `watch`는 워치독 스크립트 경로의 끝부분입니다. `flags`를 지정하면 해당 인수가 모두 있어야 `DEV`로 표시합니다. 게이트웨이와 GUI는 각각 `--watch`로 실행하세요.
- `OWN`이 `TUI`인 서비스는 `x`로 종료할 수 있습니다. 기본적으로 `r`은 해당 실행 그룹에 SIGTERM을 보내고 종료를 확인한 뒤 `command`를 다시 실행합니다. 다른 터미널에서 시작한 서비스는 기본적으로 조회만 가능합니다.

외부 관리자가 재시작을 담당한다면 해당 서비스의 `command`와 같은 들여쓰기에 다음과 같이 `restart`를 추가하세요. 예시의 유닛 이름은 실제 환경에 맞게 바꾸세요.

```yaml
    restart: [systemctl, --user, restart, my-vite.service]
```

`restart`를 지정하면 `r`은 소유 여부와 관계없이 그 명령만 실행합니다. 실행 제한은 120초입니다. `command`와 `restart` 모두 셸을 거치지 않는 인수 배열이므로 신뢰하는 명령만 등록하세요.
