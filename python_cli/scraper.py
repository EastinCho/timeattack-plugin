"""아이디어스 작품 페이지에서 대표 이미지 + 기본 옵션 추출.

파머스마켓 CLI의 scraper.py를 타임어택용으로 단순화:
- 작가 아바타 스크래핑 제거 (타임어택 템플릿엔 작가 정보 없음)
- scrape_product만 유지
"""
from __future__ import annotations

import html as html_lib
import json
import re
from dataclasses import dataclass

import httpx

from config import HTTP_HEADERS, PRODUCT_URL


@dataclass
class ScrapedProduct:
    uuid: str
    og_image_url: str | None
    default_option: str | None
    image_urls: list[str]  # 작품 페이지에 등록된 모든 이미지 (ppImages, 첫 항목이 대표)


def _extract_og_meta(html: str, property_name: str) -> str | None:
    pattern = (
        rf'<meta[^>]+property=["\']{re.escape(property_name)}["\'][^>]+content=["\']([^"\']+)["\']'
    )
    m = re.search(pattern, html, re.IGNORECASE)
    if m:
        return html_lib.unescape(m.group(1))
    alt = (
        rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']{re.escape(property_name)}["\']'
    )
    m = re.search(alt, html, re.IGNORECASE)
    return html_lib.unescape(m.group(1)) if m else None


def _normalize_image_url(url: str) -> str:
    if url.startswith("//"):
        url = "https:" + url
    # 리사이즈 접미사 제거 (_512.jpg → .jpg)
    url = re.sub(r"_\d+(\.(jpe?g|png|webp))$", r"\1", url, flags=re.IGNORECASE)
    return url


_OPTION_QTY_PATTERN = re.compile(
    r"\d+(?:\.\d+)?\s*(?:kg|g|mg|ml|mL|cc|L|l|개입|개|입|장|병|포|팩|박스|세트|매|인분|통|팩입|컵|병입|알|봉|구)",
    re.IGNORECASE,
)


def _shorten_option(name: str) -> str:
    """옵션명을 배너용으로 짧게: 무게/개수 숫자+단위가 있으면 그것만, 없으면 원본 trim."""
    name = name.strip()
    m = _OPTION_QTY_PATTERN.search(name)
    if m:
        return m.group(0).replace(" ", "")
    return name


_SKIP_GROUP_KEYWORDS = ("쇼핑백", "포장", "리본", "박스", "케이스", "추가구성", "추가 구성")


def _extract_default_option(html: str) -> str | None:
    """Nuxt __NUXT_DATA__에서 기본 옵션명 추출.

    구조: 페이지 상단 dict에 pOption1/pOption2/... 가 있고, 각 그룹은
    `{poTitle, poItems, poPriceItems}` 형태. priceItem에 `optionName`/`optionPrice`.
    추가금 0원(없으면 최저가)을 기본으로 잡고, 쇼핑백/포장 같은 부가 그룹은 스킵.
    """
    m = re.search(r'__NUXT_DATA__"[^>]*>(\[.*?\])</script>', html, re.DOTALL)
    if not m:
        return None
    try:
        pool = json.loads(m.group(1))
    except json.JSONDecodeError:
        return None

    def resolve(idx: object) -> object:
        if isinstance(idx, int) and 0 <= idx < len(pool):
            return pool[idx]
        return idx

    for v in pool:
        if not isinstance(v, dict):
            continue
        option_keys = sorted(
            (k for k in v.keys() if re.fullmatch(r"pOption\d+", k)),
            key=lambda k: int(k[len("pOption"):]),
        )
        if not option_keys:
            continue
        # 첫 번째로 "수량/단위" 패턴이 매칭되는 그룹의 기본 옵션만 반환.
        # 텍스트형 옵션(색상/타입 등)은 노이즈가 많아 사용자가 직접 채우게 둠.
        for key in option_keys:
            group = resolve(v[key])
            if not isinstance(group, dict):
                continue
            title = resolve(group.get("poTitle")) or ""
            if isinstance(title, str) and any(kw in title for kw in _SKIP_GROUP_KEYWORDS):
                continue
            price_items = resolve(group.get("poPriceItems"))
            if not isinstance(price_items, list) or not price_items:
                continue
            candidates: list[tuple[str, int]] = []
            for pi_ref in price_items:
                pi = resolve(pi_ref)
                if not isinstance(pi, dict):
                    continue
                name = resolve(pi.get("optionName"))
                price = resolve(pi.get("optionPrice"))
                if isinstance(name, str) and isinstance(price, (int, float)):
                    candidates.append((name.strip(), int(price)))
            if not candidates:
                continue
            zeros = [n for n, p in candidates if p == 0]
            raw = zeros[0] if zeros else min(candidates, key=lambda x: x[1])[0]
            qty = _OPTION_QTY_PATTERN.search(raw)
            if qty:
                return qty.group(0).replace(" ", "")
        return None
    return None


def _extract_image_urls(html: str) -> list[str]:
    """Nuxt __NUXT_DATA__ payload에서 작품 페이지에 등록된 모든 이미지 URL 추출.

    구조: pImages.ppImages = [{ppiOrigin: {picPath: <URL>}, ppiThumb: ...}, ...]
    첫 항목이 대표 이미지(ppMainimage)와 동일.
    """
    m = re.search(r'__NUXT_DATA__"[^>]*>(\[.*?\])</script>', html, re.DOTALL)
    if not m:
        return []
    try:
        pool = json.loads(m.group(1))
    except json.JSONDecodeError:
        return []

    def resolve(idx: object) -> object:
        if isinstance(idx, int) and 0 <= idx < len(pool):
            return pool[idx]
        return idx

    for v in pool:
        if not (isinstance(v, dict) and "ppImages" in v):
            continue
        pp_images = resolve(v["ppImages"])
        if not isinstance(pp_images, list):
            continue
        urls: list[str] = []
        seen: set[str] = set()
        for item_ref in pp_images:
            item = resolve(item_ref)
            if not isinstance(item, dict):
                continue
            origin = resolve(item.get("ppiOrigin"))
            if not isinstance(origin, dict):
                continue
            pic_path = resolve(origin.get("picPath"))
            if isinstance(pic_path, str) and pic_path.startswith("http") and pic_path not in seen:
                seen.add(pic_path)
                urls.append(_normalize_image_url(pic_path))
        if urls:
            return urls
    return []


async def scrape_product(uuid: str) -> ScrapedProduct:
    url = PRODUCT_URL.format(uuid=uuid)
    async with httpx.AsyncClient(follow_redirects=True, timeout=15.0, headers=HTTP_HEADERS) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        html = resp.text

    og_image = _extract_og_meta(html, "og:image")
    default_option = _extract_default_option(html)
    image_urls = _extract_image_urls(html)

    # og:image가 image_urls에 없으면 맨 앞에 추가 (스크래핑 실패 케이스 대비)
    og_image_norm = _normalize_image_url(og_image) if og_image else None
    if og_image_norm and og_image_norm not in image_urls:
        image_urls = [og_image_norm] + image_urls

    return ScrapedProduct(
        uuid=uuid,
        og_image_url=og_image_norm,
        default_option=default_option,
        image_urls=image_urls,
    )
