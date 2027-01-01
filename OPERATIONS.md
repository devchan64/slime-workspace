# 워크스페이스 운영 기록

## 콘텐츠 편집 경계

공개 게임의 배포 입력과 발행 도구는 `slime-server`에서 관리한다. 편집 DB 쓰기와 종료 발행은 독립 콘텐츠 편집 서비스(`.private/content-studio/`)가 담당한다. 워크플로의 `SLIME_SERVER_REFERENCE_ROOT`는 읽기 전용 참조본이다.

## 저장소 이관과 보존

`backend-archive-prep/`의 번들·패치·미추적 파일 보관본은 비공개 자료다. slime-backend의 원격 아카이브 전환과 공개 게시 및 운영 배포는 보류 중이다.

`slime-server-private`은 원격 아카이브와 로컬 삭제가 완료됐다. 설치·실행·검사에 기존 체크아웃을 요구하지 않는다. `server-private-archive-prep/`의 최종 백업(`p0-r17`, `p0-r18`, `p0-r19`)과 삭제 검증 기록(`cleanup`)은 비공개로 보존한다.
