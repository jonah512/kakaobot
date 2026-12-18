카카오톡 연결·운영 스크립트 모음 (2026-12-18 정리)

포함하지 않은 것: 로그인 비밀번호 파일(.secret/kakao_pw), DB 복호화 키(.secret/keys.json), 대화 내용 덤프, 로그, 설치 파일.

launcher/kakaotalk
  Wine으로 카카오톡 PC 버전을 실행하는 스크립트 (/home/box/.local/bin/kakaotalk)

kakaotalk-linux/
  INSTALL-NOTES.txt      Wine 설치 방법과 실행 환경
  README-READER.md       화면 읽기 도구 설명
  SAFETY-RULES.txt       카카오톡 조작 시 안전 규칙
  login_watchdog.py/.sh  로그인 상태 확인, 로그아웃 시 재시작·자동 로그인
  kt_lib.sh              공통 함수
  send_text.sh           텍스트 메시지 전송 (창 제목 확인, 입력 재확인, DB 중복·전송 확인)
  list_rooms.sh, read_room.sh, dump_rows.sh, strip.sh, brief.py, recent.py, xshot.py
                         채팅 목록·대화 읽기, 화면 캡처 보조 도구
  heart_verses.py/.sh    성경 구절 메시지 처리 도구 (현재 반응은 하지 않음)
  korean-fonts.reg       한글 폰트 설정
  notes/                 파일 첨부 방법
  state/hourly_check.py  시간별 확인 보조

kakao-db/
  kakao_db.py            카카오톡 로컬 DB 읽기 전용 도구 (rooms, messages, search)
  harvester.sh           DB 키 수집 반복 실행
  README.md

kakao-db-windows/
  Windows용 DB 읽기 도구와 테스트
