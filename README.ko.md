# pdf-drafter

[English](README.md)

발표 자료, 포트폴리오, 포스터, A4 문서 같은 쪽 단위 PDF를 **한 쪽씩, 여러 시안을 경쟁시키는 라운드로** 만드는 에이전트 스킬입니다.

- 각 쪽은 고정 크기의 HTML입니다.
- 라운드마다 같은 브리프로 시안 여러 개를 만듭니다. 예를 들어 모델을 달리하거나 배치 아이디어를 달리합니다.
- 로컬 갤러리에서 비교하고, 고르거나 피드백을 남기고, 다음 라운드로 넘어갑니다.
- 확정한 시안을 하나의 PDF로 합칩니다.

**Claude Code, Codex, Antigravity**에서 같은 방식으로 동작합니다. 모든 상태가 작업 폴더에 남기 때문에 어느 에이전트나 사람이든 이어서 작업할 수 있습니다.

## 요구사항

- macOS 11 이상 또는 Windows 10/11 (**Windows는 실기 검증 전까지 실험 단계**입니다).
- Python 3.9 이상. macOS는 Command Line Tools의 `python3`(`xcode-select --install`)이면 됩니다. Windows는 python.org 설치본을 쓰고 명령을 `py -3`로 실행합니다.
- Chromium 계열 브라우저: Google Chrome, Microsoft Edge(Windows 기본 설치) 또는 Chromium. 쪽은 이 브라우저를 창 없이(headless) 임시 프로필로 띄워 렌더링합니다. 사용자의 브라우저 프로필은 쓰지 않습니다.

