# 타임어택 이미지 생성기

타임어택 CSV에서 진행일자의 작품들을 골라 Figma 템플릿에 자동 주입해주는 플러그인이에요.

## 사용 흐름

### A. JSON 만들기 (CLI)
1. **`타임어택_JSON_생성.command` 더블클릭** (최초 1회 설정은 [python_cli/README.md](python_cli/README.md) 참고)
2. CSV 선택 → 진행일자 번호 선택 → 자동으로 og:image / 옵션 / 작품명 요약 채움 → `python_cli/timeattack.json` 생성

### B. Figma에서 주입 (플러그인)
1. **JSON 업로드** — `timeattack.json` 드롭
2. **이벤트 날짜 자동 채움** (JSON의 `event_date`). 수정 가능
3. **작품 오버뷰 확인** → "작품 상세" 탭으로 이동
4. **카드 확인/수정** — 모든 필드가 JSON에서 자동 채워짐. 필요시 수정 / ↻ Claude 재요약 / d+ 뱃지 on·off
5. **"섹션 새로 생성하기"** → 템플릿 복제 + 주입
6. 수정만 하고 싶으면 Figma에서 기존 섹션 선택 후 **"내용만 다시 적용"**

입력값은 자동 저장돼요 (플러그인 닫았다 열어도 그대로).

## Figma 쪽 준비

### 섹션 / 프레임 이름

- Figma 파일 어딘가에 이름이 정확히 **`템플릿`** 인 SECTION을 만들어주세요.
- 그 섹션 안에 **`템플릿(5)`** 프레임과 **`템플릿(6)`** 프레임을 각각 넣어두세요.
  플러그인이 작품 수에 따라 해당 이름의 프레임을 복제합니다.

### 노드 이름 규칙

복제될 템플릿 프레임 안에 다음 이름의 **레이어**가 있어야 해요 (`N`은 1부터 작품 수까지):

| 이름 | 용도 | 타입 |
|---|---|---|
| `02-product-0N` | 작품별 컨테이너 (0 패딩, `01`~`06`) — 뱃지 탐색의 기준 | FRAME |
| `product-image-N` | 작품 이미지 | FRAME / RECTANGLE / GROUP (안에 fillable 레이어) |
| `product-name-N` | 작품명 (전체 덮어쓰기) | TEXT |
| `product-option-N` | 옵션 (별도 텍스트 박스, 전체 덮어쓰기) | TEXT |
| `product-origin-price-N` | 원가 (숫자 치환 + 자동 취소선) | TEXT |
| `product-discount-rate-N` | 할인율 숫자 (주변 `~N%` 같은 템플릿 문자 보존) | TEXT |
| `product-final-price-N` | 최종 할인가 | TEXT |
| `membership_badge` | d+ 혜택가 뱃지 (각 `02-product-0N` 안에 하나씩) — 체크박스로 `visible` on/off | FRAME / GROUP |
| `deposit-notice` | 적립금 안내 (텍스트 안 `M/D(요일)` 패턴만 치환) | TEXT |
| `coupon-notice` | 쿠폰 안내 (텍스트 안 `M/D(요일)` 패턴만 치환) | TEXT |

`deposit-notice` / `coupon-notice`는 플러그인이 입력받은 **이벤트 날짜**로 치환해요. 템플릿 텍스트에 이미 `12/25(금)` 같은 예시가 들어있어야 패턴이 잡힙니다. 같은 텍스트 안에 여러 번 나와도 모두 치환돼요. 시간·선착순 같은 고정 문구는 건드리지 않아요.

숫자 필드(`origin-price`, `discount-rate`, `final-price`)는 **기존 텍스트의 마지막 숫자 덩어리만 교체**해요. 그래서 `~81%` 나 `45%할인가` 같은 주변 글자는 유지됩니다. 숫자 없는 빈 템플릿이면 그냥 새 값으로 덮어써요.

원가 노드는 가격 부분에 자동으로 **취소선**이 적용돼요.

## 파일 구조

- `ui.html` — 플러그인 UI (CSV 업로드/필터/카드/상태저장)
- `code.ts` / `code.js` — Figma API 측. ES2017 async/await 그대로 사용 가능해서 타입만 떼면 `code.ts`와 `code.js`가 거의 같음.
- `manifest.json` — 플러그인 메타
- `package.json` / `tsconfig.json` — TS 빌드용 (환경 문제로 npm 빌드 불가 시 `code.js`만 수동 유지)

## 빌드

정상 환경이면:
```
npm install
npx tsc -w
```

빌드 환경 문제 시 `code.js`를 수동 편집. `code.ts`와 동기화 유지 필수.
