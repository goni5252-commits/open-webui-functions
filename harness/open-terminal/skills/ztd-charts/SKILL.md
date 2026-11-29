---
name: ztd-charts
description: 표·CSV·수치 데이터를 ztd-charts CLI로 검증하고 한국어 PNG/SVG 또는 인터랙티브 HTML 차트로 생성·수정한다.
---

# ztd-charts

공통 AGENTS.md의 workspace·첨부·전달 규칙을 적용합니다. MCP/mcpo 없이 Open Terminal에서 설치된 `ztd-charts` 명령을 실행합니다.

## 준비와 생성

1. `command -v ztd-charts`와 `ztd-charts --help`로 사용 가능 여부를 확인합니다. 없으면 설치가 필요한 상태를 보고합니다. 일반 제작 요청에서 npm/npx로 공유 환경을 설치·업데이트하지 않습니다. 관리자 설치는 공통 INSTALL.md를 참고합니다.
2. 입력 파일을 사용자 workspace에 준비하고 실제 열 이름·단위·결측값을 확인합니다. 원본 수치를 보존하며 예제 데이터를 실제 결과로 전달하지 않습니다.
3. `ztd-charts list` 또는 `ztd-charts suggest input.csv --out-dir suggestions --locale ko`로 후보를 확인합니다. `ztd-charts info <type>`와 `ztd-charts schema <type>`로 필요한 규격만 확인합니다. 추천 결과에 데이터가 생략되어 있으면 실제 전체 데이터를 규격에 넣습니다.
4. workspace에 `chart.json`을 작성합니다. 기본 구조는 `type`, `data`, `encoding`, 선택적인 `options`, `card`입니다. 한국어 제목·단위·요약은 데이터 근거에 맞춥니다. CSV는 로컬에서 읽어 inline rows 또는 `{ "csv": "..." }`로 넣을 수 있습니다. 외부 URL 업로드는 필요하지 않습니다.
5. 아래 검증을 통과한 뒤 원하는 형식으로 렌더링합니다. 파일명은 해당 작업의 고유 workspace 안에서 정합니다.

```bash
ztd-charts validate chart.json --locale ko
ztd-charts render chart.json --out chart.png --theme light --scale 2 --locale ko
```

SVG 요청에는 `--out chart.svg`를 사용합니다. 대화형 결과 요청에는 다음을 사용합니다.

```bash
ztd-charts render chart.json --out chart.html --interactive --locale ko
```

## 확인과 전달

- 명령 종료 상태와 파일 존재·크기를 확인하고, PNG를 열어 한국어 글꼴·잘림·범례·원본 수치와의 일치를 검수합니다. 시각 검수가 불가능하면 그 범위를 알립니다.
- HTML은 실제 미리보기에서 툴팁 등 상호작용이 동작해야 대화형 표시 성공으로 보고합니다. OpenWebUI 버전/미리보기에서 스크립트 실행이 제한되면 PNG 미리보기와 HTML 다운로드를 함께 제공합니다. 일반 HTML 출력에 자동으로 상호작용이 생긴다고 가정하지 않습니다.
- `display_file`로 결과를 전달하고 반환 메타데이터를 확인합니다. 수정 요청에는 보관한 JSON과 원본 데이터를 사용하여 다시 검증·생성합니다.

공식 규격 및 CLI: https://github.com/Junhan2/ztd-charts/blob/main/docs/guide.md#cli