그 밖에는 필요 없습니다. 빌드할 때 Node, pip 패키지, 네트워크가 필요 없습니다. PDF 합본과 검사는 스킬에 들어 있는 [pypdf](https://pypi.org/project/pypdf/)를 씁니다. 선택: 프레젠테이션 레퍼런스를 읽으려면 PowerPoint, Keynote(macOS) 또는 LibreOffice. `drafter.py doctor`로 모두 확인할 수 있습니다.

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

> 갤러리 세팅해줘

> 여기서 pdf-drafter로 16:9 발표 자료를 만들자. 표지, 문제, 해결, 데모, 마무리.

> 문제 쪽 시안 3개 만들어 줘.

> 갤러리 열어 줘.

> r01-b 바탕으로 갤러리 피드백 반영해서 다음 라운드.

> s02는 r02-a로 확정.

> PDF 만들어서 다운로드 폴더에 복사해 줘.

에이전트는 스킬에 들어 있는 스크립트를 실행합니다. 직접 실행해도 됩니다.

```bash
python3 ~/.agents/skills/pdf-drafter/scripts/drafter.py status      # macOS
py -3 "%USERPROFILE%/.agents/skills/pdf-drafter/scripts/drafter.py" status   # Windows
```

## 스타일 레퍼런스와 설정

이미지·PDF·로컬 HTML·프레젠테이션을 `ref add`로 추가하고 `ref prep`으로 전처리합니다(격자 시트는 `ref crop --grid CxR`로 나눕니다). 추출한 쪽 이미지와 사실 데이터를 토대로 테마·요소·컴포넌트·템플릿을 공통 라이브러리로 구성합니다. 갤러리의 **라이브러리**에서 자동 생성된 시트를 볼 수 있습니다.

`pack source add <폴더>`로 로컬 스타일 카탈로그를 등록하고 `pack list`로 조회한 뒤 `ref add --pack <slug>`로 팩을 복사합니다. 이미지 여러 장은 `ref add <이미지…> --name N --group`으로 순서대로 묶습니다. 준비한 쪽이 세 장 이상이면 `overview.png`도 생성합니다.

**⚙ 설정**에서 보기 환경을 바꿀 수 있습니다. 라이브 모드는 작업 설정(시스템 글꼴 포함 검사 포함)을 저장하고, 파일 모드는 변경 명령을 복사합니다.

## 예제

`examples/minimal`은 한 쪽 시안과 디자인 라이브러리가 들어 있는 작업 폴더입니다. 그 안에서 `lib sheet`, `build --all`, `gallery --open`, `deck build`를 실행해 보세요.

## 갤러리

처음 설정할 때 갤러리 모드, 라운드당 시안 수와 슬롯별 담당, 스타일 레퍼런스, 라이브러리 담당을 정합니다. 담당 에이전트는 Claude Sonnet, GPT Sol, Gemini Neon처럼 모델 계열로 고릅니다. 따로 말하지 않으면 최신 버전을 medium 수준으로 씁니다. 나중에 바꾼 설정은 "이번만"이라고 하지 않는 한 이후 라운드에도 저장됩니다. 갤러리는 저장된 모드로 엽니다. 기본값인 라이브 모드는 127.0.0.1에서 실행되며, 여러 프로젝트에서 동시에 열 수 있습니다.

- **live**(주소로 연 경우): *확정*과 *피드백*이 바로 저장됩니다. **내보내기 ▾**로 deck PDF, 확정 이미지 Zip, 모든 버전 이미지 Zip을 저장하며, 매번 저장 창이 위치를 묻습니다(저장 창을 쓸 수 없는 환경에서는 브라우저가 파일을 내려받습니다).
- **파일**(`_gallery/index.html`): 읽기 전용이며, 제목 옆에 "파일 모드 · 읽기 전용" 배지가 보입니다. 확정·피드백·내보내기 버튼은 비활성으로 표시됩니다. 마우스를 올리면 설명이 나오고, 누르면 에이전트에게 붙여 넣을 문장을 복사합니다. PDF는 갤러리가 열려 있든 아니든 에이전트에게 요청하거나 `drafter.py export pdf` / `deck build`로 언제든 만들 수 있습니다.

상단에서 **슬라이드**와 **라이브러리**를 전환할 수 있습니다. 사이드바에는 쪽 또는 시트 목록과 하단 **⚙ 설정** 버튼이 있습니다. 시안에서 HTML·이미지(2배)·보고서를 볼 수 있습니다. 라이브러리 시안의 HTML은 빌드 당시 스타일로 열리며, 보기 창에서 현재 스타일로 전환할 수 있습니다.

피드백 입력 아래의 **시안 정보**에서 설명, 담당 에이전트, 테마, 부모 시안을 보고, 검사 경고·오류가 무슨 뜻인지 확인할 수 있습니다. 그 영역에서 아래로 스크롤하면 미리보기가 절반 크기까지 줄어 정보를 넓게 볼 수 있고, 다시 위로 올리면 원래 크기로 돌아옵니다.

보기 창 키:
- ← / →: 이전·다음 시안
- ↑ / ↓: 위·아래 라운드로 이동하며, 항상 그 라운드의 첫 시안을 엽니다
- Esc: 닫기

## 작업 폴더 구조

```
drafter.json      설정: 쪽 크기, 묶음, 검사 규칙, 합본
state.json        확정, 피드백, 제자리 수정 이력
library/          디자인 카탈로그, 테마, 컴포넌트, 템플릿, 시트
references/       사용자 레퍼런스와 전처리한 쪽 이미지
shared/           기존 작업 폴더의 디자인 토큰, 기본 CSS, 폰트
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

`scripts/drafter/_vendor/`에 들어 있는 외부 코드는 각자의 라이선스를 따릅니다: pypdf 6.21.4(BSD-3-Clause, `_vendor/pypdf/LICENSE`), typing_extensions 4.16.0(PSF-2.0, `_vendor/typing_extensions.LICENSE`). `_vendor/README.md`를 보세요.

## 시안 검사와 슬롯별 방향 (4.1)

빌드할 때 글자 대비가 부족하거나 한글 단어 중간에서 줄이 바뀌면 경고합니다. `lib sheet`와 `lib check`를 실행하면 라이브러리의 대비 문제를 `library/contrast.json`에 기록합니다. 쪽에서는 라이브러리에서 온 색 문제를 참고로 표시합니다.

`round new --direction a="…"`로 슬롯별 방향을 정합니다. 여러 슬롯이 있는 진행 중인 라운드에서 방향이 비면 `status <쪽>`이 알려 줍니다. 새 라이브러리에는 `Signature`와 `Avoid` 절이 들어가며, 항목을 추가하면 `lib check`가 두 절을 검사합니다.

## 전역 라이브러리 (4.0)

디자인 라이브러리를 컴퓨터에 하나만 두고(`~/.pdf-drafter/libraries/<이름>/`, 위치는 `PDF_DRAFTER_HOME`으로 변경) 여러 프로젝트가 쓸 수 있습니다. `lib create` 또는 `lib adopt`로 만들고, `lib release`로 완성본(판)을 내고, 프로젝트는 `lib use <이름>`으로 한 판의 사본을 고정합니다. 새 판은 `lib update`를 할 때만 반영되므로 다른 프로젝트의 수정이 내 쪽을 바꾸지 않습니다. 쪽을 확정하면 라이브러리에 사용 예시로 저장됩니다(끄려면 `config set library.record_usage false`). 전역 라이브러리를 쓰지 않는 프로젝트는 이전과 같습니다. `references/library.md` §11과 `references/commands.md`를 보세요.
