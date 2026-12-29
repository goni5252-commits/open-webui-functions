# Open WebUI Functions

OpenWebUI에서 대화, 이미지 생성, 한글 OCR과 문서 내보내기를 사용하는 함수 모음입니다. 아래 JSON은 항상 최신 버전입니다.

| 함수 | 버전 | 간단한 설명 | 다운로드 |
|---|---|---|---|
| OpenAI Responses | 1.11.8 | GPT-6 자동 모델 선택, 이미지 생성·편집, 원본 PDF/OCR, Terminal 문서 제작 | [JSON](function-openai_responses.json) |
| Google Gemini | 1.32.8 | Gemini Helium·4·3.8 자동 추론·스트리밍 도구 호출·이미지·OCR·하네스·도구 실행 진단 | [JSON](function-google_gemini.json) |
| Gemini RAG Bypass | 1.0.1 | 백엔드 RAG 검색을 우회하고 첨부 원본을 Gemini에 전달하는 필터 | [JSON](function-google_gemini_rag_bypass.json) |
| EXAONE Auto | 1.0.0 | K-EXAONE 2.5 텍스트 대화의 low/high/max 자동 추론 선택 | [JSON](function-exaone_auto.json) |
| 한글 문서 내보내기 | 3.4.4 | 답변의 표·수식·이미지 등을 HWPX로 저장 | [JSON](function-한글문서_내보내기.json) |
| 엑셀로 내보내기 | 0.4.4 | 답변의 Markdown 표를 XLSX로 저장 | [JSON](function-엑셀로_내보내기.json) |

Open WebUI 0.14.0의 자동화 등 복합 도구 인수를 지원합니다. API에서 직접 표현할 수 없는 인수는 JSON 문자열로 전달하고 실행 직전에 원래 JSON 값으로 복원합니다. OpenAI의 자유 형식 인수와 Gemini의 복합 객체를 보존하며, 자동화 수정 시 생략한 필드를 임의로 채우지 않습니다.

OpenAI 자동 모델은 바이트 확인·기존 글 분량 조정에 Luna/low와 로컬 UTF-8 일괄 검산을 적용합니다. 단일 코드 블록의 단순 바이트 확인은 API 없이 계산합니다. `BYTE_TASK_ECONOMY=true`, `BYTE_TASK_MAX_ROUNDS=4`(최종 답변 포함), `BYTE_TASK_OUTPUT_BUDGET=12000`(추론 포함 누적 출력)이 기본값입니다. 새 세특 작성·분석·파일 작업과 직접 선택한 모델은 이 제한에서 제외하며, 일반 작업의 `MAX_FUNCTION_CALL_LOOPS=64`는 유지합니다. 입력 비용·하루 전체 지출을 제한하는 기능은 아닙니다. 정확한 바이트 수 미달성이나 한도 도달은 숨기지 않고 알립니다.

## 설치

1. 사용할 JSON을 다운로드해 OpenWebUI 관리자 패널의 함수에서 가져오고 활성화합니다.
2. API 연결 함수의 Valves에 API 키와 필요한 설정을 입력합니다.
3. 기존 함수 ID와 대화 연결을 유지하려면 [Python 원본](functions/)의 코드를 기존 함수 편집 화면에 붙여 넣고 저장합니다.

각 함수 헤더의 OpenWebUI 최소 버전과 의존성을 확인하세요. 헤더의 `requirements` 자동 설치를 꺼두었다면 서버에 직접 설치해야 합니다. Gemini는 `google-genai==3.3.0`을 사용하며, 이미 다른 SDK가 로드되어 있었다면 설치 후 서버를 재시작하세요. GitHub 업데이트만으로 서버 함수가 바뀌지는 않습니다.

## Gemini Helium · Hydrogen · Neon

