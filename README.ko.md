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

## 처음 설정 예시

새 Mac에서 첫 시안을 만들기까지의 전체 과정입니다.

**1. Command Line Tools 확인** (`python3`와 `swiftc`가 여기 들어 있습니다):

```bash
xcode-select -p || xcode-select --install
```

**2. 스킬 설치.** 쓰는 에이전트를 모두 지정합니다:

```bash
npx skills add jaewonE/pdf-drafter -g -a claude-code codex antigravity -y
```

**3. 확인.** 처음 실행할 때 WebKit 렌더러를 컴파일합니다(약 10초):

```bash
python3 ~/.agents/skills/pdf-drafter/scripts/drafter.py doctor
```
```
ok   macOS 11+                          macOS 26.6
ok   python3 >= 3.9                     3.9.6
ok   swiftc                             …/swiftc
ok   drafter-render helper              ~/Library/Caches/pdf-drafter/<hash>/drafter-render
all requirements met
```

**4. 작업 시작.** 빈 폴더에서 에이전트를 열고 만들 문서를 설명합니다:

```bash
mkdir ~/work/pitch-deck && cd ~/work/pitch-deck
claude        # 또는 codex, agy
```

> pdf-drafter로 16:9 한국어 발표 자료를 만들자. s01 표지, s02 문제, s03 해결. 대표 색 #2F5BEA, 폰트는 Pretendard(파일은 ~/Fonts에 있음).

또는 이렇게만 말해도 됩니다:

> 갤러리 세팅해줘

어느 쪽이든 에이전트가 설정 전체를 진행합니다. 추측할 수 없는 것(쪽 크기, 제목, 쪽 구성)을 묻고, 이어서 두 가지를 차례로 묻습니다.

1. **갤러리 모드:** live(권장, 페이지에서 확정·피드백·내보내기 가능) 또는 파일(읽기 전용, 버튼이 에이전트에게 붙여 넣을 문장을 복사).
2. **라운드 설정:** 라운드마다 만들 시안 수와 각 시안의 담당. 에이전트가 먼저 이 Mac에 설치·로그인된 에이전트 CLI를 확인하고(`drafter.py agents`), `a: Anthropic Claude Sonnet (claude)`, `b: OpenAI GPT sol (codex)`, `c: Google Gemini flash (agy)`처럼 섞어서 제안합니다. 추론 수준은 따로 고르지 않으면 모두 **medium**입니다.

답은 따로 요청하지 않는 한 이후 모든 작업에 적용됩니다. 그 결과 작업 폴더는 다음과 같습니다:

```
pitch-deck/
├── drafter.json        크기 1920×1080, 합본 "main" = s01, s02, s03
├── state.json
├── shared/styles/      tokens.css(색·폰트), base.css
├── shared/fonts/       복사된 폰트 파일
├── rules/              시안이 따라야 할 형식 규칙
└── pages/s01 … s03/    BRIEF.md, refs/, attempts/
```

**5. 첫 라운드와 검토:**

> s02 시안 3개 만들어 줘.

> 갤러리 열어 줘.

에이전트가 슬롯마다 시안을 만들고 빌드 검사 통과를 확인한 뒤 갤러리를 엽니다. *확정*으로 고르거나 *피드백*으로 메모를 남긴 다음, 다음 라운드나 PDF를 요청하면 됩니다.

## 사용

작업 폴더에서 에이전트에게 말하면 됩니다.

> 갤러리 세팅해줘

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

설정할 때 에이전트가 갤러리 모드(live 권장)와 라운드마다 만들 시안 수, 슬롯별 담당 에이전트를 묻습니다. "갤러리 열어줘"라고 하면 항상 기본 브라우저로 **live 갤러리**를 엽니다(`serve --open`, 127.0.0.1의 로컬 서버). 파일 `_gallery/index.html`의 경로도 함께 알려 줍니다. 여러 프로젝트의 live 갤러리를 동시에 열어도 됩니다.

- **live**(주소로 연 경우): *확정*과 *피드백*이 바로 저장됩니다. **내보내기 ▾**로 deck PDF, 확정 이미지 Zip, 모든 버전 이미지 Zip을 저장하며, 매번 macOS 저장 창이 위치를 묻습니다.
- **파일**(`_gallery/index.html`): 읽기 전용이며, 제목 옆에 "파일 모드 · 읽기 전용" 배지가 보입니다. 확정·피드백·내보내기 버튼은 비활성으로 표시됩니다. 마우스를 올리면 설명이 나오고, 누르면 에이전트에게 붙여 넣을 문장을 복사합니다. PDF는 갤러리가 열려 있든 아니든 에이전트에게 요청하거나 `drafter.py export pdf` / `deck build`로 언제든 만들 수 있습니다.

화면 구성: 위쪽에 묶음 탭이 있고 오른쪽 끝에 **발표**와 **내보내기**가 있습니다. 왼쪽 사이드바에 쪽 목록이 있고, 설정(정렬, 썸네일 크기, 언어, 모드)은 사이드바 아래쪽에 고정되어 있습니다. 시안마다 HTML·이미지(2배)·보고서 보기가 있습니다.

보기 창 키:
- ← / →: 이전·다음 시안
- ↑ / ↓: 위·아래 라운드로 이동하며, 항상 그 라운드의 첫 시안을 엽니다
- Esc: 닫기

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
