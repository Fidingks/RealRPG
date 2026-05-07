import asyncio
import base64
import json
import os
import secrets
from pathlib import Path
from typing import Any, AsyncGenerator
from urllib.parse import quote
import time

import aiohttp


CHANNEL_VERSION = "2024-python-port"
DEFAULT_BASE_URL = os.getenv("REALRPG_WECHAT_BASE_URL", "https://ilinkai.weixin.qq.com")
BOT_TYPE = "3"
LONG_POLL_TIMEOUT_MS = 35_000
MAX_CONSECUTIVE_FAILURES = 3
BACKOFF_DELAY_MS = 30_000
RETRY_DELAY_MS = 2_000
MSG_TYPE_USER = 1
MSG_TYPE_BOT = 2
MSG_STATE_FINISH = 2
MSG_ITEM_TEXT = 1
MSG_ITEM_VOICE = 3

DATA_DIR = Path(os.getenv("REALRPG_DATA_DIR", "Data"))
WECHAT_DIR = DATA_DIR / "wechat"
ACCOUNT_FILE = Path(os.getenv("REALRPG_WECHAT_ACCOUNT_FILE", str(WECHAT_DIR / "account.json")))
CONTEXT_TOKENS_FILE = Path(
    os.getenv("REALRPG_WECHAT_CONTEXT_TOKENS_FILE", str(WECHAT_DIR / "context_tokens.json"))
)
SYNC_BUF_FILE = Path(os.getenv("REALRPG_WECHAT_SYNC_BUF_FILE", str(WECHAT_DIR / "sync_buf.txt")))

_active_account: dict[str, Any] | None = None
_context_token_cache: dict[str, str] = {}


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def _save_json(path: Path, payload: Any) -> None:
    _ensure_parent(path)
    with path.open("w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)


def load_credentials() -> dict[str, Any] | None:
    try:
        account = _load_json(ACCOUNT_FILE, None)
        if not isinstance(account, dict):
            return None
        if not account.get("token") or not account.get("baseUrl"):
            return None
        return account
    except Exception:
        return None


def save_credentials(account: dict[str, Any]) -> None:
    _save_json(ACCOUNT_FILE, account)


def load_context_tokens() -> None:
    global _context_token_cache
    try:
        data = _load_json(CONTEXT_TOKENS_FILE, {})
        if isinstance(data, dict):
            _context_token_cache = {str(k): str(v) for k, v in data.items()}
    except Exception:
        _context_token_cache = {}


def persist_context_tokens() -> None:
    _save_json(CONTEXT_TOKENS_FILE, _context_token_cache)


def cache_context_token(user_id: str, token: str) -> None:
    if not user_id or not token:
        return
    _context_token_cache[user_id] = token
    persist_context_tokens()


def get_cached_context_token(user_id: str) -> str | None:
    return _context_token_cache.get(user_id)


def random_wechat_uin() -> str:
    number = secrets.randbits(32)
    return base64.b64encode(str(number).encode("utf-8")).decode("utf-8")


def build_headers(token: str | None = None, body: str | None = None) -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "AuthorizationType": "ilink_bot_token",
        "X-WECHAT-UIN": random_wechat_uin(),
    }
    if body is not None:
        headers["Content-Length"] = str(len(body.encode("utf-8")))
    if token:
        headers["Authorization"] = f"Bearer {token.strip()}"
    return headers


async def api_fetch(
    session: aiohttp.ClientSession,
    endpoint: str,
    body: str,
    token: str | None = None,
    timeout_ms: int = 15_000,
    base_url: str | None = None,
) -> str:
    url_base = (base_url or DEFAULT_BASE_URL).rstrip("/") + "/"
    url = url_base + endpoint
    timeout = aiohttp.ClientTimeout(total=timeout_ms / 1000)
    async with session.post(url, headers=build_headers(token, body), data=body, timeout=timeout) as response:
        text = await response.text()
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}: {text}")
        return text


async def fetch_qrcode(session: aiohttp.ClientSession, base_url: str = DEFAULT_BASE_URL) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}/ilink/bot/get_bot_qrcode?bot_type={BOT_TYPE}"
    async with session.get(url) as response:
        if response.status != 200:
            raise RuntimeError(f"QR fetch failed: {response.status}")
        return await response.json()


async def poll_qr_status(
    session: aiohttp.ClientSession, qrcode: str, base_url: str = DEFAULT_BASE_URL
) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}/ilink/bot/get_qrcode_status?qrcode={quote(qrcode, safe='')}"
    timeout = aiohttp.ClientTimeout(total=35)
    try:
        async with session.get(url, headers={"iLink-App-ClientVersion": "1"}, timeout=timeout) as response:
            if response.status != 200:
                raise RuntimeError(f"QR status failed: {response.status}")
            return await response.json()
    except asyncio.TimeoutError:
        return {"status": "wait"}


async def interactive_login(base_url: str = DEFAULT_BASE_URL) -> dict[str, Any]:
    async with aiohttp.ClientSession() as session:
        qr_resp = await fetch_qrcode(session, base_url)
        qr_content = qr_resp.get("qrcode_img_content", "")
        print("请用微信扫描登录二维码：")
        print(qr_content)
        print("扫码后请在微信中确认...")

        deadline = asyncio.get_running_loop().time() + 480
        scanned_printed = False
        while asyncio.get_running_loop().time() < deadline:
            status = await poll_qr_status(session, qr_resp["qrcode"], base_url)
            state = status.get("status")
            if state == "scaned" and not scanned_printed:
                print("已扫码，请在微信中确认...")
                scanned_printed = True
            if state == "expired":
                raise RuntimeError("微信登录二维码已过期，请重新运行。")
            if state == "confirmed":
                if not status.get("bot_token") or not status.get("ilink_bot_id"):
                    raise RuntimeError("微信登录成功，但未返回完整凭据。")
                account = {
                    "token": status["bot_token"],
                    "baseUrl": status.get("baseurl") or base_url,
                    "accountId": status["ilink_bot_id"],
                    "userId": status.get("ilink_user_id"),
                    "savedAt": __import__("datetime").datetime.now().isoformat(),
                }
                save_credentials(account)
                print(f"微信连接成功，账号 ID: {account['accountId']}")
                return account
            await asyncio.sleep(1)
    raise RuntimeError("微信登录超时，请重新运行。")


