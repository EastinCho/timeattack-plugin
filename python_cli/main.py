"""타임어택 세팅 CLI.

입력: 타임어택 누적 CSV + 진행일자
처리: 해당 날짜 작품 필터 → 각 상품 페이지 fetch → og:image/옵션 → Claude로 작품명 요약
출력: Figma 플러그인이 업로드할 JSON (timeattack.json)

사용법:
    python main.py --csv <경로>                           # 대화형: 날짜 선택 → 저장 확인
    python main.py --csv <경로> --date 2025-12-25 --yes   # 자동 (더블클릭용)
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from rich.console import Console
from rich.prompt import Prompt
from rich.table import Table

import ai_gen
from config import COL
from exporter import save_json
from scraper import scrape_product

console = Console()


@dataclass
class ProductResult:
    index: int
    product_uuid: str
    product_url: str
    product_name: str              # 원본 (긴 이름)
    product_name_summary: str      # Claude 요약 (10자 내외)
    origin_price: str
    final_price: str
    discount_rate: str
    image_url: str | None          # 선택된 대표 이미지 (기본은 image_urls[0])
    image_urls: list[str]          # 작품 페이지의 모든 이미지 후보 (플러그인에서 선택)
    default_option: str | None     # PDP 스크래핑한 기본 옵션


@dataclass
class TimeattackData:
    event_date: str
    products: list[ProductResult] = field(default_factory=list)


def _extract_uuid(value: str) -> str:
    m = re.search(r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}", value, re.IGNORECASE)
    return m.group(0) if m else value.strip()


def _extract_product_uuid_from_url(url: str) -> str:
    m = re.search(r"/product/([a-f0-9-]+)", url, re.IGNORECASE)
    return m.group(1) if m else ""


def _read_csv_rows(path: Path) -> list[list[str]]:
    """UTF-8 / EUC-KR (CP949) 자동 감지."""
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp949", "euc-kr"):
        try:
            text = raw.decode(encoding)
            if "가" in text or "가" <= text[:5000] <= "힣" or any(
                "가" <= c <= "힣" for c in text[:5000]
            ):
                return list(csv.reader(text.splitlines()))
        except UnicodeDecodeError:
            continue
    # 마지막 수단
    return list(csv.reader(raw.decode("utf-8", errors="replace").splitlines()))


def load_products_for_date(csv_path: Path, event_date: str) -> TimeattackData:
    """CSV에서 해당 진행일자의 행만 뽑아서 ProductResult 리스트로."""
    rows = _read_csv_rows(csv_path)
    data = TimeattackData(event_date=event_date)

    # 첫 2줄은 리드인/헤더 — 3번째부터 데이터
    for r in rows[2:]:
        def get(col: int) -> str:
            return (r[col] or "").strip() if col < len(r) else ""

        date = get(COL["event_date"])
        if date != event_date:
            continue

        product_uuid = _extract_uuid(get(COL["product_uuid"]))
        url = get(COL["product_url"])
        if not product_uuid and url:
            product_uuid = _extract_product_uuid_from_url(url)

        data.products.append(ProductResult(
            index=len(data.products) + 1,
            product_uuid=product_uuid,
            product_url=url,
            product_name=get(COL["product_name"]),
            product_name_summary="",
            origin_price=get(COL["origin_price"]),
            final_price=get(COL["final_price"]),
            discount_rate=get(COL["discount_rate"]),
            image_url=None,
            image_urls=[],
            default_option=None,
        ))
    return data


def list_available_dates(csv_path: Path) -> list[tuple[str, int]]:
    """CSV의 진행일자 목록 (최신순) + 각 날짜별 작품 수."""
    rows = _read_csv_rows(csv_path)
    counts: dict[str, int] = {}
    for r in rows[2:]:
        date = (r[COL["event_date"]] or "").strip() if COL["event_date"] < len(r) else ""
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            counts[date] = counts.get(date, 0) + 1
    return sorted(counts.items(), key=lambda x: x[0], reverse=True)


async def process_product(p: ProductResult) -> None:
    """각 작품에 대해 스크래핑 + 요약을 병렬로."""
    if p.product_uuid:
        try:
            scraped = await scrape_product(p.product_uuid)
            p.image_url = scraped.og_image_url
            p.image_urls = scraped.image_urls
            p.default_option = scraped.default_option
        except Exception as e:
            console.print(f"[red]작품 {p.index} 스크래핑 실패: {e}[/red]")
    else:
        console.print(f"[yellow]작품 {p.index}: 상품 UUID 없음, 스크래핑 스킵[/yellow]")

    try:
        p.product_name_summary = await ai_gen.summarize_product_name(p.product_name)
    except Exception as e:
        console.print(f"[red]작품 {p.index} 작품명 요약 실패: {e}[/red]")
        p.product_name_summary = p.product_name[:10]


def show_summary(data: TimeattackData) -> None:
    console.print(f"\n[bold]진행일자:[/bold] {data.event_date}  [bold]작품 수:[/bold] {len(data.products)}")
    table = Table(show_header=True, header_style="bold")
    table.add_column("#", justify="right")
    table.add_column("작품명 요약")
    table.add_column("옵션")
    table.add_column("원가")
    table.add_column("할인가")
    table.add_column("이미지")
    for p in data.products:
        img_cell = f"{len(p.image_urls)}장" if p.image_urls else ("✓" if p.image_url else "✗")
        table.add_row(
            str(p.index),
            p.product_name_summary or "-",
            p.default_option or "-",
            p.origin_price or "-",
            p.final_price or "-",
            img_cell,
        )
    console.print(table)


def prompt_event_date(csv_path: Path) -> str | None:
    dates = list_available_dates(csv_path)
    if not dates:
        console.print("[red]CSV에서 유효한 진행일자를 찾지 못했습니다.[/red]")
        return None
    console.print("\n[bold]진행일자 목록 (최근 20개):[/bold]")
    for i, (d, c) in enumerate(dates[:20], start=1):
        console.print(f"  {i:2d}. {d}  [dim]({c}개)[/dim]")
    choice = Prompt.ask("\n번호를 선택하거나 YYYY-MM-DD 직접 입력", default="1")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", choice):
        return choice
    try:
        idx = int(choice) - 1
        if 0 <= idx < len(dates):
            return dates[idx][0]
    except ValueError:
        pass
    console.print("[red]잘못된 입력[/red]")
    return None


async def run(csv_path: Path, event_date: str | None, out_path: Path, skip_prompt: bool = False) -> None:
    console.print(f"[bold green]CSV:[/bold green] {csv_path}")
    if not event_date:
        event_date = prompt_event_date(csv_path)
        if not event_date:
            return
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", event_date):
        console.print(f"[red]진행일자 포맷 오류: {event_date} (YYYY-MM-DD 필요)[/red]")
        return

    data = load_products_for_date(csv_path, event_date)
    if not data.products:
        console.print(f"[red]{event_date}에 해당하는 작품이 없습니다.[/red]")
        return

    console.print(f"[bold green]작품 {len(data.products)}개 처리 시작 (병렬)...[/bold green]")
    await asyncio.gather(*(process_product(p) for p in data.products))

    show_summary(data)

    if not skip_prompt:
        choice = Prompt.ask("\n이대로 저장할까요?", choices=["1", "2"], default="1")
        if choice == "2":
            console.print("[yellow]취소됨[/yellow]")
            return

    save_json({
        "event_date": data.event_date,
        "products": [asdict(p) for p in data.products],
    }, out_path)
    console.print(f"[bold green]저장 완료:[/bold green] {out_path}")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="타임어택 세팅 CLI")
    p.add_argument("--csv", type=Path, required=True, help="입력 CSV 경로")
    p.add_argument("--date", type=str, default=None, help="진행일자 YYYY-MM-DD (생략시 대화형)")
    p.add_argument("-o", "--output", type=Path, default=Path("timeattack.json"), help="출력 JSON 경로")
    p.add_argument("-y", "--yes", action="store_true", help="저장 확인 프롬프트 건너뛰고 자동 저장")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    asyncio.run(run(args.csv, args.date, args.output, skip_prompt=args.yes))


if __name__ == "__main__":
    main()