- OpenWebUI 0.13.4 내장 시각화(`render_visualization`)의 완료된 호출·결과를 화면에 보존합니다. 모델에서 시각화 도구를 활성화하세요. HTML 임베드와 Terminal 파일 표시도 지원합니다.
- 일반 대화: `gemini-helium`, `gemini-4-hydrogen`, `gemini-4-neon`. `AUTO_THINKING=true`이면 요청에 따라 low/medium/high를 로컬 판단하며 xhigh는 high로 제한합니다(Helium은 수동 `minimal`도 지원). 대화별 추론 설정이 우선합니다.
- 이미지 생성·편집: `ENABLE_CONVERSATION_IMAGES=true`, `CONVERSATION_IMAGE_SMART_SELECTION=true`. 요청에 맞춰 `AUTO_IMAGE_MODEL`(기본 `gemini-3.1-flash-image`)을 호출합니다. 일반 대화에서는 불필요한 이미지 도구를 제외하고 스트리밍을 유지합니다.
- HWPX 제작: 일반 Gemini 모델에 Open Terminal을 연결하고 native 도구 호출을 사용하세요. Terminal에 설치된 kordoc으로 문서를 생성하고 확인한 뒤 파일 카드로 반환하도록 안내합니다.
- 도구 진단: `TOOL_PROGRESS_STATUS=True`는 실제 도구별 시작·종료·실패, 작업 단계와 소요 시간을 표시합니다. `TOOL_DIAGNOSTICS=True`는 `google_ai.pipe.tools` 서버 로그에 같은 진단 ID, 제공된 도구 목록, 호출 결과 상태를 기록합니다. 명령·인자·결과 원문은 이 진단 로그에 포함하지 않습니다. 단계명은 실제 호출 명령에서 분류한 요약이며 모델의 내부 추론이 아닙니다. `NATIVE_TOOL_MAX_ROUNDS=40`은 SDK 자동 도구 호출의 원격 호출 한도(1–100)이며 증가 시 시간·비용이 늘 수 있습니다. 미실행 도구가 남으면 화면에 미완료 상태를 표시하고 실행한 것으로 주장하지 않습니다. 서버의 로그 핸들러/수집 설정이 INFO를 버리면 운영 설정도 확인해야 합니다.
- 공통 하네스: `DOCUMENT_WORKFLOW_MODE=harness`, `ENABLE_TERMINAL_HARNESS=True`, `TERMINAL_HARNESS_ROOT=<실제 설치 경로>`, `TERMINAL_HARNESS_ENTRYPOINT=AGENTS.md`를 설정합니다. 이번 Windows 영구 볼륨 설치 경로는 `/home/harness-ppt-kordoc/openwebui-harness`입니다. 학교 site를 사용하면 `TERMINAL_HARNESS_SITE_ROOT`도 지정합니다. 실제 Terminal 도구가 모델에 제공되는 호출에서 HWP/HWPX·PPT·ztd-charts·학교 양식 작업에만 MD/catalog 읽기 명령을 자동 안내하며, 일반 대화와 단순 엑셀(XLSX)/CSV 집계·Python 계산 작업은 하네스 조회를 생략합니다. 기본 `simple`은 기존 동작을 유지합니다. OCR·이미지 생성·백그라운드 작업·검색 전용 호출에는 연결하지 않습니다. 관리자 Open Terminal 연결 시 `ENABLE_TERMINAL_ATTACHMENT_TRANSFER=True`(기본값)로 `list_chat_attachments`·`prepare_terminal_files`를 제공해 첨부된 엑셀·CSV·한글 원본을 Terminal로 바로 복사해 처리할 수 있습니다. Gemini는 별도 locator 도구 대신 기존 Terminal에 읽기 명령을 직접 안내합니다.
- 한글 OCR: **Gemini Helium / 4 Hydrogen / 4 Neon 한글 OCR (High-Res)**: `gemini-helium-ocr`, `gemini-4-hydrogen-ocr`, `gemini-4-neon-ocr`. 기본 고해상도·low 추론으로 원문을 전사하며 검색·이미지 생성 도구를 제외합니다. 기존 Flash OCR과 `OCR_*` 설정을 공유합니다.
- RAG 우회: **Gemini RAG Bypass 필터를 활성화하고 사용할 Gemini 모델에 적용**하세요. 기본 접두사는 `google_gemini`이며 함수 ID를 바꾸었다면 필터의 `MODEL_ID_PREFIXES`도 맞추세요. OCR은 원본 PDF 전달에 실패하면 일부 추출 텍스트로 대체하지 않습니다.
- Vertex AI 429/일시적 서버 오류는 일반 대화·OCR에서 `RETRY_COUNT`(기본 2)만큼 재시도합니다. 429는 약 4초·8초에 무작위 지연을 더해 대기합니다. 스트림의 첫 데이터 수신 전 오류도 처리하며, 수신 이후·네이티브 도구 작업·이미지 생성 요청은 전체 재실행하지 않습니다. Google 측 용량이나 할당량 문제 자체를 해결하지는 않습니다.
- 기존에 저장된 `MODEL_ADDITIONAL` 설정에도 Helium, Hydrogen, Neon을 자동 등록합니다. 모델 표시가 API 접근 권한을 보장하지는 않으며 실제 사용에는 해당 모델을 호출할 수 있는 Gemini API 키가 필요합니다.
- 모델 목록을 제한했다면 `MODEL_WHITELIST`에 사용할 모델 ID를 추가하세요. OCR 표시에는 `ENABLE_OCR_VIRTUAL_MODEL=true`가 필요합니다.

