# 한국 수도요금 계산기 (Water Bill KR) v2.0.0b1

Home Assistant 커스텀 통합 개발 초안. 구미시 공식 요율표를 첫 지역으로 지원하며,
다른 지역은 별도 공급자(provider)를 추가할 수 있는 구조다. 현재 v2.0.0b1은 이전 1.x 프로젝트의 미검증 프리뷰로 Home Assistant 2026.12를 대상으로 하며 실기기 동작 검증은 아직 진행 전이다.

<!-- ha-marketplace:exclude-start -->
## 1. Marketplace 설치

[![Open in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=newbie-0707&repository=ha-water-bill&category=integration)

- Home Assistant 2026.12 이상에서 **설정 → Marketplace → 링크에서 추가**로 저장소를 추가한다.
- 저장소 URL: https://github.com/newbie-0707/ha-water-bill
- 이 브랜치는 아직 배포 전 프리뷰입니다. 최신 정식 릴리스와는 별개이며, 검증 후 릴리스해야 Marketplace에서 새 버전을 설치할 수 있습니다.
- 설치 전 백업을 준비하고 별도 테스트 인스턴스에서 먼저 확인한다.

### 수동 설치 (선택 사항)


1. HA의 백업을 준비한다. 압축 속 `custom_components/water_bill` 폴더 전체를
   HA의 `/config/custom_components/water_bill`에 복사한다.
2. Home Assistant를 재시작한 후 **설정 → 기기 및 서비스 → 통합 구성 요소 추가**에서
   **한국 수도요금 계산기**를 선택한다.
<!-- ha-marketplace:exclude-end -->

### 통합 설정

**설정 → 기기 및 서비스 → 통합 구성 요소 추가**에서 **한국 수도요금 계산기**를 추가한다.

3. 지역은 경상북도 구미시, 센서는 검침 기간 사용량 센서(예: `sensor.example_monthly_water`)를 고른다.
   사용량은 m³ 또는 L 단위여야 한다. 전기간 누적 계량기 값이 아니라
   기존 Utility Meter 등에서 월별/검침 주기별로 재설정한 값을 사용한다.
4. 업종, 구경, 하수도 요금 포함 여부 및 기본요금을 고지서대로 선택한다.
   기본요금 직접 입력 -1은 표의 구경별 요금 사용, 0 이상은 직접 입력 금액이다.
   아파트 관리비 합산/분배 방식이면 실제 고지서의 세대별 비용에 맞춰야 한다.
5. 물이용부담금(원/m³) -1은 공식 자동 요율(구미 170원/m³), 0은 면제/미부과를 확인한 경우, 양수는 고지서와 맞추기 위한 직접 입력이다. 미지원·미확인 지역은 소계만 제공한다.
6. 설정 변경은 통합 구성 요소의 설정(Options)으로 진행한다. 지역/원본 센서를
   바꾸려면 새로운 통합 항목을 추가한다. 기존 수도 센서나 자동화는 변경하지 않는다.

### 이전 1.x 설치에서 전환

기존 도메인 `water_bill`과 합계 센서의 고유 ID는 유지합니다. 알려진 구미시 설정을
버전 2로 옮기되, 기존 원본 센서의 검침 기간과 수동/스크래핑 요금값을 신뢰하지 않습니다.
이전 데이터는 설정 내부의 legacy_config로 보존합니다. 요금 센서는 설정에서 월 단위
검침 센서·업종·기본요금·하수도·물이용부담금을 다시 확인하기 전까지 unavailable입니다.
알 수 없는 기존 공급사/구경은 자동 전환하지 않습니다. 이전의 격월 설정은 자동 환산하지
않고 월별 Utility Meter 센서를 선택해야 합니다. 이 전환은 실제 HA에서 아직 검증 전입니다.

## 2. 산출 센서

| 센서 표시명 | 동작 |
|---|---|
| 상수도 사용요금 | 구간별 누진 |
| 하수도 사용요금 | 구간별 누진 또는 미포함 |
| 기본요금 | 구경별 표 또는 직접 입력 |
| 물이용부담금 | 사용량 × 공식 수집 또는 직접 입력 단가 |
| 수도요금 소계 | 상수도 + 하수도 + 기본요금 (물이용부담금 제외) |
| 현재 예상 수도요금 | 소계 + 물이용부담금, 미확인 시 unavailable |
| 검침 종료 예상 수도요금 | last_reset/next_reset 속성으로 선형 외삽, 최소 24시간 경과 필요 |
| 직전 사용량 환산 요금 | last_period 값에 **현재** 요율 적용. 실제 전월 고지금액이 아님 |
| 수도요금표 상태 | verified / stale 등, 출처·적용일·최근 조회·요율 정보 |

금액 단위 KRW. 소수점 사용량을 그대로 계산한 후 원 단위 반올림한 **예상** 금액이다.
실제 요금은 고지서 검침량의 정수 절사, 단수 처리, 공동주택 분할, 감면, 과거 고지분 날짜,
별도 부과 항목 등으로 달라질 수 있다. 현 버전은 복합 업종/계약 공업용/가구분할을 지원하지 않는다.
월간 사용량이 바뀌면 새 값을 계산하고, 미확인/미지원 단위는 0으로 치환하지 않는다.

## 3. 구미 공식 요율 확인

출처: https://www.gumi.go.kr/water/page.do?mid=25
2026-12-28에 공개 HTML을 직접 내려받아 세 표를 파싱하였다.
해당 페이지에 게시된 최근 적용열: 상수도 및 기본요금 2021년 11월 고지분,
하수도 2020년 11월 고지분. 조례의 별표 및 실제 청구 내역과의 별도 대조는 필요하다.

| 가정용 구간 (m³) | 상수도 (원/m³) | 하수도 (원/m³) |
|---|---:|---:|
| 최초 20 | 510 | 380 |
| 다음 10 | 710 | 480 |
| 이후 | 1190 | 1060 |

13 mm 기본요금 1,520원(예시). 가상의 검침 사용량 6.5m³를 예로 들면
상수도 3,315원 + 하수도 2,470원 + 기본 1,520원 = **7,305원 소계**.
[구미시 공식 요금조회 납부 요율표](https://waterpay.gumi.go.kr/waterpay/ncoe/info/guide.do?guideId=calculationStandardTable&tab=1)의 물이용부담금 170원/m³를 포함하면 1,105원 추가, **8,410원 예상 합계**다. 실제 세대별 기본요금·면제 등은 별도 확인한다.

## 4. 스크래핑 및 확장

```
custom_components/water_bill/
├── manifest.json / __init__.py / config_flow.py
├── const.py / sensor.py
├── model.py                    # Decimal 기반 계산, 데이터 검증
├── coordinator.py              # HTTPS 조회, 하루 주기, 마지막 정상 요율 저장
├── providers/
│   ├── base.py                 # 지역 어댑터 계약
│   ├── gumi.py                 # 구미 공식 HTML 표 파서
│   └── __init__.py             # 지원 지역 레지스트리
├── tariffs/
│   └── kr_gyeongbuk_gumi.json   # 오프라인 기본 요율표
├── strings.json
└── translations/ko.json
tests/                          # 공식 공개 표 fixture, 회귀 테스트
tools/parse_tariff.py            # 오프라인 파서 개발 검증
```

- 설치 및 하루마다 고정된 공공기관 HTTPS 주소만 조회. 사용량이나 계정정보를 전송하지 않음.
- 표 머리글, 행/열 개수, 적용 월, 연속 구간, 단가 범위, 구경 집합을 검증.
- 현재 날짜 이내의 최신 적용 열 선택. 향후 적용분은 그 달까지 적용하지 않음.
- 파싱 실패/시간 초과/기존 적용일보다 이전인 데이터/적용일 없이 가격이 바뀐 경우는
  새 요율을 반영하지 않고 이전 정상 요율 또는 내장 요율로 유지하고 상태를 stale로 표시.
  공식 정정으로 동일 적용일 값이 바뀌면 새 내장 요율을 검증·배포하는 절차가 필요하다.
- 새로운 적용일을 가진 정상 형식의 표는 자동 저장·반영. 요금 변경 시의 고지분·검침일
  세부 조정과 고지액 대조가 필요하므로 금액을 예상치로 취급한다.
- 다른 지역: 새 공식 URL 및 지역 ID를 가진 어댑터를 추가하고 `parse(document, today)`가
  지역별 구간/정액요금과 적용일을 포함한 `Tariff`를 반환하도록 작성한다. 해당 지역의
  공식 표를 fixture로 확보하고 내장 JSON을 생성해 레지스트리에 등록한다.
  표 형태가 크게 다른 API/PDF 사이트는 해당 지역 어댑터와 수집 방식 확장이 필요하다.
  기존 계산기와 HA 센서는 그대로 재사용한다.
- 구미시 물이용부담금은 별도 공식 페이지의 지정된 제목에서 수집한다. 적용일이 명시되지 않아 변경 감지 시 기존 정상 단가를 유지하고 수동 검토가 필요하다. 세대별 분배 및 고지서 방식은 후속 확장 항목.
- Marketplace 사용자 지정 저장소 형식으로 구성했다. 정식 catalog 등록 및 HA 런타임 검증은 별도로 진행해야 한다.

## 5. 테스트

```sh
python -m unittest discover -s tests -v
python -m compileall -q custom_components tests
python tools/parse_tariff.py kr_gyeongbuk_gumi tests/gumi_tables.html --levy-html tests/gumi_levy.html --as-of 2026-12-28
```

공식 원본 HTML 파싱과 내장 JSON 일치 확인, 계산·경계값·장애/변경 데이터 거절
23개 회귀 테스트 통과. Python 3.12 환경에서 검증했다.
Home Assistant 런타임은 이 검증 환경에 없었으므로 UI 설정 흐름, 실제 엔티티 생성,
재시작·캐시 복원은 아직 실기기/테스트 HA에서 검증하지 않았다.

권장 검증: 테스트 HA에서 검침 센서 6.5m³ → 소계 7,305원 및 부담금 포함 합계 8,410원(가정용·13mm·하수도 포함),
센서 unavailable → 요금 unavailable, 검침 리셋 → 사용료 0 및 기본료 유지,
인터넷 차단 → 마지막 정상 표 유지와 stale 표시, 다시 연결 → verified 확인.
