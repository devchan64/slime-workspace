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
python3 scripts/workspace.py setup
python3 scripts/workspace.py status
```

`setup`은 [workspace.yaml](workspace.yaml)에 등록된 저장소 중 폴더가 없는 항목만 main에서 복제합니다. 기존 폴더의 브랜치와 미커밋 변경은 유지합니다. 실행 방법은 각 저장소의 README를 참고하세요.

`status`는 origin을 확인하고 브랜치, 커밋, 변경 여부를 표시합니다. 저장소가 없거나 연결에 문제가 있으면 종료 코드 1을 반환합니다.

## 구성 관리

같은 소유자의 추가 저장소는 workspace.local.yaml의 repositories 항목에 같은 형식으로 등록할 수 있습니다. 로컬 설정과 하위 저장소는 루트 Git 추적 대상에서 제외됩니다.

workspace.lock.yaml의 pending은 아직 통합 검증된 커밋 조합이 없다는 뜻입니다. setup은 잠금 파일을 적용하지 않습니다.