자동 판단에는 별도 분류 API 호출이 없습니다. 실제 추론·이미지 생성·검색에는 시간과 비용이 들며, OCR 정확도와 응답 속도를 보장하지 않습니다.

## 파일 전달 · OpenAI · EXAONE

- OpenAI 1.11.8 / Gemini 1.32.8은 **OpenWebUI 0.14.0 이상**을 요구합니다. 구버전 모델 호환 코드(GPT-5~5.6 계열·5.6 라우터, Gemini 2.5/`thinking_budget`·3.0~3.7 레거시 분기·Veo 동영상 생성)를 정리했습니다. 인증된 서버 작업실의 `display_file` 결과를 실제로 읽고(최대 50 MiB), 사용자 소유의 OpenWebUI 파일로 저장한 뒤 현재 메시지·대화에 연결하고 `chat:message:files`로 첨부 칩을 실시간 표시합니다. 이미지(`png`/`jpg`/`webp` 등)는 `message.files`에만 1회 표시하고 `display_file`/`read_file` 도구 출력의 중복 이미지는 제외합니다. `ztd`/`ztd-charts` 또는 다운로드 가능한 차트·HTML 요청에서는 내장 `render_visualization`으로 우회하지 않고 Terminal의 `ztd-charts` CLI와 `deliver_terminal_files`를 사용하도록 안내합니다. 단독 `.html`/`.htm` 파일(6 MB 이하 UTF-8)은 다운로드 시 Cloudflare Rocket Loader나 로컬 HTTPS 필터(유니콘 프로 등)가 스크립트를 주입하지 못하도록 `application/octet-stream`으로 저장해 원본 바이트 그대로 보존하면서, 화면 표시는 원본 레이아웃을 건드리지 않는 순수 자동 높이 스크립트만 주입해 `FullHeightIframe`으로 세로 스크롤바 없이 전체 표시합니다(200 KB 초과는 완료 시 1회 전송). 모든 비이미지 전달 파일은 답변 하단에 OpenWebUI 공식 원클릭 다운로드 링크(`/api/v1/files/<id>/content?attachment=true`)와 파일 탐색기 경로(`홈 > workspaces > ...`)를 자동 표시합니다. `.hwpx` 파일은 원본을 상단 첨부 칩과 미리보기 상단 원본 다운로드 버튼(3 MB 이하)으로 바로 내려받을 수 있게 하면서 본문·표·이미지를 정리한 HTML 미리보기를 카드에 자동 렌더링합니다(실제 한글 앱의 글꼴·여백·쪽 나눔과는 다를 수 있음). 공유 대화의 읽기 권한을 가진 로그인 사용자는 작업실 세션 대신 저장 파일 URL로 다운로드합니다. 비공개 파일을 공개하거나 다른 사용자의 작업실 권한을 우회하지 않습니다. 개인 Direct 연결은 기존 표시 방식을 유지합니다. 파일 읽기·저장·대화 연결 실패는 전달 실패로 표시하며 문서를 재생성하지 않도록 안내합니다.
- 이전에 생성된 작업실 카드가 자동 복구되지는 않습니다. 원래 작업실에 파일이 남아 있다면 소유자가 그 대화에서 **기존 파일을 다시 전달**하도록 요청하세요. 공유가 스냅샷 방식이면 공유 내용을 갱신해야 새 첨부가 반영됩니다. 삭제된 작업실 파일을 복원하지는 못합니다.
- 일반 대화 이미지 도구는 저장된 현재 분기의 조상 메시지에서 이미지 파일 ID를 복구하고, 편집 직전에 파일 읽기 권한을 다시 검사합니다. 분기 식별자가 없으면 다른 분기를 추측해 읽지 않습니다. 업로드 응답의 객체/딕셔너리를 모두 지원하며 생성 이미지는 메시지 첨부로 보존합니다. 저장 실패 시 화면에 보존된 이미지를 안내하고 자동 재생성하지 않습니다. OpenAI 이미지 전용 모델도 저장 이미지의 인증 읽기와 결과 저장을 사용합니다.
- 이미지 안전 필터 거절·원본 읽기 실패·시간 초과를 구분하고 API 요청 ID를 보존합니다. 안전 거절이나 시간 초과 후에는 같은 요청 안에서 프롬프트를 바꿔도 재호출하지 않습니다. 기존 그림의 PDF 배치는 문서 도구를 사용하도록 안내합니다. 실제 서버 다운로드·공유 계정·유료 API 동작은 별도 확인이 필요합니다.

