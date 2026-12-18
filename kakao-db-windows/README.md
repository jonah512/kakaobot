# kakao-db-windows — Windows용 카카오톡 PC 로컬 DB 읽기 도구 (읽기 전용)

카카오톡 PC 버전(26.x)의 로컬 대화 DB(`chatLogs_*.edb` 등)를 파이썬으로 읽는 도구입니다.
리눅스(Wine)에서 쓰던 `kakao_db.py`를 **윈도우 네이티브**로 옮긴 버전이며, 명령어(CLI)는 같습니다.

> ⚠️ **이 버전은 실제 Windows에서 아직 실행해 보지 못한 상태로 만들어졌습니다.**
> DB 읽기/파싱/키 저장 로직은 리눅스에서 기존 도구와 결과가 동일함을 확인했지만,
> 윈도우 메모리 읽기(ctypes) 부분은 코드 검토만 거쳤습니다. 문제가 있으면 아래 "문제 해결"을 보세요.

## 동작 원리
1. 카카오톡은 `.edb` 파일마다 **SQLCipher 4** 로 암호화하고, 파일마다 **다른 32바이트 키**를 씁니다.
2. 파일이 열려 있는 동안 카카오톡 프로세스(`KakaoTalk.exe` / `KakaoTalkUI.exe`) 메모리에
   `x'<키 64자리 hex><salt 32자리 hex>'` 문자열이 남아 있습니다 (ASCII/UTF‑16 두 형태 모두 검색).
3. `harvest` 가 그 메모리를 **읽기 전용**으로 훑어서(OpenProcess `PROCESS_QUERY_INFORMATION | PROCESS_VM_READ`),
   salt 가 `.edb` 파일 앞 16바이트와 일치하는 것을 찾아 `%LOCALAPPDATA%\kakao-db\keys.json` 에 저장합니다.
