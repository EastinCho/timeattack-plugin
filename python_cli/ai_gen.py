"""작품명 요약 (타임어택용) — Claude / OpenAI 둘 다 지원.

10자 내외 "수식어 + 객관적 이름" 포맷.

키 선택: .env 에 ANTHROPIC_API_KEY(클로드) 또는 OPENAI_API_KEY(오픈AI) 중
**하나만** 채우면 그 제공자를 자동으로 사용합니다. 둘 다 채우면 에러.
"""
from __future__ import annotations

import os
import re

from dotenv import load_dotenv

from config import CLAUDE_MODEL, OPENAI_MODEL

load_dotenv()


def _clean_key(name: str) -> str:
    """환경변수 앞뒤 공백 제거 후 정규화. 비어있으면 빈 문자열."""
    raw = os.getenv(name, "")
    cleaned = raw.strip()
    if cleaned != raw:
        os.environ[name] = cleaned
    return cleaned


def _detect_provider() -> str:
    """.env 키를 보고 'claude' 또는 'openai'를 결정.

    - 둘 중 하나만 채워져 있으면 그걸 사용.
    - 둘 다 채워져 있으면 어느 걸 쓸지 모호하므로 에러 (하나만 남기도록 안내).
    - AI_PROVIDER=claude / openai 로 명시하면 그걸 우선 사용.
    - 아무 키도 없으면 에러.
    """
    claude_key = _clean_key("ANTHROPIC_API_KEY")
    openai_key = _clean_key("OPENAI_API_KEY")

    forced = os.getenv("AI_PROVIDER", "").strip().lower()
    if forced in ("openai", "gpt", "chatgpt"):
        if not openai_key:
            raise SystemExit("AI_PROVIDER=openai 인데 .env 에 OPENAI_API_KEY 가 없습니다.")
        return "openai"
    if forced in ("claude", "anthropic"):
        if not claude_key:
            raise SystemExit("AI_PROVIDER=claude 인데 .env 에 ANTHROPIC_API_KEY 가 없습니다.")
        return "claude"

    if claude_key and openai_key:
        raise SystemExit(
            "API 키가 두 개 다 입력돼 있습니다 (ANTHROPIC_API_KEY, OPENAI_API_KEY).\n"
            "→ .env 에서 사용할 키 하나만 남기고 다른 한 줄은 지우거나 비워주세요.\n"
            "  (또는 AI_PROVIDER=claude / openai 로 명시해도 됩니다.)"
        )
    if openai_key:
        return "openai"
    if claude_key:
        return "claude"
    raise SystemExit(
        ".env 에 API 키가 없습니다. ANTHROPIC_API_KEY(클로드) 또는 "
        "OPENAI_API_KEY(오픈AI) 중 하나를 채워주세요."
    )


def _strip_prefix(text: str) -> str:
    t = text.strip()
    if t.startswith("요약:"):
        t = t[3:].strip()
    if t.startswith("→"):
        t = t[1:].strip()
    t = t.strip('"\'')
    return t


def _strip_char_count_annotation(text: str) -> str:
    """`우리콩 청국장 (7자)` 같은 글자수 주석 제거."""
    return re.sub(r"\s*\(\d+\s*자[^)]*\)\s*$", "", text).rstrip()


SYSTEM_PROMPT = (
    "당신은 idus 타임어택 배너 카피라이터입니다. 작품명은 공백 포함 10자 이내. "
    "공식: '수식어 + 객관적 이름', 즉 객관적 수식어 1개를 반드시 살려서 두 단어로 만듭니다 "
    "(예: 저온압착 참기름, 미니 참송이버섯, 이천쌀 도자샌드, 우리콩 청국장, 유기농 햅쌀). "
    "살리는 수식어 = 제조방식·형태·크기·원료·종류 특징 등 객관적 정보 (저온압착, 미니, 유기농, 우리콩, 이천쌀). "
    "제거 대상 = 이모지, 브랜드명, 용량, 수량, 괄호 내용, 홍보문구(베스트/산지직송/명품 등), 주관·과장 수식어(고소한/깔끔한 등), 서술적 설명. "
    "출력에 '(○자)' 같은 글자수 표기 절대 포함 금지. 다른 말 없이 요약문 한 줄만 출력."
)