- OpenAI와 Gemini의 최종 파일은 `deliver_terminal_files`가 Terminal `display_file`로 확인하여 전달합니다. 같은 작업실·같은 경로의 카드는 현재 응답 안에서 최신 결과 하나로 갱신합니다. Terminal 작업 후 카드 없이 응답을 끝내려 하면 호출 횟수 한도 내에서 한 차례 전달 보완을 시도하며, 전달할 파일이 없으면(`paths=[]`) 불필요한 재응답 호출 없이 기존 답변을 유지합니다. Gemini는 `NATIVE_TOOL_STREAMING_SAFE_MODE=false`(기본값)에서 네이티브 도구 호출 시에도 스트리밍 도구 루프를 사용해 첫 응답 지연을 줄이며, 필요 시 `true`로 이전 비스트리밍 SDK AFC 모드로 되돌릴 수 있습니다. 표시 실패 시 원래 도구 결과와 파일 존재 여부를 모델에 전달하여 경로·백그라운드 작업 완료 상태 및 다중 사용자 Open Terminal의 `0700` 디렉터리 권한(`chmod g+rx`/`g+r`)을 확인하게 합니다. 실패를 성공으로 처리하지 않습니다.

- OpenAI는 최신 `base_user_prompt`와 기존 `user_prompt`를 지원합니다. `Logs`의 `Tool diagnostics`, `Tool execution`, `File display diagnostics`에서 도구 전달·호출·파일 표시 단계를 확인할 수 있습니다. 진단에는 도구 인수나 파일 내용을 기록하지 않습니다.
- OpenAI는 OpenWebUI의 `machine` 도구·프록시·파일 표시 이벤트를 지원하고 기존 `terminal` 연동도 유지합니다.

