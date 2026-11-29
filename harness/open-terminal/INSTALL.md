# Open Terminal 하네스 1.3.0 설치 / Responses 1.7.8 이전

이 패키지는 Open Terminal에 설치합니다. Windows/WSL 또는 OpenWebUI 컨테이너에만 파일을 두면 Terminal 도구에서 읽을 수 없습니다. 함수 JSON과 하네스를 둘 다 적용해야 합니다.

## ztd-charts 추가 (1.3.0, Windows Docker)

이미 하네스에 연결된 함수는 재배포 없이 새 catalog를 읽습니다. 1절의 v1.3.0 패키지를 받고 3절처럼 기존 core bind source만 변경하세요. site와 사용자 홈 볼륨은 유지합니다. 패키지에는 AGENTS/catalog/차트 스킬이 들어 있으며 npm 패키지는 포함되지 않습니다.

현재 컨테이너 이름이 `open-terminal`일 때 Windows PowerShell에서 먼저 확인합니다:

```powershell
docker exec open-terminal node --version
docker exec open-terminal npm --version
docker exec open-terminal sh -lc 'command -v ztd-charts || true'
```

Node >=18.17 및 npm이 필요합니다. 기존 ztd-charts 설치가 있다면 버전을 확인한 뒤 변경합니다. 신규 설치는 다음과 같습니다. 일반 채팅 사용자 대신 관리자가 실행합니다.

```powershell
docker exec -u root open-terminal npm install -g ztd-charts-cli@0.13.1
docker exec open-terminal ztd-charts --help
```

이 설치는 현재 컨테이너에 적용되며 컨테이너를 재생성하면 사라질 수 있습니다. 영구 적용하려면 기존 Compose의 Open Terminal 서비스 환경 변수 `OPEN_TERMINAL_NPM_PACKAGES`에 `ztd-charts-cli@0.13.1`을 추가하세요. 기존 값이 있으면 공백으로 이어 붙여 보존합니다. 이 환경 변수를 지원하는 Open Terminal Docker 이미지에서만 적용됩니다. 지원하지 않는 커스텀 이미지에는 기존 Dockerfile의 root 설치 단계에 `RUN npm install -g ztd-charts-cli@0.13.1`을 추가하고 기존 실행 사용자로 복원하세요. 이미지·볼륨·사용자 설정을 알지 못한 채 새 Compose로 덮어쓰지 않습니다.

### Docker run을 사용하는 Windows CMD 구성

기존 `OPEN_TERMINAL_NPM_PACKAGES="kordoc@latest"`에 차트 CLI만 추가합니다. 아래는 CMD용이며 `^` 뒤에 공백을 넣지 않습니다. API 키는 기존 연결에 설정한 실제 값으로 바꾸고 채팅/공개 저장소에 저장하지 않습니다.

```bat
docker run -d ^
  --name open-terminal ^
  --network owui-net ^
  --restart unless-stopped ^
  --memory 4g ^
  --cpus 2 ^
  -v open-terminal-data:/home ^
  -e OPEN_TERMINAL_MULTI_USER=true ^
  -e OPEN_TERMINAL_API_KEY=기존_API_KEY_입력 ^
  -e OPEN_TERMINAL_PACKAGES="fontconfig fonts-noto-cjk fonts-noto-cjk-extra fonts-nanum fonts-nanum-extra fonts-liberation2 fonts-crosextra-carlito fonts-crosextra-caladea fonts-noto-color-emoji" ^
  -e OPEN_TERMINAL_NPM_PACKAGES="kordoc@latest ztd-charts-cli@0.13.1" ^
  ghcr.io/open-webui/open-terminal:latest
```

이 설정은 컨테이너 시작 시 지정 패키지를 설치합니다. 0.13.1은 재현 가능한 고정 버전이며 차트 CLI도 매번 최신판으로 받으려는 경우에만 `ztd-charts-cli@latest`로 바꿉니다. 환경 변수 추가는 기존 컨테이너의 단순 `docker restart`로 적용되지 않으며 재생성이 필요합니다. 위 명령은 기존 컨테이너가 같은 이름으로 실행 중이면 이름 충돌로 실패합니다. 진행 중 작업을 마치고 기존 실제 옵션을 보존하여 운영 업데이트 절차로 재생성하세요. `open-terminal-data` 볼륨을 삭제하지 않습니다.

