# 링맥 수집기 (ringmac-collector)

링맥(RingMac) 서버의 기기 최신값을 5분(기본)마다 읽어 Table API(`ringmac_devices`, `ringmac_history`, `ringmac_sync`)에 저장하는 **수집 전용 공개 저장소**입니다.

- 공개 저장소는 GitHub Actions 사용 시간이 **무료**입니다(비공개 저장소는 분 단위 요금).
- 사이트(화면)·알림톡·일일 요약은 이 저장소에 없습니다. 기존 비공개 저장소에 그대로 있습니다.

## ⚠️ 공개 저장소이므로 지켜야 할 것

1. **코드·설정·README 어디에도 비밀값을 적지 않습니다.** Table API 주소는 반드시 **Secrets** 에만 넣습니다.
2. Actions **로그도 공개**입니다. 이 저장소의 스크립트는 로그에 Table API 주소·측정값을 찍지 않고, 기기 ID 는 `ta***b580` 처럼 가려서 출력합니다. 스크립트를 고칠 때 `print` 에 값을 추가하지 마세요.
3. 이 저장소에 데이터 파일(JSON·CSV 등)을 올리지 마세요. 데이터는 Table API 쪽에만 있습니다.
4. 워크플로는 `permissions: contents: read` 만 씁니다(keepalive 는 `actions: write`).

## 파일 구성

```
ringmac-collector/
├─ README.md                      ← 이 문서
├─ scripts/sync_ringmac.py        ← 수집 스크립트(로그 비식별 버전)
└─ .github/workflows/
   ├─ sync-ringmac.yml            ← 수집(수동 + 3시간마다 예약, 5분 간격 반복)
   └─ keepalive.yml               ← 격주 활성화 호출(60일 비활성 방지 시도)
```

새 저장소의 **맨 위(루트)** 에 `scripts/`, `.github/` 폴더와 `README.md` 가 오도록 올리세요(`ringmac-collector/` 폴더 자체를 한 단계 더 만들지 않습니다).

## 설정 순서

### 1. 저장소 만들기
- GitHub → New repository → 이름 `collector`(예) → **Public** → README·.gitignore·license 모두 없이 생성.
- 위 파일 4개(README 포함)를 업로드.

### 2. Secrets 등록 (Settings → Secrets and variables → Actions → **Secrets**)
| 이름 | 값 | 필수 |
|---|---|---|
| `AURAP_TABLE_API_BASE` | 기존 비공개 저장소에 넣은 값과 **똑같이** | 필수 |
| `RINGMAC_API_BASE` | 링맥 서버 주소(기본값은 dev 서버) | 선택 |
| `RINGMAC_API_VERSION` | 예: `v3` | 선택 |

> 기존 비공개 저장소의 Secret 값은 화면에서 다시 볼 수 없습니다. 원래 값을 보관해 둔 곳에서 복사해 넣으세요.

### 3. 시험 실행 (저장 없음)
Actions → **링맥 기기 최신값 수집** → Run workflow → `dry_run = true`(기본), `run_minutes = 0`.
로그에서 확인할 것:
- `기기 N대(게이트웨이 M)` 가 나오는지(현재 30대 안팎)
- `신규 0 / 갱신 … / 비활성 0` — **비활성이 0이 아니면 멈추고** 알려 주세요(업스트림 목록과 DB가 어긋났다는 뜻).
- 로그에 Table API 주소나 측정값(심박 등)이 **보이지 않는지**

### 4. 1회 실제 저장
같은 화면에서 `dry_run = false`, `run_minutes = 0`. 사이트 링맥 화면의 "마지막 수집"이 '방금'으로 바뀌는지 확인합니다.

### 5. 기존 비공개 저장소의 자동 수집 끄기 (중요)
**두 곳이 동시에 수집하면 같은 측정이 이력에 두 번 쌓일 수 있습니다.**
- 기존 비공개 저장소 → Settings → Variables 의 `RINGMAC_AUTO` 를 삭제하거나 `false` 로.
- Actions 에서 이미 도는 `링맥 기기 최신값 수집` 실행이 있으면 **Cancel**.
- 그 다음 이 저장소를 켭니다.

### 6. 자동 수집 켜기
이 저장소 Settings → Secrets and variables → Actions → **Variables** → New variable:
- `RINGMAC_AUTO` = `true`
- (선택) `RINGMAC_INTERVAL_SEC` = `600` → 10분 간격(없으면 300초 = 5분)
- (선택) `RINGMAC_HISTORY_METRICS` = `none` → 측정 이력 끔

예약은 3시간마다 시작해 약 345분을 반복하고, 앞 실행이 끝나면 다음 실행이 이어받습니다(대기 중이던 오래된 예약이 '취소됨'으로 보이는 것은 정상).

## 운영 메모

- **60일 규칙**: 공개 저장소는 60일간 저장소 활동이 없으면 예약 실행이 자동으로 꺼집니다. `keepalive.yml` 이 격주로 활성화 API 를 호출하지만 **60일 타이머를 실제로 초기화한다는 보장은 없습니다.** Actions 탭에서 워크플로가 `disabled` 로 보이면 **Enable workflow** 를 누르거나, 아무 파일을 한 번 수정해 커밋하세요. 사이트 링맥 화면에 "마지막 수집이 …이에요. 수집이 멈췄을 수 있어요" 안내가 뜨면 이 저장소의 Actions 를 확인하세요.
- **5분 간격의 한계**: 링맥은 '최신값'만 주므로, 5분 사이에 여러 번 측정된 값은 마지막 것만 이력에 남습니다(1분 간격보다 이력이 듬성듬성해집니다).
- **GitHub 예약 지연**: 예약 실행은 시작이 수 분~수십 분 늦을 수 있습니다. 앞 실행과 겹치게 시작되어 이어받는 구조라 대부분 문제없지만, 간혹 공백이 생길 수 있습니다.
- **일일 요약·정리**(`summarize-ringmac`, `cleanup-ringmac`)는 비공개 저장소에 그대로 둡니다(하루 1~2분 수준이라 무료 한도 안).
- 수집이 쓰는 필드는 원본과 같고 `company_id`·`room_label`·`memo` 는 건드리지 않습니다(관리자 화면의 '링맥 관리'에서 지정).
- 이 저장소의 `sync_ringmac.py` 는 비공개 저장소 `scripts/sync_ringmac.py` 와 **로그 출력·기본 간격(300초)·연속 실패 허용 횟수만 다릅니다.** 수집 규칙을 바꿀 때는 두 파일을 함께 맞추세요.
