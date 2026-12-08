# pdf-drafter

[English](README.md)

발표 자료, 포트폴리오, 포스터, A4 문서 같은 쪽 단위 PDF를 **한 쪽씩, 여러 시안을 경쟁시키는 라운드로** 만드는 에이전트 스킬입니다.

- 각 쪽은 고정 크기의 HTML입니다.
- 라운드마다 같은 브리프로 시안 여러 개를 만듭니다. 예를 들어 모델을 달리하거나 배치 아이디어를 달리합니다.
- 로컬 갤러리에서 비교하고, 고르거나 피드백을 남기고, 다음 라운드로 넘어갑니다.
- 확정한 시안을 하나의 PDF로 합칩니다.

**Claude Code, Codex, Antigravity**에서 같은 방식으로 동작합니다. 모든 상태가 작업 폴더에 남기 때문에 어느 에이전트나 사람이든 이어서 작업할 수 있습니다.

## 요구사항

- macOS 11 이상
- Xcode Command Line Tools (`xcode-select --install`). `python3`(3.9 이상)와 `swiftc`가 여기 들어 있습니다.

그 밖에는 필요 없습니다. 쪽은 macOS WebKit으로 렌더링합니다. 렌더링을 맡는 작은 Swift 도우미는 처음 쓸 때 소스에서 컴파일됩니다. 빌드할 때 Chrome, Node, pip 패키지, 네트워크가 필요 없습니다.

## 설치

```bash
npx skills add jaewonE/pdf-drafter -g
```

설치 중에 사용할 에이전트를 고릅니다. 갱신은 `npx skills update -g`로 합니다.

Node 없이 설치하려면:

```bash
git clone https://github.com/jaewonE/pdf-drafter.git ~/.agents/skills/pdf-drafter
ln -s ~/.agents/skills/pdf-drafter ~/.claude/skills/pdf-drafter            # Claude Code
ln -s ~/.agents/skills/pdf-drafter ~/.gemini/config/skills/pdf-drafter     # Antigravity
# Codex는 ~/.agents/skills 를 바로 읽습니다
```

## 사용

작업 폴더에서 에이전트에게 말하면 됩니다.

> 여기서 pdf-drafter로 16:9 발표 자료를 만들자. 표지, 문제, 해결, 데모, 마무리.

> 문제 쪽 시안 3개 만들어 줘.

> 갤러리 열어 줘.

> r01-b 바탕으로 갤러리 피드백 반영해서 다음 라운드.

> s02는 r02-a로 확정.

> PDF 만들어서 다운로드 폴더에 복사해 줘.

에이전트는 스킬에 들어 있는 스크립트를 실행합니다. 직접 실행해도 됩니다.

```bash
python3 ~/.agents/skills/pdf-drafter/scripts/drafter.py status
```

## 예제

`examples/minimal`은 브리프, 시안 3개, 확정 기록이 들어 있는 2쪽짜리 작업 폴더입니다. 그 안에서 `build --all`, `gallery --open`, `deck build`를 실행해 보세요.

## 갤러리

`_gallery/index.html`은 파일로 바로 열리며 읽기 전용입니다. 이때 *확정*·*피드백* 버튼은 에이전트에게 붙여 넣을 문장을 복사합니다. `serve --open`으로 로컬 서버(127.0.0.1)를 띄우면 같은 버튼이 `state.json`에 바로 기록합니다.

갤러리에는 다음 기능도 있습니다.
- 시안마다 HTML·이미지·보고서 보기
- parent·children 시안 사이 이동
- 발표 모드
- 영어·한국어 화면 전환

## 작업 폴더 구조

```
drafter.json      설정: 쪽 크기, 묶음, 검사 규칙, 합본
state.json        확정, 피드백, 제자리 수정 이력
shared/           이 작업의 디자인 토큰, 기본 CSS, 폰트
rules/            이 작업의 형식 규칙 문서 (시안 작성자가 읽음)
pages/<id>/       BRIEF.md, refs/, attempts/rRR-x/ (index.html, page.css, assets/, out/)
decks/            합본 PDF와 이전본
_gallery/         생성된 갤러리
```

## 원칙

- 시안을 덮어쓰지 않습니다. 수정본은 parent가 기록된 새 시도입니다. 제자리 수정은 사용자가 요청할 때만 하며, 수정 전에 이전 상태를 보관합니다.
- 화면 확인은 사용자가 합니다. 에이전트는 자동 검사(크기, 넘침, 최소 글자, 폰트 내장, 네트워크 없음)만 통과시킵니다.
- 스킬은 에이전트를 직접 호출하지 않습니다. 시안 슬롯마다 자립형 지시문을 만들고, 누가 만들지는 에이전트나 사용 환경이 정합니다.

## 라이선스

GPL-3.0. [LICENSE](LICENSE)를 보세요.