위 사용자가 제공한 기본 실행 구성에는 core/site 마운트가 없습니다. AGENTS.md가 실제 어디서 로드되는지 확인하여 기존 하네스 경로를 보존하세요. 3절의 `/opt/openwebui-harness` 설치 방식을 쓰는 경우에는 이미지 이름 앞에 해당 core/site `--mount` 옵션도 추가해야 하며, 패키지 자동 설치만으로 AGENTS/catalog가 배포되지는 않습니다.

core 마운트와 환경 변수를 수정한 뒤 실제 Compose 서비스 이름으로 `docker compose config --quiet`와 `docker compose up -d --no-deps <서비스명>`을 실행합니다. 컨테이너 이름과 서비스 이름은 다를 수 있습니다. 직접 설치만 했다면 이 단계에서 패키지가 사라지지 않도록 영구 설정을 먼저 반영합니다.

설치 검증은 **사용자 대화 Terminal**에서 수행합니다. 실제 core/site 경로를 사용하고 site가 없으면 옵션을 생략합니다:

```text
python3 /opt/openwebui-harness/scripts/doctor.py
python3 /opt/openwebui-harness/scripts/harness.py validate --site-root /opt/openwebui-site
python3 /opt/openwebui-harness/scripts/harness.py catalog --site-root /opt/openwebui-site
python3 /opt/openwebui-harness/scripts/harness.py workspace
```

doctor에 `ztd-charts` 경로가 있고 catalog에 활성 `ztd-charts` entrypoint가 있어야 합니다. workspace가 반환한 작업 폴더로 이동하여 아래를 실행합니다. 예제 수치는 설치 점검용입니다.

```bash
ztd-charts example donut --out donut.json --locale ko
ztd-charts validate donut.json --locale ko
ztd-charts render donut.json --out donut.png --locale ko
ztd-charts render donut.json --out donut.html --interactive --locale ko
```

PNG와 HTML을 `display_file`로 전달하고 실제 다운로드·한글 표시를 확인합니다. HTML의 툴팁/애니메이션은 해당 OpenWebUI 미리보기에서 별도로 확인합니다. 지원하지 않으면 PNG와 HTML 다운로드를 제공합니다. 새 대화에서 실제 데이터로 차트 스킬 읽기 → 검증 → 생성 → 파일 전달까지 시험하세요. 하네스 모드가 꺼져 있으면 AGENTS/catalog 자동 안내도 활성화되지 않으므로 아래 5절 설정을 확인합니다.

서버 적용 상태는 별도입니다. GitHub 패키지를 게시하거나 로컬 CLI를 검증한 것만으로 Windows 컨테이너 설치가 완료되지는 않습니다.

## 기존 학교 GPT에 생기부 스킬 적용하기

기존 버전에서 제공한 im-not-ai의 일부 윤문 규칙을 각색한 `student-record-writing`을 추가합니다. 전체 원본 플러그인이나 탐지 엔진 설치가 아닙니다. 학교 GPT가 이미 이 하네스와 연결된 경우 함수 JSON을 다시 가져오지 않아도 catalog에서 새 스킬을 발견할 수 있습니다.

1. 아래 1절로 **새 v1.3.0 폴더**에 패키지를 내려받고 해시를 확인합니다. 이전 core 폴더와 학교 site 폴더는 유지합니다.
2. 기존 Compose의 core bind source만 `C:/OpenWebUI/harness/v1.3.0/openwebui-harness`로 변경합니다(WSL은 `/mnt/c/...`). 기존 site, 홈 볼륨, 사용자·네트워크 설정은 유지합니다. 3절처럼 설정을 검증하고 실제 Open Terminal 서비스만 재생성합니다.
3. 기존 Responses 함수에서 `ENABLE_TERMINAL_HARNESS=True`, `TERMINAL_HARNESS_ROOT=/opt/openwebui-harness`, `TERMINAL_HARNESS_ENTRYPOINT=AGENTS.md`를 확인합니다. 학교 site를 이미 연결했다면 `TERMINAL_HARNESS_SITE_ROOT`의 기존 값을 유지합니다.
4. 학교 GPT의 **사용자 대화 Terminal**에서 아래 명령을 실행합니다. site 경로는 실제 설정으로 맞추며 site를 사용하지 않으면 옵션을 생략합니다.

```text
python3 /opt/openwebui-harness/scripts/harness.py validate --site-root /opt/openwebui-site
python3 /opt/openwebui-harness/scripts/harness.py catalog --site-root /opt/openwebui-site
```