async def ensure_login(force_refresh: bool = False) -> dict[str, Any]:
    global _active_account
    if force_refresh:
        _active_account = None

    load_context_tokens()
    if _active_account:
        return _active_account

    account = None if force_refresh else load_credentials()
    if account is None:
        account = await interactive_login(DEFAULT_BASE_URL)
    _active_account = account
    return account


def extract_text_from_message(msg: dict[str, Any]) -> str:
    item_list = msg.get("item_list") or []
    for item in item_list:
        if item.get("type") == MSG_ITEM_TEXT:
            text = ((item.get("text_item") or {}).get("text") or "").strip()
            ref_msg = item.get("ref_msg") or {}
            title = ref_msg.get("title")
            if title and text:
                return f"[引用: {title}]\n{text}"
            if text:
                return text
        if item.get("type") == MSG_ITEM_VOICE:
            text = ((item.get("voice_item") or {}).get("text") or "").strip()
            if text:
                return text
    return ""


async def get_updates(
    session: aiohttp.ClientSession,
    base_url: str,
    token: str,
    get_updates_buf: str,
) -> dict[str, Any]:
    body = json.dumps(
        {
            "get_updates_buf": get_updates_buf,
            "base_info": {"channel_version": CHANNEL_VERSION},
        }
    )
    raw = await api_fetch(
        session=session,
        endpoint="ilink/bot/getupdates",
        body=body,
        token=token,
        timeout_ms=LONG_POLL_TIMEOUT_MS,
        base_url=base_url,
    )
    return json.loads(raw)


def _load_sync_buf() -> str:
    if not SYNC_BUF_FILE.exists():
        return ""
    return SYNC_BUF_FILE.read_text(encoding="utf-8")


def _save_sync_buf(value: str) -> None:
    _ensure_parent(SYNC_BUF_FILE)
    SYNC_BUF_FILE.write_text(value, encoding="utf-8")


async def iter_incoming_messages() -> AsyncGenerator[dict[str, Any], None]:
    account = await ensure_login()
    base_url = account["baseUrl"]
    token = account["token"]
    get_updates_buf = _load_sync_buf()
    consecutive_failures = 0

    async with aiohttp.ClientSession() as session:
        while True:
            try:
                response = await get_updates(session, base_url, token, get_updates_buf)
                is_error = (
                    ("ret" in response and response.get("ret") != 0)
                    or ("errcode" in response and response.get("errcode") != 0)
                )
                if is_error:
                    consecutive_failures += 1
                    print(
                        f"微信 getupdates 失败: ret={response.get('ret')} "
                        f"errcode={response.get('errcode')} errmsg={response.get('errmsg', '')}"
                    )
                    await asyncio.sleep(BACKOFF_DELAY_MS / 1000 if consecutive_failures >= MAX_CONSECUTIVE_FAILURES else RETRY_DELAY_MS / 1000)
                    if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                        consecutive_failures = 0
                    continue

                consecutive_failures = 0
                next_buf = response.get("get_updates_buf")
                if isinstance(next_buf, str):
                    get_updates_buf = next_buf
                    _save_sync_buf(get_updates_buf)

                for msg in response.get("msgs") or []:
                    if msg.get("message_type") != MSG_TYPE_USER:
                        continue
                    text = extract_text_from_message(msg)
                    if not text:
                        continue
                    sender_id = msg.get("from_user_id") or ""
                    context_token = msg.get("context_token") or ""
                    if sender_id and context_token:
                        cache_context_token(sender_id, context_token)
                    yield {
                        "sender_id": sender_id,
                        "text": text,
                        "context_token": context_token,
                        "create_time_ms": msg.get("create_time_ms"),
                        "raw": msg,
                    }
            except Exception as err:
                consecutive_failures += 1
                print(f"微信轮询异常: {err}")
                await asyncio.sleep(BACKOFF_DELAY_MS / 1000 if consecutive_failures >= MAX_CONSECUTIVE_FAILURES else RETRY_DELAY_MS / 1000)
                if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                    consecutive_failures = 0


def generate_client_id() -> str:
    return f"realrpg-wechat:{int(time.time() * 1000)}-{secrets.token_hex(4)}"


async def send_text_message(to_user_id: str, text: str) -> dict[str, Any]:
    account = await ensure_login()
    context_token = get_cached_context_token(to_user_id)
    if not context_token:
        raise RuntimeError(f"No context_token cached for {to_user_id}")

    body = json.dumps(
        {
            "msg": {
                "from_user_id": "",
                "to_user_id": to_user_id,
                "client_id": generate_client_id(),
                "message_type": MSG_TYPE_BOT,
                "message_state": MSG_STATE_FINISH,
                "item_list": [{"type": MSG_ITEM_TEXT, "text_item": {"text": text}}],
                "context_token": context_token,
            },
            "base_info": {"channel_version": CHANNEL_VERSION},
        }
    )

    async with aiohttp.ClientSession() as session:
        raw = await api_fetch(
            session=session,
            endpoint="ilink/bot/sendmessage",
            body=body,
            token=account["token"],
            timeout_ms=15_000,
            base_url=account["baseUrl"],
        )
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {"raw": raw}
