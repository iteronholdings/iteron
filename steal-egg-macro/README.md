# 로블록스 「계란을 훔치다」 사냥 매크로

LD플레이어와 크롬 바로가기(또는 PC 로블록스) 둘 다 쓸 수 있는 자동 사냥 매크로입니다.

| 요구사항 | 구현 |
|---|---|
| 1. LD플레이어 + 크롬 바로가기 둘 다 | `profiles/ldplayer.toml`(ADB, 창이 뒤에 있어도 동작) / `profiles/chrome.toml`(PC 창 입력). **동시에 실행할 수 있음** |
| 2·3. 무기 9개, 1,3,4,5,6,7,8,9,0 번갈아 누르기 | `combat.slots` — 바꾸고 → 클릭 → 바꾸고 → 클릭 (같은 번호는 연속으로 누르지 않아서 무기가 해제되지 않음) |
| 4. 움직이며 몬스터 잡기 | 화면에서 몬스터를 찾아 그쪽으로 이동하면서 공격. 안 보이면 순찰 경로를 돌면서 공격 |
| 5. 2시간마다 재화 교환 | `[exchange]` — 시각을 파일에 저장해서 껐다 켜도 2시간 주기가 이어짐 |
| 6. 드래곤 나타나면 잡기(가능하면) | `[dragon]` — 몇 초마다 확인, 발견하면 좌우로 피하며 공격. 시간 초과·사망 시 포기 |
| 7. 일반 필드 몬스터 3~4종 | `[[monsters]]` 블록 4개(monster1~3 + golem). 우선순위·제한시간을 몬스터별로 |
| 8. 파란 하트 골렘은 피통이 큼 | 골렘만 `max_fight_seconds = 90`(일반 15초) + 우선순위 높게 |

> ⚠️ **먼저 알아두세요**
> - 저는 이 게임 화면을 직접 볼 수 없어서, **몬스터 그림·버튼 위치는 직접 찍어서 넣어야** 합니다(아래 3단계, 10분 정도).
>   그 전에도 "순찰 + 무기 스왑 공격"은 바로 동작합니다.
> - 매크로 사용은 게임/로블록스 규칙 위반으로 제재받을 수 있습니다. 본인 책임으로 사용하세요.

---

## 1. 설치 (윈도우)