catalog의 활성 skills에 `student-record-writing`과 읽을 수 있는 entrypoint가 있어야 합니다. site에서 같은 id를 비활성화하거나 override했다면 학교 설정이 우선합니다. 목록 확인만으로 모델이 지침을 따르는지 검증한 것은 아닙니다.

새 대화에서 다음처럼 시험합니다(가상 관찰 메모):

> Terminal 하네스의 student-record-writing 스킬을 읽고 다음 메모로 세특 초안을 작성해 줘. 모둠 실험에서 측정값을 3회 비교하고 결과 표를 작성함. 사실을 추가하지 않고 '~함' 문체를 유지하며 반복 표현을 다듬어 줘.

확인 기준: 실제 SKILL.md 읽기 → 3회 비교·결과 표 작성 보존 → 원문에 없는 리더십·성취 추가 없음 → 교사 관찰 문체 유지. 기존 초안 윤문, 근거가 부족한 평가, 여러 학생 자료 분리도 실제 모델로 확인합니다. 이 패키지는 학년도별 기재요령을 내장하지 않습니다. 학교 지침은 기존 site에서 관리하세요.

자동 선택이 되지 않는 다른 함수/모델은 관리 지침에 “생기부·세특 작성 또는 윤문 시 Terminal의 공통 AGENTS.md와 catalog를 읽고 student-record-writing을 사용한다”를 연결하고 실제 읽기까지 확인해야 합니다. 생기부 요청마다 원본 저장소를 클론하거나 install.sh를 실행할 필요는 없습니다.

GitHub 게시만으로 학교 서버가 업데이트되지는 않습니다. 설치 실패 시 기존 core bind source로 복원하고 해당 Terminal 서비스만 다시 올립니다.

## 1. Windows 서버에 패키지 받기

서버 Windows PowerShell에서 실행합니다. 같은 버전이 이미 설치된 경우 기존 폴더를 덮어쓰지 말고 먼저 내용을 확인하세요.

```powershell
$harnessInstall = 'C:\OpenWebUI\harness\v1.3.0'
New-Item -ItemType Directory -Path $harnessInstall -Force | Out-Null
Invoke-WebRequest 'https://raw.githubusercontent.com/goni5252-commits/open-webui-functions/main/harness/open-terminal-harness-v1.3.0.zip' -OutFile "$harnessInstall\package.zip"
Invoke-WebRequest 'https://raw.githubusercontent.com/goni5252-commits/open-webui-functions/main/harness/open-terminal-harness-v1.3.0.zip.sha256' -OutFile "$harnessInstall\package.zip.sha256"
$expectedHash = ((Get-Content "$harnessInstall\package.zip.sha256") -split '\s+')[0]
if ((Get-FileHash "$harnessInstall\package.zip" -Algorithm SHA256).Hash -ne $expectedHash) { throw '하네스 SHA-256 불일치' }
Expand-Archive -LiteralPath "$harnessInstall\package.zip" -DestinationPath $harnessInstall
```

## 2. 학교 전용 site 폴더 준비

공통 패키지와 별도로 두어 패키지를 업데이트해도 기존 학교 지침·양식은 보존합니다. 아래는 Windows PowerShell입니다. 기존 site가 있으면 덮어쓰지 않습니다.

```powershell
$siteDirectory = 'C:\OpenWebUI\site'
if (Test-Path $siteDirectory) { throw '기존 site가 있습니다. 초기화하지 말고 기존 구조를 확인하세요.' }
New-Item -ItemType Directory -Path "$siteDirectory\skills", "$siteDirectory\templates" | Out-Null
Copy-Item "$harnessInstall\openwebui-harness\examples\site-catalog.json" "$siteDirectory\catalog.json"
Copy-Item "$harnessInstall\openwebui-harness\SITE-AGENTS.example.md" "$siteDirectory\AGENTS.md"
```

이 상태는 빈 학교 설정입니다. 실제 가정통신문/신구대조표 양식은 포함되지 않았습니다. 기존 파일은 [MIGRATION.md](MIGRATION.md)에 따라 검토 후 추가합니다.

## 3. 기존 Open Terminal에 읽기 전용 마운트 추가

