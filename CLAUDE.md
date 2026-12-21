# 프로젝트 프로토콜

## 구조 규칙

이 프로젝트는 ln-structure 를 따른다. 규칙과 해결 방법은 필요할 때 `.claude/for-agent-codingprotocol-ln-structure.md`(공통)와
`.claude/for-agent-codingprotocol-ln-structure-python.md`(파일 이름, 표면 파일, import 문법과 예시)를 읽는다.

`lnt check`, `lnt doc` 이 규칙과 문서를 검사한다. 훅이 편집마다 자동 실행하고, 위반 메시지에 해결 방법이 함께 나온다.

## 프로젝트 설명

여러 CLI 에이전트(Claude Code 등) 세션을 탭으로 다루고, 응답을 사안 단위 블록으로 쪼개 답변·보류·기각으로 처리하는 개인용 UI.

- 개발 의도와 방향: `개발계획.md` (작업 전에 읽는다)
- 사안 출력 규약: `docs/item-protocol.md`
- 설치, 실행, 문제 해결: `INSTALL.md`
- 패널의 동작과 기록 위치, 서버 다시 띄우기: `docs/dev-guide.md`

## 추가 규칙

- 이 파일은 사용자만 직접 고친다. 에이전트는 고치지 않는다