- OpenAI는 대화 기록의 `content: null` 메시지를 빈 내용으로 처리하며, 요청 실패 시 서버 로그에 traceback을 남깁니다.
- OpenWebUI 0.13.4 내장 시각화(`render_visualization`)의 완료된 호출·결과를 화면에 전달합니다. 모델에서 시각화 도구를 활성화해야 하며, HTML 임베드와 Terminal 파일 표시도 지원합니다.
- OpenAI의 `gpt-6.2-auto`는 일반 대화·설명·글쓰기에 GPT-6.2 Sol/low, 생기부 분석·근거 중심 작업에 최대 GPT-6.2 Sol/medium을 주력으로 사용합니다. 단답(`trivial`)은 GPT-6.1 Terra/low, 학습지·반복 자료·PPT·일반 구현은 GPT-6.1 Terra(low~medium)를 사용하며, Luna는 기계적 대량 데이터 처리와 바이트 확인·분량 조정에만 사용합니다. 명확한 학습지 제작·생기부 요청은 별도 분류 API 호출을 생략합니다. 이미지 생성, `gpt-6-ocr`, Terminal 파일 도구를 지원합니다. 기존 `gpt-6-auto` 모델 목록은 새 이름으로 이전되며 기존 대화의 호출도 호환됩니다.
- 일반 PDF는 외부 OCR(Mistral 등)을 거치지 않고 `PDF_NATIVE_MAX_MB` 한도 내에서 원본 `input_file`로 OpenAI API에 직접 전달합니다. 해당 모델의 File Upload를 켜고 File Context를 꺼 중복 RAG 주입을 방지하세요. 일반 텍스트 대화에서는 `CONVERSATION_IMAGE_SMART_SELECTION=true`(기본값)로 불필요한 이미지 이력 조회와 도구 주입을 생략하며, 스트리밍 델타 병합·배치 영속화·비동기 파일/이미지 처리를 적용합니다.
- EXAONE Auto는 텍스트 전용이며 자동 모드에서 분류와 답변 API를 각각 호출합니다. 첨부·도구·이미지는 지원하지 않습니다.

## 문서 제작과 내보내기

HWPX/XLSX Action은 기존 답변을 파일로 저장합니다. 브라우저의 단일 `event_call` 세션이 유휴·재연결·정책 차단 등으로 실패해도 생성된 파일을 사용자 소유의 OpenWebUI 파일로 안전하게 저장해 메시지 첨부 칩으로 연결하고, `new Function`을 쓰지 않는 `FullHeightIframe`(`embeds`) 다운로드 카드를 표시해 20초 이내 자동 다운로드(재방문 시 중복 다운로드 방지)와 원클릭 `다운로드` 버튼을 함께 제공합니다. 새 문서·PPT 제작에는 별도 Open Terminal 연결이 필요합니다. 고급 문서 작업은 최신 [Open Terminal 하네스 v1.3.0](harness/open-terminal-harness-v1.3.0.zip)과 [설치 안내](harness/open-terminal/INSTALL.md)를 참고하세요.

PPT 제작은 기본 빌더·python-pptx/PptxGenJS를 사용하며, 별도 설치된 PPT Master(`/opt/ppt-master`, 전용 Python `/opt/ppt-master-venv`)는 사용자가 현재 작업에 명시적으로 요청했을 때만 원본 지침을 읽고 사용합니다. 일반 PPT 요청이나 HWP/HWPX → PPT 요청만으로는 선택하지 않습니다. 공통 하네스의 AGENTS/catalog 및 presentation·hwpx 지침을 함께 갱신하고 OpenAI Responses는 1.9.8 이상, Gemini는 1.28.1 이상을 적용하세요. OpenAI의 simple·harness 모드 모두 명시적 선택 지침을 적용합니다. 이 지침과 하네스 ZIP에 PPT Master 자체는 포함되지 않습니다.

HWP/HWPX → PPT 요청은 기존 kordoc으로 내용을 확인하고 사용자 작업 폴더의 중간 자료를 선택된 PPT 제작 도구에 전달합니다. 한글 문서 제작은 기존 kordoc 환경을 유지합니다. 도구의 실제 설치와 서버에서의 전체 제작 흐름은 별도 확인이 필요합니다. PPT Master 미선택 시 원본 지침의 선행 로딩을 생략하지만 실제 토큰 절감량은 측정하지 않았습니다.

## 저장소 구성

- `functions/`: 최신 Python 원본
- `function-*.json`: 함수별 최신 배포 파일 1개
- `tests/`, `scripts/`: 동작 검증 및 배포 도구
- `harness/`: 최신 Terminal 하네스와 사용 문서

이전 버전은 Git 기록에서 확인할 수 있습니다. 실제 서버 설치·계정 접근 권한·유료 API 품질은 사용자 환경에서 확인해야 합니다.