기존 Compose의 **Open Terminal 서비스** 아래 `volumes`에 항목 하나를 추가합니다. 기존 이미지, 환경 변수, 사용자 데이터 볼륨, 포트, 네트워크는 보존합니다. 아래 `open-terminal`은 예시 서비스 이름입니다.

```yaml
services:
  open-terminal:
    volumes:
      # 기존 volumes 항목도 여기에 유지
      - type: bind
        source: C:/OpenWebUI/harness/v1.3.0/openwebui-harness
        target: /opt/openwebui-harness
        read_only: true
      - type: bind
        source: C:/OpenWebUI/site
        target: /opt/openwebui-site
        read_only: true
```

Windows PowerShell에서 Docker Desktop Compose를 실행할 때의 source 예시입니다. WSL 쉘에서 Compose를 실행한다면 source를 각각 `/mnt/c/OpenWebUI/harness/v1.3.0/openwebui-harness`, `/mnt/c/OpenWebUI/site`로 사용합니다.

Compose 파일이 있는 폴더에서:

```text
docker compose config --quiet
docker compose up -d --no-deps open-terminal
```

Terminal 컨테이너가 재생성되므로 진행 중인 Terminal 작업을 먼저 마칩니다. `down -v`는 사용하지 않습니다. Docker run으로 운영한다면 기존 실행 옵션과 영구 볼륨을 유지하여 동일한 읽기 전용 bind mount를 추가해야 합니다. 실행 설정을 모르는 상태에서 기존 컨테이너를 삭제하지 마세요.

컨테이너 이름을 실제 이름으로 바꿔 확인합니다:

```text
docker exec open-terminal cat /opt/openwebui-harness/AGENTS.md
docker exec open-terminal python3 /opt/openwebui-harness/scripts/doctor.py
```

이 경로는 공통 읽기 전용 자산입니다. 다중 사용자 Terminal에서도 각 사용자는 결과를 자신의 작업 폴더에 저장합니다. 하네스는 사용자 격리 기능 자체를 추가하지 않습니다.

## 4. 필요한 패키지 확인

doctor 결과에서 Python의 `python_pptx=true`, `npx` 경로, 한글 글꼴을 확인하세요. 기본 빌더에는 python-pptx가 필요하고 getdesign 다운로드에는 Node/npm/npx가 필요합니다. 렌더링 검수에는 LibreOffice와 이미지 도구가 추가로 필요합니다.

이미 설치돼 있으면 추가 설치하지 않습니다. 누락된 패키지는 사용 중인 이미지에 맞춰 Dockerfile에 반영하세요. Debian/Ubuntu 기반이며 기존 이미지의 실행 사용자가 `user`인 경우 예시는 다음과 같습니다(다른 이미지에서는 사용자/패키지 관리자를 맞춰야 합니다).

```dockerfile
ARG BASE_IMAGE
FROM ${BASE_IMAGE}
USER root
RUN python3 -m pip install --no-cache-dir python-pptx==1.0.2
RUN apt-get update && apt-get install -y --no-install-recommends fontconfig fonts-noto-cjk fonts-nanum && rm -rf /var/lib/apt/lists/*
USER user
```

위 예시는 Node/npm을 설치하지 않습니다. 기존 이미지의 doctor에서 npx가 없다면 Node가 포함된 기존 기본 이미지 또는 조직의 Node 설치 방식을 사용하세요. 패키지 자동 설치를 제작 지침에 넣지 않았습니다.

## 5. 함수와 전체 사용자 연결

OpenAI Responses는 `function-openai_responses.json`, Gemini는 1.28.0 이상의 `function-google_gemini.json`을 OpenWebUI 함수에 가져옵니다. 기존 Valve/API 설정을 확인하고 사용하는 함수 각각에 다음을 설정합니다. 아래 `/opt` 경로는 이 문서의 bind mount 설치 기준이며 `/home` 영구 볼륨 등에 설치했다면 실제 경로로 바꿉니다.

- `DOCUMENT_WORKFLOW_MODE=harness`: 기본 `simple` 모드에서는 하네스 자동 안내를 하지 않습니다.
- `ENABLE_TERMINAL_HARNESS=True`: 전체 기능 연결 활성화. 이전 ENABLE_PRESENTATION_DESIGN 값은 최초 로드 시 새 설정으로 이전됩니다. 새 설정이 명시돼 있으면 새 값이 우선합니다.
- `TERMINAL_HARNESS_ROOT=/opt/openwebui-harness`
- `TERMINAL_HARNESS_ENTRYPOINT=AGENTS.md`
- `TERMINAL_HARNESS_SITE_ROOT=/opt/openwebui-site`
- `COMPACT_STATUS_UPDATES=True`: 짧은 진행 표시. False이면 상세 도구 상태를 표시하되 created/in_progress 중복은 제거됩니다.

