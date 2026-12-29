"""
tools_web.py — Web search, URL fetch, ArXiv.

Engine priority for web_search():
  1. Tavily      (if TAVILY_API_KEY set) — AI-oriented search
  2. DuckDuckGo  (fallback, with retry + jitter)
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import random
from datetime import datetime, timezone
from urllib.parse import urlparse

import aiohttp
from bs4 import BeautifulSoup

from config import TAVILY_API_KEY

logger = logging.getLogger(__name__)


def datetime_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


_TAVILY_READY = bool(TAVILY_API_KEY)
if _TAVILY_READY:
    logger.info("[web] Tavily ready (key=%.8s…)", TAVILY_API_KEY)
else:
    logger.info("[web] Tavily not configured (TAVILY_API_KEY) — will use DuckDuckGo")

_last_tavily_result: dict = {
    "ok": None,
    "detail": "",
    "at": None,
}


def get_search_engine_status() -> dict:
    return {
        "tavily_configured": _TAVILY_READY,
        "tavily_api_key_set": bool(TAVILY_API_KEY),
        **_last_tavily_result,
    }


# ── Tool declarations ─────────────────────────────────────────────────────
WEB_TOOL_DECLS = [
    {
        "name": "web_search",
        "description": (
            "Search the internet for current information, news, facts, "
            "prices, or any topic that may have changed recently. "
            "Uses the best available search engine automatically."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": "Search query",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "fetch_url",
        "description": (
            "Fetch and extract readable text from a web page or article. "
            "Use when the user shares a URL and wants a summary or answer "
            "based on its content."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "url": {
                    "type": "STRING",
                    "description": "Full https:// URL to fetch",
                },
            },
            "required": ["url"],
        },
    },
    {
        "name": "arxiv_search",
        "description": (
            "Search arXiv.org for academic/research papers. "
            "Returns title, authors, abstract, and link."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": "Research topic or paper title",
                },
                "max_results": {
                    "type": "NUMBER",
                    "description": "Number of papers to return (1–5)",
                },
            },
            "required": ["query"],
        },
    },
]


# ── SSRF protection ───────────────────────────────────────────────────────
_BLOCKED_RANGES = [
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
]
_BLOCKED_HOSTNAMES = {"localhost", "metadata.google.internal"}


def _is_safe_url(url: str) -> tuple[bool, str]:
    try:
        p = urlparse(url)
    except Exception:
        return False, "URL không hợp lệ"
    if p.scheme not in ("http", "https"):
        return False, f"Scheme '{p.scheme}' không được phép"
    host = (p.hostname or "").lower().rstrip(".")
    if not host:
        return False, "Không có hostname"
    if host in _BLOCKED_HOSTNAMES:
        return False, f"Hostname '{host}' bị chặn"
    try:
        ip = ipaddress.ip_address(host)
        for net in _BLOCKED_RANGES:
            if ip in net:
                return False, f"IP '{host}' thuộc dải nội bộ bị chặn"
    except ValueError:
        pass
    return True, ""


# ── Web search — public entry point ──────────────────────────────────────
async def web_search(query: str, engine: str = "auto") -> str:
    if _TAVILY_READY and engine != "duckduckgo":
        try:
            result = await _tavily(query)
            if result is not None:
                logger.debug("[web] Tavily OK for: %s", query[:60])
                return result
            logger.warning("[web] Tavily returned no result, falling back to DDG")
        except Exception as e:
            logger.warning("[web] Tavily error (%s), falling back to DDG", e)

    return await _ddg(query)


# ── Tavily ────────────────────────────────────────────────────────────────
async def _tavily(query: str) -> str | None:
    url = "https://api.tavily.com/search"
    payload = {
        "api_key":             TAVILY_API_KEY,
        "query":               query,
        "search_depth":        "advanced",
        "max_results":         8,
        "include_answer":      True,
        "include_raw_content": False,
    }

    def _record(ok: bool, detail: str) -> None:
        _last_tavily_result["ok"]     = ok
        _last_tavily_result["detail"] = detail
        _last_tavily_result["at"]     = datetime_now_iso()

    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as s:
            async with s.post(url, json=payload) as r:
                if r.status != 200:
                    body = (await r.text())[:500]
                    if r.status == 429:
                        logger.warning("[web] Tavily rate-limited (429): %s", body)
                        _record(False, f"HTTP 429 (rate-limited): {body}")
                    elif r.status in (401, 403):
                        logger.error("[web] Tavily %d — check TAVILY_API_KEY: %s", r.status, body)
                        _record(False, f"HTTP {r.status} (invalid key/quota): {body}")
                    else:
                        logger.error("[web] Tavily HTTP %d: %s", r.status, body)
                        _record(False, f"HTTP {r.status}: {body}")
                    return None
                data = await r.json()

        results = data.get("results", [])
        if not results:
            _record(True, "200 OK but 0 results")
            return "Không tìm thấy kết quả nào."

        lines = []
        answer = (data.get("answer") or "").strip()
        if answer:
            lines.append(f"💡 {answer}")

        lines.extend(
            f"**{r.get('title', '')}**\n{r.get('url', '')}\n{(r.get('content') or '')[:400]}"
            for r in results
        )
        _record(True, f"200 OK — {len(results)} results")
        return "\n\n".join(lines)

    except asyncio.TimeoutError:
        logger.warning("[web] Tavily timeout")
        _record(False, "Timeout after 15s")
        return None
    except Exception as e:
        logger.error("[web] Tavily unexpected error: %s", e)
        _record(False, f"Exception: {e}")
        return None


# ── DuckDuckGo ────────────────────────────────────────────────────────────
_DDG_BACKENDS = [
    {"region": "wt-wt", "safesearch": "off"},
    {"region": "us-en", "safesearch": "moderate"},
    {"region": "wt-wt", "safesearch": "moderate"},
]
_DDG_DELAYS = [0, 5, 15]


async def _ddg(query: str) -> str:
    try:
        from duckduckgo_search import DDGS
    except ImportError:
        return "⚠️ duckduckgo-search not installed. Run: pip install duckduckgo-search"

    exc_classes: tuple = (Exception,)
    try:
        from duckduckgo_search.exceptions import RatelimitException
        exc_classes = (RatelimitException,)
    except ImportError:
        pass
    try:
        from duckduckgo_search.exceptions import DuckDuckGoSearchException
        exc_classes = (*exc_classes, DuckDuckGoSearchException)
    except ImportError:
        pass

    loop = asyncio.get_running_loop()
    last_err: Exception | None = None

    for attempt, base_delay in enumerate(_DDG_DELAYS):
        if base_delay > 0:
            jitter = base_delay * random.uniform(0.7, 1.3)
            logger.info("[web] DDG retry %d/3 — waiting %.1fs", attempt + 1, jitter)
            await asyncio.sleep(jitter)

        backend = _DDG_BACKENDS[attempt % len(_DDG_BACKENDS)]
        try:
            hits = await loop.run_in_executor(
                None,
                lambda b=backend: list(
                    DDGS().text(
                        query,
                        max_results=8,
                        region=b["region"],
                        safesearch=b["safesearch"],
                    )
                ),
            )
            if not hits:
                return "Không tìm thấy kết quả."

            lines = [
                f"**{h.get('title', '')}**\n{h.get('href', '')}\n{h.get('body', '')[:350]}"
                for h in hits
            ]
            if attempt > 0:
                logger.info("[web] DDG succeeded on attempt %d", attempt + 1)
            return "\n\n".join(lines)

        except exc_classes as e:
            last_err = e
            logger.warning("[web] DDG rate-limited (attempt %d/3): %s", attempt + 1, e)
            continue
        except Exception as e:
            logger.error("[web] DDG unexpected error: %s", e)
            return f"Lỗi tìm kiếm: {e}"

    logger.error("[web] DDG failed after 3 attempts. Last error: %s", last_err)
    return (
        "⚠️ DuckDuckGo đang rate-limit sau 3 lần thử.\n"
        "Thử lại sau vài phút, hoặc cấu hình TAVILY_API_KEY "
        "để dùng Tavily thay thế."
    )


# ── URL fetch ─────────────────────────────────────────────────────────────
_FETCH_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64; rv:124.0) "
        "Gecko/20100101 Firefox/124.0"
    ),
    "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
}


async def fetch_url(url: str) -> str:
    import utils
    if utils.parse_message_link(url):
        return (
            "ℹ️ Đây là link tin nhắn Discord — hãy gọi tool "
            "dc_fetch_message(message_link=...) để đọc nội dung tin nhắn này."
        )

    safe, reason = _is_safe_url(url)
    if not safe:
        return f"❌ URL bị chặn: {reason}"

    try:
        async with aiohttp.ClientSession(
            headers=_FETCH_HEADERS,
            timeout=aiohttp.ClientTimeout(total=20),
        ) as s:
            async with s.get(url, allow_redirects=True) as r:
                if r.status != 200:
                    return f"Không thể tải URL (HTTP {r.status})"
                ct = r.headers.get("Content-Type", "")
                if not any(x in ct for x in ("text/", "application/json", "application/xml")):
                    return f"❌ Content-Type '{ct}' không phải text, bỏ qua."
                html_content = await r.text(errors="replace")

        try:
            soup = BeautifulSoup(html_content, "lxml")
        except Exception:
            soup = BeautifulSoup(html_content, "html.parser")
        for tag in soup(["script", "style", "nav", "footer",
                         "header", "aside", "noscript"]):
            tag.decompose()

        body = soup.find("article") or soup.find("main") or soup.body or soup
        text = "\n".join(
            line.strip()
            for line in body.get_text(separator="\n").splitlines()
            if line.strip()
        )
        if len(text) > 9000:
            text = text[:9000] + "\n…[nội dung bị cắt bớt]"
        return f"Nội dung từ {url}:\n\n{text}"

    except asyncio.TimeoutError:
        return f"❌ Timeout khi tải: {url}"
    except Exception as e:
        logger.error("[web] fetch_url %s: %s", url, e)
        return f"Lỗi tải URL: {e}"


# ── ArXiv ─────────────────────────────────────────────────────────────────
async def arxiv_search(query: str, max_results: int = 3) -> str:
    max_results = max(1, min(5, int(max_results)))
    try:
        import arxiv
        loop = asyncio.get_running_loop()

        def _run() -> list:
            client = arxiv.Client()
            search = arxiv.Search(
                query=query,
                max_results=max_results,
                sort_by=arxiv.SortCriterion.Relevance,
            )
            return list(client.results(search))

        papers = await loop.run_in_executor(None, _run)
        if not papers:
            return "Không tìm thấy paper nào trên ArXiv."

        blocks = []
        for p in papers:
            authors = ", ".join(str(a) for a in p.authors[:3])
            if len(p.authors) > 3:
                authors += " et al."
            blocks.append(
                f"**{p.title}**\n"
                f"👤 {authors}  •  📅 {p.published.strftime('%Y-%m-%d')}\n"
                f"🔗 {p.entry_id}\n"
                f"📄 {p.summary[:600]}…"
            )
        return "\n\n---\n\n".join(blocks)

    except ImportError:
        return "⚠️ Gói arxiv chưa cài. Chạy: pip install arxiv"
    except Exception as e:
        logger.error("[web] arxiv_search: %s", e)
        return f"Lỗi tìm kiếm ArXiv: {e}"
