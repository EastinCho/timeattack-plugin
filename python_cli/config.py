"""타임어택 CLI 상수."""
from __future__ import annotations

IDUS_BASE = "https://www.idus.com"
PRODUCT_URL = IDUS_BASE + "/v2/product/{uuid}"

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
}

CLAUDE_MODEL = "claude-sonnet-4-6"
OPENAI_MODEL = "gpt-4o"

# 타임어택 CSV 열 매핑 (0-index).
# 파일 첫 줄 = 리드인, 둘째 줄 = 헤더, 셋째 줄부터 데이터.
COL = {
    "event_date": 1,     # B: 진행일자 (YYYY-MM-DD)
    "product_url": 2,    # C: 상품 URL
    "product_uuid": 3,   # D: 상품 UUID
    "product_name": 4,   # E: 상품명 (원본, 긴 이름)
    "origin_price": 5,   # F: 정상가
    # G(할인가)는 사용 안 함
    "final_price": 7,    # H: d+ 최대할인가
    "discount_rate": 8,  # I: d+ 최대할인율
}