`COMPACT_STATUS_UPDATES`와 이전 설정 마이그레이션은 OpenAI Responses 전용입니다. 학교 site가 없으면 `TERMINAL_HARNESS_SITE_ROOT`는 비워 둡니다. Gemini에는 Open Terminal과 native 도구 호출을 활성화합니다. Gemini는 별도 `get_terminal_harness` 도구 없이 기존 Terminal에서 AGENTS/catalog를 읽을 명령을 안내하고, 관련 활성 스킬만 읽도록 합니다. OCR·이미지 생성·백그라운드·검색 전용 호출에는 하네스 안내를 추가하지 않습니다.

Open Terminal 연결을 선택하고 새 요청으로 시험합니다. 기존 대화에 이미 저장된 중복 상태는 지우지 않습니다. 별도 PPT 스킬이 강제 템플릿을 지정한다면 그 설정도 사용자의 디자인 요청과 충돌하지 않도록 조정하세요.

> getdesign.md의 Claude 스타일로 인공지능 활용 연수 PPT 5장을 만들어줘. 먼저 설치된 Terminal 하네스를 읽고, 편집 가능한 PPTX를 파일 카드로 반환해줘.

성공 기준: get_terminal_harness → AGENTS/catalog/관련 SKILL 읽기 → DESIGN.md 다운로드/읽기 → 테마·슬라이드 생성 → 검증 → display_file 카드 → 실제 다운로드. get_terminal_harness의 location_only는 설치 확인 성공을 의미하지 않습니다.

## 6. 전체 사용자 적용 확인

- 관리자 Open Terminal 연결의 사용자/그룹 권한과 사용할 OpenAI Responses 모델의 접근 권한을 대상 사용자에게 부여합니다. 개인 Direct 연결만 설정된 경우 서버 전체에 자동 적용되지 않습니다.
- 사용자별 실행 계정/홈이 있는지 실제 두 계정으로 workspace 명령을 실행하여 확인합니다. 같은 OS 계정으로 실행되면 개인별 경계가 생기지 않습니다. 기존 `/home` 영구 볼륨을 다른 빈 볼륨으로 바꾸지 마세요.
- 공유 컨테이너의 OPEN_TERMINAL_MULTI_USER 모드는 작업 폴더 분리용이며 강한 사용자 간 보안 경계가 아닙니다. 사용자 간 보안 격리가 필요한 배포는 사용자별 컨테이너 등의 운영 구성이 필요합니다. 각각 같은 core/site 읽기 전용 자산을 연결할 수 있습니다.
- 현재 함수의 권한/도구 연결은 OpenWebUI가 제공하는 범위로만 동작합니다. catalog 등록은 도구 접근 권한을 새로 부여하지 않습니다.

각 사용자 대화의 Terminal에서:

```text
python3 /opt/openwebui-harness/scripts/harness.py catalog --site-root /opt/openwebui-site
python3 /opt/openwebui-harness/scripts/harness.py workspace
```

두 사용자는 같은 스킬 목록을 받고 서로 다른 execution_user/home 아래 작업 경로를 받아야 합니다. 공통 원본은 쓰기가 불가해야 하고, 각 사용자 결과 다운로드는 자기 대화에서 확인해야 합니다. 관리자의 docker exec 기본 계정만 시험해서 사용자 분리를 검증했다고 판단하지 않습니다.

Open Terminal 공식 연결/격리 설명: https://github.com/open-webui/open-terminal#system-level-connection-multi-user

## 업데이트 / 되돌리기

새 core 버전은 별도 버전 폴더에 풀고 core bind source만 변경합니다. site 폴더는 유지합니다. 이전 폴더는 보존합니다. 1.7.7으로 되돌리려면 이전 JSON을 다시 가져옵니다. 하네스 볼륨은 남겨도 되며 사용자 작업 파일에는 영향을 주지 않습니다.

원본: https://github.com/goni5252-commits/open-webui-functions/tree/main/harness/open-terminal
getdesign 공식 CLI 예시: https://getdesign.md/vercel/design-md
