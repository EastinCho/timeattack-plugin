# 타임어택 Python CLI

타임어택 누적 CSV에서 특정 진행일자의 작품들을 뽑아 **이미지 URL / 옵션 / 작품명 요약**이 포함된 JSON 파일을 만들어줍니다. Figma 플러그인은 이 JSON을 그대로 업로드해서 카드 자동 채움에 사용합니다.

## 한 번 설정 (처음만)

```bash
cd /Users/jeonginjo/Desktop/AI_tool/timeattack_plugin/python_cli
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

`.env` 파일 생성:
```
ANTHROPIC_API_KEY=sk-ant-api03-...
```

## 사용 방법

### 1. 더블클릭 (추천)
`타임어택_JSON_생성.command`를 더블클릭 → CSV 선택 창 → 진행일자 번호 선택 → 자동으로 `timeattack.json` 생성.

### 2. 터미널에서 직접
```bash
source .venv/bin/activate
python main.py --csv "/path/to/타임어택.csv"
# → 대화형으로 진행일자 선택

python main.py --csv "..." --date 2025-12-25 --yes
# → 날짜 지정 + 자동 저장
```

## 출력 JSON 구조

```json
{
  "event_date": "2025-12-25",
  "products": [
    {
      "index": 1,
      "product_uuid": "...",
      "product_url": "https://www.idus.com/v2/product/...",
      "product_name": "원본 긴 상품명 ...",
      "product_name_summary": "참기름",
      "origin_price": "12,000",
      "final_price": "6,656",
      "discount_rate": "45%",
      "image_url": "https://image.idus.com/...",
      "default_option": "500g"
    }
  ]
}
```