1. [Python 3.11 이상](https://www.python.org/downloads/) 설치 — 설치 화면 아래 **"Add python.exe to PATH" 체크**
2. 이 폴더(`steal-egg-macro`)를 PC에 받기
3. `install.bat` 더블클릭 (OpenCV, numpy, mss 설치)

## 2. 게임 쪽 준비

### 크롬 바로가기 / PC 로블록스
- 게임 창 제목에 `Roblox` 가 들어가면 자동으로 찾습니다. 제목이 다르면 `chrome.toml` 의 `window_title` 을 바꾸세요.
- **게임 창이 맨 앞에 있어야** 입력이 들어갑니다(로블록스 특성). 창 크기는 실행 중에 바꾸지 마세요.
- 무기를 핫바 1,3,4,5,6,7,8,9,0 칸에 넣어 두세요(2번 칸은 무기 아님).

### LD플레이어
1. LD플레이어 **설정 → 기타 설정 → ADB 디버깅 → "로컬 연결 열기"**
2. **설정 → 고급 설정 → 해상도 태블릿 1920×1080 (또는 1600×900)** 권장
   - 로블록스 모바일은 화면이 작으면 핫바 칸을 적게(3칸 등) 보여줍니다. **9칸이 다 보이는지 꼭 확인**하세요.
3. `ldplayer.toml` 의 `adb_path` 를 LD플레이어 설치 폴더의 `adb.exe` 로 맞추기 (기본값 `C:\LDPlayer\LDPlayer9\adb.exe`)
4. LD플레이어를 여러 개 띄운다면 두 번째부터 `serial = "emulator-5556"`, `monkey_port = 1081` 처럼 바꾼 프로필을 하나 더 만드세요.

## 3. 설정 도우미(calibrate)로 그림·좌표 넣기

게임을 켜고 사냥터에 선 다음 `calibrate_chrome.bat` (또는 `calibrate_ldplayer.bat`) 실행 → 게임 화면이 캡처된 창이 뜹니다.

| 키 | 하는 일 |
|---|---|
| 마우스 왼쪽 클릭 | 그 위치의 `pos = [x, y]` 와 색(HSV)을 콘솔에 출력 → 설정 파일에 복사 |
| `t` | 드래그로 영역 선택 → Enter → 파일 이름 입력 → `templates/<프로필>/` 에 저장 |
| `d` | 지금 화면에서 몬스터/드래곤/버튼 인식 테스트 (점수 출력, 화면에 초록 상자) |
| `r` | 게임 화면 다시 캡처 |
| `s` | 지금 화면 저장 |
| `q` | 종료 |

**순서**
1. 몬스터 3~4종: 몬스터 **머리 위 이름표/체력바**를 `t` 로 잘라 `monster1`, `monster2`, `monster3`, `golem` 으로 저장
   (몸통은 각도마다 달라서 잘 안 잡혀요. 이름이 다르면 `[[monsters]]` 의 `name`/`templates` 도 같이 바꾸세요)
2. 드래곤: 드래곤 이름표나 "드래곤 등장" 알림을 잘라 `dragon` 으로 저장 (드래곤이 나왔을 때 `r` 로 캡처)
3. 교환 버튼: 교환 창 여는 버튼 → `exchange_open`, 교환 버튼 → `exchange_confirm`, 닫기 버튼 → `close_button`
   교환 방법이 다르면(NPC 에게 걸어가기 등) `[[exchange.steps]]` 를 바꾸세요 (`move`, `hold`, `key`, `click` 등 사용 가능 — `macro/steps.py` 맨 위 설명 참고)
4. `d` 로 인식 테스트 → **O 가 나와야 할 게 X 면 `threshold` 를 '최고점수'보다 조금 낮게**, 엉뚱한 게 잡히면 높게
5. LD플레이어는 핫바 9칸, 조이스틱 위치를 클릭해서 `[backend.hotbar_taps]`, `joystick` 에 넣기
6. 내 캐릭터 위치를 클릭해서 `character_pos` 에 넣기

## 4. 실행

- `run_chrome.bat` → **F8** 시작/일시정지, **F9** 종료
- `run_ldplayer.bat` → **F6** 시작/일시정지, **F7** 종료
- **둘 다 동시에**: 두 bat 을 모두 실행. LD플레이어는 ADB 라서 창이 뒤에 있어도 되고, 크롬/PC 로블록스 창만 맨 앞에 두면 됩니다.
- 로그는 콘솔과 `logs/<프로필>.log` 에 남고, 1분마다 처치 수/교환 횟수 통계가 출력됩니다.

## 5. 자주 조정하는 값

| 설정 | 언제 |
|---|---|
| `combat.switch_delay` / `click_delay` | 공격이 씹히면 늘리고, 더 빠르게 하려면 줄이기 |
| `movement.patrol` | 필드 밖으로 나가거나 벽에 걸리면 경로/시간 조정 |
| `movement.near_distance` | 너무 멀리서 때리면 줄이기, 몬스터에 너무 붙으면 늘리기 |
| `monsters.priority` | 숫자 클수록 먼저. 골렘을 나중에 잡으려면 0 |
| `monsters.max_fight_seconds` | 이 시간 못 잡으면 잠시 무시 (골렘 90초) |
| `dragon.max_fight_seconds` | 드래곤을 몇 초까지 시도할지 |
| `exchange.interval_minutes` | 교환 주기(기본 120분) |

## 6. 문제 해결

| 증상 | 해결 |
|---|---|
| `창을 못 찾았습니다` | 게임을 먼저 켜기. 창 제목 확인 후 `window_title` 수정 |
| 키가 안 먹힘 (PC) | 게임 창을 클릭해서 맨 앞으로. 로블록스를 관리자 권한으로 켰다면 bat 도 관리자 권한으로 실행 |
| `adb 를 찾을 수 없습니다` | `adb_path` 를 LD플레이어 폴더의 `adb.exe` 로 |
| `monkey 서버에 연결하지 못했습니다` | `input_driver = "input"` 으로 바꾸기 (느려짐) 또는 LD플레이어 재시작 |
| 몬스터를 못 찾음 | calibrate `d` 로 점수 확인 → `threshold` 낮추기, 템플릿을 여러 장(`["a1.png","a2.png"]`) |
| 인식이 느림 | `vision.scale` 을 0.4 로, `match_scales` 를 `[1.0]` 으로 |
| 설정 오류 메시지 | 메시지에 몇 번째 줄/어떤 이름이 틀렸는지 나옵니다(오타 확인) |

---

## 7. 코드 구조 공부하기

```
steal-egg-macro/
├─ profiles/            설정 파일(TOML). 게임에 맞춰 고치는 곳은 여기뿐
├─ templates/           인식용 그림(calibrate 로 만듦)
├─ macro/
│  ├─ __main__.py       시작점: 설정 읽기 → 컨트롤러 연결 → Bot 실행
│  ├─ config.py         TOML → dataclass 변환 + 오타/값 검사
│  ├─ bot.py            ★ 두뇌(상태 머신): 교환 → 드래곤 → 사냥 순서로 판단
│  ├─ combat.py         무기 스왑 공격
│  ├─ navigation.py     방향 계산, 순찰, 타겟 고르기
│  ├─ vision.py         템플릿 매칭/색 찾기 (OpenCV)
│  ├─ steps.py          교환 같은 '행동 순서' 실행기
│  ├─ scheduler.py      2시간 타이머(파일 저장)
│  ├─ hotkeys.py        F8/F9 감지
│  ├─ keys.py           키 이름 → 코드 변환표
│  ├─ winapi.py         윈도우 API (ctypes 로 SendInput 등 직접 호출)
│  ├─ calibrate.py      설정 도우미
│  └─ controllers/
│     ├─ base.py        컨트롤러 공통 틀(추상 클래스)
│     ├─ window.py      PC 창: 키보드/마우스 + 화면 캡처
│     └─ adb.py         LD플레이어: ADB 터치 + 화면 캡처
└─ tests/               가짜 게임으로 로직 검사 (pytest)
```

읽는 순서 추천: `__main__.py` → `bot.py` 의 `tick()` → `combat.py` → `vision.py` → `controllers/`

(부가설명 : 핵심 아이디어 4가지)
- **추상 클래스와 다형성** — `controllers/base.py` 의 `Controller` 틀을 PC용/LD플레이어용이 각자 구현합니다. `bot.py` 는 어느 쪽인지 몰라도 `ctrl.click()`, `ctrl.screenshot()` 만 부르면 돼서, 새 플랫폼을 추가해도 사냥 로직은 그대로예요.
- **상태 머신** — `bot.py` 는 매 틱마다 "교환할 때? → 드래곤 있나? → 몬스터 있나?" 를 순서대로 확인하고 상태(사냥/드래곤/교환)를 바꿉니다.
- **데이터 주도 설계** — 게임 버튼 위치·교환 순서를 코드가 아닌 설정 파일에 둡니다. 게임이 업데이트돼도 설정만 고치면 됩니다.
- **의존성 주입 + 가짜 객체 테스트** — `Bot` 은 시계(`clock`)와 `sleep` 을 바깥에서 받습니다. 테스트에선 가짜 시계를 넣어서 "2시간 뒤 교환" 같은 상황을 0.01초 만에 확인해요.

테스트 실행(개발용):

```bash
pip install -r requirements-dev.txt
```

```bash
python -m pytest
```
