#!/bin/sh
set -eu

cd -P "$(dirname -- "$0")"
if [ -x .venv/bin/python ]; then
    PATH="$PWD/.venv/bin:$PATH"
    export PATH
fi

case ${1-} in
    -h|--help|help)
        cat <<'HELP'
사용법  ./slime.sh [명령]
  tui         개발 서비스 관리 화면 (기본)
  dev-commands  현재 설정의 서비스별 준비·시작 명령 조회 (실행 없음)
  dev-status  개발 서비스 상태 조회
  status      저장소 상태 조회
  setup       누락된 저장소 복제 및 검사
HELP
        exit 0 ;;
esac

if [ "$#" -eq 0 ]; then
    set -- tui
fi
exec python3 scripts/workspace.py "$@"