def _user_prompt(raw_name: str) -> str:
    return (
        "**반드시 공백 포함 10자 이내. 공식: [객관적 수식어 1개] + [객관적 이름]. 수식어를 떼지 말고 살릴 것.**\n\n"
        "**변환 예시 (→ 뒤가 정답)**:\n"
        "🔥베스트🔥고소한 저온압착 참기름 350ml → 저온압착 참기름\n"
        "하루한쌈 다이어트유러피안 명품채소 알뜰박스 → 유러피안 채소\n"
        "🌾청정지역 2025햅쌀 유기농 누릉지향나는 쌀 → 유기농 햅쌀\n"
        "산지직송 미니 참송이버섯 (500g / 1kg) → 미니 참송이버섯\n"
        "우리콩으로 깔끔하게 띄운 전통방식제조 청국장👨‍🌾 → 우리콩 청국장\n"
        "이천쌀로 만든 달콤 쌉싸름한 도자 샌드 → 이천쌀 도자샌드\n\n"
        "**절대 금지**: 수식어 떼고 이름만 남기기, 서술적 설명, 10자 초과, 글자수 표기\n\n"
        f"작품명: {raw_name}\n"
        "요약 (공백 포함 10자 이내, 객관적 수식어 1개 + 객관적 이름):"
    )


# ── 제공자별 1회 호출 ──────────────────────────────────────────────

async def _call_claude(messages: list[dict]) -> str:
    from anthropic import AsyncAnthropic

    client = AsyncAnthropic()
    resp = await client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=60,
        temperature=0.3,
        system=SYSTEM_PROMPT,
        messages=messages,
    )
    return resp.content[0].text if resp.content else ""


async def _call_openai(messages: list[dict]) -> str:
    from openai import AsyncOpenAI

    client = AsyncOpenAI()
    # OpenAI 는 system 을 messages 안에 넣어야 함. Claude 와 메시지 히스토리 호환되게 변환.
    oa_messages = [{"role": "system", "content": SYSTEM_PROMPT}] + messages
    resp = await client.chat.completions.create(
        model=OPENAI_MODEL,
        max_tokens=60,
        temperature=0.3,
        messages=oa_messages,
    )
    return resp.choices[0].message.content or ""


async def _call(provider: str, messages: list[dict]) -> str:
    if provider == "openai":
        return await _call_openai(messages)
    return await _call_claude(messages)


async def summarize_product_name(raw: str, max_retry: int = 3) -> str:
    """작품명 요약. 10자 넘으면 피드백과 함께 재시도 (최대 3회). 실패시 마지막 출력 trim."""
    if not raw or not raw.strip():
        return ""

    provider = _detect_provider()

    last_out = ""
    messages: list[dict] = [
        {"role": "user", "content": _user_prompt(raw)}
    ]

    for _ in range(max_retry):
        text = await _call(provider, messages)
        out = _strip_char_count_annotation(_strip_prefix(text))
        # 한 줄만
        out = out.split("\n")[0].strip()
        last_out = out
        if len(out) <= 10:
            return out
        # 재시도 피드백
        messages.append({"role": "assistant", "content": text})
        messages.append({
            "role": "user",
            "content": f"이전 출력 '{out}'는 {len(out)}자로 10자를 초과했습니다. 반드시 10자 이내로 다시 요약하세요. 글자수 표기 금지.",
        })

    # 여전히 초과 — 어절 경계에서 자르기
    words = last_out.split()
    trimmed = ""
    for w in words:
        nxt = (trimmed + " " + w).strip() if trimmed else w
        if len(nxt) <= 10:
            trimmed = nxt
        else:
            break
    return trimmed or last_out[:10]
