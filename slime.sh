#!/bin/sh
set -eu

cd -P "$(dirname -- "$0")"
if [ -x .venv/bin/python ]; then
    PATH="$PWD/.venv/bin:$PATH"
    export PATH
fi

lower_command() {
    printf '%s' "$1" | LC_ALL=C tr '[:upper:]' '[:lower:]'
}

if [ "$#" -eq 0 ]; then
    set -- tui
fi
action=$(lower_command "$1")
shift
case $action in
    -h|--help|help)
        cat <<'HELP'
사용법  ./slime.sh [명령]  (영문 대소문자 구분 없음)
  doctor [sample|game]  설치 준비 확인 (기본 sample)
  tui         개발 서비스 관리 화면 (기본) · PgUp/PgDn 또는 p/n 페이지 이동
  tui --review-api   API 자동 리로드 끄기, 첫 기동 시 API·worker 맵 고정 (새 TUI에서 갱신)
  dev-commands  현재 설정의 서비스별 준비·시작 명령 조회 (실행 없음)
  dev-status  개발 서비스 상태 조회
  status      저장소 상태 조회
  setup       누락된 저장소 복제 및 검사
  setup --locked  공개 저장소만 검증된 커밋으로 복제 및 검사

처음 실행  README.md의 시작하기 → ./slime.sh setup → ./slime.sh doctor sample
공개 샘플은 Docker Compose로 실행합니다. TUI는 PostgreSQL 개발용입니다.
HELP
        if [ -f .private/README.md ]; then
            echo '로컬 전용 안내  .private/README.md · ./slime.sh doctor private'
        fi
        exit 0 ;;
esac

if ! command -v python3 >/dev/null 2>&1; then
    echo 'Python 3.10 이상과 venv, pip를 설치하세요. README.md의 시작하기를 참고하세요.' >&2
    exit 1
fi
if [ "$action" = doctor ]; then
    if [ "$#" -gt 0 ]; then
        mode=$(lower_command "$1")
        shift
        set -- "$mode" "$@"
    fi
    exec python3 -B scripts/doctor.py "$@"
fi
exec python3 scripts/workspace.py "$action" "$@"