4. 읽을 때는 DB와 `-wal` 파일을 `%LOCALAPPDATA%\kakao-db\work\` 로 **복사**한 뒤 그 복사본만 엽니다.
   원본 파일은 열어서 쓰거나 수정하지 않습니다.

## 설치
1. Windows 10/11, **64비트 Python 3.11 이상** 설치 (python.org, "Add python.exe to PATH" 체크).
   64비트가 아니면 메모리 읽기가 동작하지 않습니다 (`python -c "import struct;print(struct.calcsize('P')*8)"` → 64).
2. 이 폴더에서 PowerShell 또는 cmd 를 열고:

       python -m pip install -r requirements.txt

3. 한글 출력을 위해 (cmd 기준) 한 번 `chcp 65001` 을 실행하거나, Windows Terminal / PowerShell 7 을 쓰세요.
   파일로 저장할 때: `python kakao_db_win.py rooms --json > rooms.json` (UTF‑8로 저장됩니다).
4. **카카오톡 PC 버전을 실행하고 로그인한 상태**에서 사용합니다.

## 사용법
    python kakao_db_win.py harvest                       # 지금 실행 중인 카카오톡에서 키 수집
    python kakao_db_win.py rooms -n 20                   # 최근 방 20개 (K = 전체 메시지 읽기 가능, - = 마지막 메시지만)
    python kakao_db_win.py messages "방이름" --since 2h -n 50     # 이름(일부 가능) 또는 chatId
    python kakao_db_win.py messages 123456789012345 --since "2026-12-02 17:48"
    python kakao_db_win.py search "검색어" [--room 방이름]
    python kakao_db_win.py coverage                      # 키가 있는 방 수
    (rooms / messages / search 에 --json 을 붙이면 JSON 출력)

`--since` 는 `30m`, `2h`, `1d`, `YYYY-MM-DD HH:MM`, epoch 초를 받습니다. 시간 표시는 기본적으로 **이 PC의 현지 시간**이며
`--tz America/Toronto` 처럼 바꿀 수 있습니다.

공통 옵션 (명령 앞/뒤 어디든):

| 옵션 | 기본값 |
|---|---|
| `--data-dir PATH` | `%LOCALAPPDATA%\Kakao\Talk\users\<해시>` 자동 탐지 (`...\chat_data` 폴더를 줘도 됨) |
| `--keys-file PATH` | `%LOCALAPPDATA%\kakao-db\keys.json` |
| `--work-dir PATH` | `%LOCALAPPDATA%\kakao-db\work` |
| `--tz NAME` | 이 PC의 현지 시간대 |
| `--no-harvest` | `rooms/messages/search` 실행 전 자동 키 수집을 끔 |

`rooms`, `messages`, `search` 는 실행 전에 키를 한 번 자동 수집합니다(카카오톡이 꺼져 있으면 그냥 건너뜀).

파이썬에서 직접 쓰기:

    import kakao_db_win as k
    k.configure()                      # 기본 경로 자동 설정
    rows = k.room_rows(); r, ms = k.messages("방이름", since=0, limit=50)

## 백그라운드 키 수집 (harvester)
방을 열거나 새 메시지가 오는 순간에만 그 방의 키가 메모리에 나타나므로, 주기적으로 훑어 두면 커버리지가 늘어납니다.

* **간단히:** `harvester.bat` 더블클릭 (숨김 창으로 `harvest --loop 60` 실행). 새 키는 `%LOCALAPPDATA%\kakao-db\harvester.log` 에 기록. 중복 실행은 자동으로 막힙니다.
* **직접 실행:** `python kakao_db_win.py harvest --loop 60 --log harvester.log` (Ctrl+C 로 종료)
* **작업 스케줄러(로그인 때 자동 시작):** 경로는 본인 환경에 맞게 바꾸세요.

      schtasks /Create /TN "KakaoDB Harvester" /SC ONLOGON /TR "\"C:\Python312\pythonw.exe\" \"C:\kakao-db-windows\kakao_db_win.py\" harvest --loop 60 --log \"%LOCALAPPDATA%\kakao-db\harvester.log\""

  카카오톡을 **관리자 권한으로 실행**하는 경우에만 위 작업도 "가장 높은 권한으로 실행"(`/RL HIGHEST`, 관리자 cmd 에서 생성)이 필요합니다.
  중지: `schtasks /End /TN "KakaoDB Harvester"` 또는 작업 관리자에서 `pythonw.exe` 종료. 삭제: `schtasks /Delete /TN "KakaoDB Harvester" /F`

## 주의 / 한계
* **관리자 권한:** 카카오톡과 **같은 사용자 · 같은 권한 수준**으로 실행하면 보통 관리자 권한 없이 됩니다.
  `OpenProcess ... WinError 5 (액세스 거부)` 가 나오면 카카오톡이 관리자 권한으로 떠 있거나 보안 제품이 막는 것이므로, 관리자 PowerShell 에서 실행해 보세요.
* **백신/EDR 경고:** 다른 프로세스 메모리를 읽는 동작(`ReadProcessMemory`)은 악성코드와 비슷해 보여서 Windows Defender, 백신, 기업용 보안 솔루션이 차단하거나 경고할 수 있습니다.
  본인 PC에서 본인 계정의 데이터를 읽는 용도로만 사용하고, 필요하면 이 폴더를 예외로 등록하세요. 회사 PC·타인 PC에서는 사용하지 마세요.
* **키는 일부 방만:** 키는 카카오톡이 그 방 DB를 연 순간(새 메시지 도착, 방을 직접 열었을 때)에만 메모리에 나타납니다.
  그래서 처음에는 최근 활동한 방만 `K` 이고, 오래 조용한 방은 마지막 메시지만 보입니다. harvester 를 켜 두면 점점 늘어납니다.
  (방 목록·방 이름·마지막 메시지는 시스템 DB 덕분에 모든 방에서 항상 동작합니다.)
* 카카오톡이 실행 중이어야 새 키를 수집할 수 있습니다 (이미 저장된 키로 읽는 것은 꺼져 있어도 됩니다). 파일이 다시 만들어져 salt 가 바뀌면 키를 다시 수집해야 합니다.
* 카카오톡 업데이트로 저장 형식이 바뀌면 `harvest` 가 아무것도 못 찾을 수 있습니다.
* 반응(하트) 등은 해석하지 않습니다.

## 안전 · 보안
* **읽기 전용입니다. 메시지 전송, 반응, 삭제 등은 할 수 없고** DB 에 쓰지도 않습니다. 원본 `.edb` 는 복사만 하고, 복사본만 엽니다.
  (카카오톡이 파일을 잡고 있어 복사가 거부되면 공유 읽기 모드로 다시 시도합니다.)
* 프로세스 접근 권한은 `PROCESS_QUERY_INFORMATION | PROCESS_VM_READ` 뿐입니다 (쓰기/주입 없음).
* `keys.json` 은 **대화 전체를 풀 수 있는 열쇠**입니다. 저장 폴더는 현재 사용자만 읽도록 `icacls` 로 제한을 시도합니다(실패해도 동작은 계속됨).
  파일을 남에게 보내거나 클라우드에 올리지 마세요. 이 패키지에는 키도 대화 내용도 들어 있지 않습니다.
* `work\` 폴더의 복사본은 암호화된 상태 그대로입니다. 다 쓰면 폴더를 지워도 됩니다(다음에 자동 재생성).

## 문제 해결
| 증상 | 확인 |
|---|---|
| `KakaoTalk 사용자 폴더(talkUser.edb)를 찾을 수 없습니다` | `--data-dir` 로 `%LOCALAPPDATA%\Kakao\Talk\users\<해시>` 지정. 폴더가 다른 위치(예: 이동된 프로필)일 수 있음 |
| `KakaoTalk 프로세스를 찾지 못했습니다` | 카카오톡 실행/로그인 확인. 프로세스 이름이 다르면 `harvest --scan-all` (모든 프로세스 스캔, 느림) |
| `OpenProcess ... WinError 5` | 관리자 권한 또는 카카오톡과 같은 권한으로 실행. 보안 제품 예외 확인 |
| `0 new/updated keys` 인데 `-` 방뿐 | 키가 메모리에 없을 수 있음: 카카오톡에서 해당 방을 한 번 열고 다시 `harvest`. 카카오톡이 아직 방을 열지 않았다면 정상 |
| `64비트 Python이 필요합니다` | 64비트 Python 설치 |
| `no such table`/`file is not a database` | 키가 낡았을 수 있음 → `harvest` 다시 실행 |
| 한글이 깨짐 | `chcp 65001`, 또는 `--json > out.json` 으로 파일 저장 |

## 파일
* `kakao_db_win.py` — 본체 (CLI + 라이브러리)
* `requirements.txt` — 의존성
* `harvester.bat` — 백그라운드 키 수집 실행기
* `tests/test_parsing.py` — 합성 데이터 단위 테스트 (`python tests/test_parsing.py`, 가짜 키만 사용)
