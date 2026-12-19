"""디스코드 포럼에 분석 글 올리기 (웹훅).

종목마다 포럼 글 하나. 그 종목 글이 이미 있으면 새 분석을 그 글에 메시지로 달아서 포럼 맨 위로 올리고,
없으면 '종목명 (코드)' 제목으로 새 글을 세운다.

환경변수
  DISCORD_WEBHOOK_URL    포럼 채널 웹훅 주소 (비밀값: 응답·로그·오류 문구에 절대 안 남긴다)
  DISCORD_INDEX_THREAD   '종목 목록' 글 id. 비어 있으면 첫 게시 때 서버가 만들고 그 id를 응답에 알려 준다.

종목 → 글 id 목록은 어디에 두나
  웹훅은 포럼의 글 목록을 읽지 못하고, Render 무료 서버는 디스크가 없고 잠들면 메모리도 날아간다.
  그래서 포럼 안에 웹훅이 직접 만든 '📒 종목 목록 (자동)' 글을 하나 두고, 그 첫 메시지에 붙은
  index.json을 저장소로 쓴다. 웹훅은 자기가 쓴 메시지를 읽고 고칠 수 있으니 이것만으로 충분하다.
  메시지를 고치는 것은 포럼 순서를 바꾸지 않아서 목록 글은 아래로 가라앉는다.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time

import requests

API = "https://discord.com/api/v10"
WEBHOOK_RE = re.compile(
    r"^https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/(\d+)/([A-Za-z0-9_\-]+)/?$")
LIMIT = 2000                  # 디스코드 메시지 본문 한도
MAX_IMAGE = 8 * 1024 * 1024   # 부스트 없는 서버 첨부 한도(10MB)보다 조금 작게
MAX_SVG = 400_000
INDEX_TITLE = "📒 종목 목록 (자동)"
INDEX_FILE = "index.json"
GONE = {10003, 10008, 50083, 160005}   # 글 없음·메시지 없음·보관됨·잠김 → 새 글로
SLOT_TTL = 600


class DiscordError(Exception):
    pass


def _hook() -> tuple[str, str]:
    m = WEBHOOK_RE.match(os.environ.get("DISCORD_WEBHOOK_URL", "").strip())
    if not m:
        raise DiscordError("DISCORD_WEBHOOK_URL이 비어 있거나 디스코드 웹훅 주소 형식이 아니에요 (Render 환경변수 확인)")
    return m.group(1), m.group(2)


def image_kind(data: bytes) -> tuple[str, str] | None:
    """(확장자, MIME). 그림이 아니면 None."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg", "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "image/webp"
    return None


def split_content(text: str, limit: int = LIMIT) -> list[str]:
    """줄 단위로 2000자 이하 조각으로 나눈다. 한 줄이 너무 길면 그 줄만 잘라서."""
    text = (text or "").strip()
    if not text:
        return [""]
    out, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:
            if cur:
                out.append(cur)
                cur = ""
            out.append(line[:limit])
            line = line[limit:]
        cand = f"{cur}\n{line}" if cur else line
        if len(cand) > limit:
            out.append(cur)
            cur = line
        else:
            cur = cand
    if cur:
        out.append(cur)
    return [c for c in out if c.strip()] or [""]


def render_svg(svg: str) -> bytes:
    """레벨 지도 SVG → PNG (2배). 외부 파일·주소는 읽지 않는다."""
    if len(svg) > MAX_SVG:
        raise DiscordError(f"SVG가 너무 커요 ({len(svg):,}자, 최대 {MAX_SVG:,}자)")
    if "<svg" not in svg:
        raise DiscordError("svg에는 <svg ...> 원문을 넣어 주세요")
    try:
        import cairosvg
    except ImportError:
        raise DiscordError("서버에 SVG 변환기(cairosvg)가 없어요") from None

    try:   # unsafe=False: XML 엔티티·외부 파일 금지, 외부 주소는 data: 말고 안 읽음(cairosvg safe_fetch)
        return cairosvg.svg2png(bytestring=svg.encode("utf-8"), scale=2, unsafe=False)
    except Exception as e:  # noqa: BLE001 — 변환 실패 이유만 짧게 돌려준다
        raise DiscordError(f"SVG를 PNG로 못 바꿨어요 ({type(e).__name__}: {str(e)[:120]})") from None


# ---------- 그림 1회용 업로드 칸 ----------
_slots: dict[str, tuple[float, bytes | None]] = {}
_slot_lock = threading.Lock()


def new_slot() -> str:
    now = time.time()
    sid = secrets.token_urlsafe(24)
    with _slot_lock:
        for k in [k for k, (exp, _) in _slots.items() if exp < now]:
            del _slots[k]
        if len(_slots) > 50:
            raise DiscordError("업로드 칸이 너무 많아요. 잠시 뒤 다시")
        _slots[sid] = (now + SLOT_TTL, None)
    return sid


def fill_slot(sid: str, data: bytes) -> str:
    """업로드 받은 그림을 칸에 넣는다. 결과 문구(ok 또는 이유)."""
    with _slot_lock:
        hit = _slots.get(sid)
        if not hit or hit[0] < time.time():
            return "unknown"
        if not data or len(data) > MAX_IMAGE:
            return "size"
        if not image_kind(data):
            return "type"
        _slots[sid] = (hit[0], data)
    return "ok"


def take_slot(sid: str) -> bytes:
    with _slot_lock:
        hit = _slots.pop(sid, None)
    if not hit or hit[0] < time.time():
        raise DiscordError("image_id가 없거나 10분이 지났어요. discord_image_slot부터 다시")
    if hit[1] is None:
        raise DiscordError("그 칸에 아직 그림이 안 올라왔어요 (upload 명령부터 실행)")
    return hit[1]


# ---------- 게시 ----------
class Poster:
    def __init__(self, session: requests.Session | None = None, sleep=time.sleep):
        self.s = session or requests.Session()
        self.sleep = sleep
        self.lock = threading.Lock()
        self.index: dict[str, dict] | None = None   # code → {"thread": id, "name": 종목명}
        self.index_thread: str | None = None
        self.guild: str | None = None

    # 요청 하나. 주소에 비밀값이 들어 있으니 예외 문구에 주소를 절대 넣지 않는다.
    def _req(self, method: str, path: str = "", *, params=None, payload=None, files=None) -> requests.Response:
        wid, tok = _hook()
        url = f"{API}/webhooks/{wid}/{tok}{path}"
        kw: dict = {"params": params, "timeout": 30}
        if files:
            kw["data"] = {"payload_json": json.dumps(payload or {}, ensure_ascii=False)}
            kw["files"] = files
        elif payload is not None:
            kw["json"] = payload
        r = None
        for attempt in range(3):
            try:
                r = self.s.request(method, url, **kw)
            except requests.RequestException as e:
                raise DiscordError(f"디스코드에 연결하지 못했어요 ({type(e).__name__})") from None
            if r.status_code == 429 and attempt < 2:
                try:
                    wait = float(r.json().get("retry_after", 1))
                except ValueError:
                    wait = 1.0
                self.sleep(min(max(wait, 0.2), 10))
                continue
            break
        return r

    @staticmethod
    def _err(r: requests.Response) -> tuple[int, str]:
        try:
            j = r.json()
            return int(j.get("code", 0)), str(j.get("message", ""))[:200]
        except ValueError:
            return 0, ""

    def _ok(self, r: requests.Response, what: str) -> dict:
        if r.status_code >= 400:
            code, msg = self._err(r)
            if r.status_code in (401, 404) and code in (10015, 50027, 0):
                raise DiscordError("웹훅이 지워졌거나 주소가 틀려요 (Render의 DISCORD_WEBHOOK_URL 확인)")
            if code == 220001:
                raise DiscordError("이 웹훅은 포럼 채널 것이 아니에요. 포럼 채널에서 웹훅을 다시 만들어 주세요")
            raise DiscordError(f"{what} 실패: HTTP {r.status_code} {code} {msg}".strip())
        return r.json() if r.content else {}

    def _send(self, content: str, *, thread_id=None, thread_name=None, image: bytes | None = None,
              username: str | None = None, filename: str = "chart") -> requests.Response:
        payload: dict = {"content": content, "allowed_mentions": {"parse": []}}
        if username:
            payload["username"] = username[:80]
        if thread_name:
            payload["thread_name"] = thread_name[:100]
        params = {"wait": "true"}
        if thread_id:
            params["thread_id"] = str(thread_id)
        files = None
        if image:
            ext, mime = image_kind(image) or ("png", "image/png")
            fname = f"{filename}.{ext}"
            payload["attachments"] = [{"id": 0, "filename": fname}]
            files = {"files[0]": (fname, image, mime)}
        return self._req("POST", "", params=params, payload=payload, files=files)

    # --- 종목 목록 (디스코드 안에 저장) ---
    def _load_index(self, notes: list[str]) -> None:
        if self.index is not None:
            return
        tid = self.index_thread or os.environ.get("DISCORD_INDEX_THREAD", "").strip()
        if not tid:
            self.index = {}
            return
        if not tid.isdigit():
            raise DiscordError("DISCORD_INDEX_THREAD는 숫자 id여야 해요")
        r = self._req("GET", f"/messages/{tid}", params={"thread_id": tid})
        if r.status_code in (400, 404):
            code, _ = self._err(r)
            if r.status_code == 404 or code in GONE:
                notes.append("종목 목록 글을 찾지 못해 새로 만들어요. 그전 종목 글은 새 글로 다시 세워질 수 있어요.")
                self.index, self.index_thread = {}, None
                return
        msg = self._ok(r, "종목 목록 읽기")
        att = next((a for a in msg.get("attachments", []) if a.get("filename") == INDEX_FILE), None)
        data: dict = {}
        if att:
            try:
                f = self.s.get(att["url"], timeout=30)
                f.raise_for_status()
                data = f.json().get("stocks", {})
            except (requests.RequestException, ValueError):
                raise DiscordError("종목 목록(index.json)을 읽지 못했어요. 잠시 뒤 다시") from None
        self.index = {str(k): v for k, v in data.items() if isinstance(v, dict) and str(v.get("thread", "")).isdigit()}
        self.index_thread = tid

    def _index_text(self) -> str:
        head = "종목별 분석 글 목록이에요. 게시 서버가 자동으로 고치니 이 글은 지우거나 고치지 말아 주세요.\n"
        lines = [f"• {v.get('name', k)} ({k}) <#{v['thread']}>"
                 for k, v in sorted(self.index.items(), key=lambda kv: kv[1].get("name", kv[0]))]
        out = head
        for i, line in enumerate(lines):
            if len(out) + len(line) + 20 > LIMIT:
                out += f"… 외 {len(lines) - i}개"
                break
            out += line + "\n"
        return out.strip()

    def _save_index(self, notes: list[str]) -> None:
        body = json.dumps({"stocks": self.index}, ensure_ascii=False, indent=1).encode("utf-8")
        files = {"files[0]": (INDEX_FILE, body, "application/json")}
        payload = {"content": self._index_text(), "attachments": [{"id": 0, "filename": INDEX_FILE}],
                   "allowed_mentions": {"parse": []}}
        if self.index_thread:
            r = self._req("PATCH", f"/messages/{self.index_thread}", params={"thread_id": self.index_thread},
                          payload=payload, files=files)
            if r.status_code < 400:
                return
            code, _ = self._err(r)
            if r.status_code != 404 and code not in GONE:
                self._ok(r, "종목 목록 고치기")
            self.index_thread = None
        payload["thread_name"] = INDEX_TITLE
        msg = self._ok(self._req("POST", "", params={"wait": "true"}, payload=payload, files=files),
                       "종목 목록 글 만들기")
        self.index_thread = str(msg["channel_id"])
        notes.append(f"'종목 목록' 글을 새로 만들었어요. Render 환경변수 DISCORD_INDEX_THREAD = {self.index_thread} "
                     "로 넣어야 서버가 잠들었다 깨도 종목 글을 다시 찾아요.")

    def _jump(self, thread: str) -> str:
        if self.guild is None:
            try:
                self.guild = str(self._ok(self._req("GET"), "웹훅 정보").get("guild_id") or "")
            except DiscordError:
                self.guild = ""
        return f"https://discord.com/channels/{self.guild}/{thread}" if self.guild else ""

    def post(self, code: str, name: str, content: str, image: bytes | None = None,
             author: str = "Claude", new_post: bool = False, details: str = "") -> dict:
        chunks = split_content(content)
        followups = chunks[1:] + (split_content(details) if details.strip() else [])
        if not chunks[0] and not image:
            raise DiscordError("본문이나 그림 중 하나는 있어야 해요")
        notes: list[str] = []
        with self.lock:
            self._load_index(notes)
            entry = None if new_post else self.index.get(code)
            thread, action, first = None, "", None
            if entry:
                r = self._send(chunks[0], thread_id=entry["thread"], image=image, username=author, filename=code)
                ecode, _ = self._err(r) if r.status_code >= 400 else (0, "")
                if r.status_code == 404 or ecode in GONE:
                    notes.append("예전 종목 글이 지워졌거나 닫혀 있어서 새 글로 세웠어요.")
                else:
                    first = self._ok(r, "종목 글에 달기")
                    thread, action = str(entry["thread"]), "appended"
            if thread is None:
                title = f"{name} ({code})"
                first = self._ok(self._send(chunks[0], thread_name=title, image=image, username=author,
                                            filename=code), "새 종목 글 만들기")
                thread, action = str(first["channel_id"]), "created"
            if self.index.get(code) != {"thread": thread, "name": name}:
                self.index[code] = {"thread": thread, "name": name}
                try:
                    self._save_index(notes)
                except DiscordError as e:
                    notes.append(f"글은 올라갔지만 종목 목록을 못 고쳤어요: {e}")
            sent = 1
            for part in followups:
                try:
                    self._ok(self._send(part, thread_id=thread, username=author), "이어지는 본문")
                except DiscordError as error:
                    if not details.strip():
                        raise
                    notes.append(f"요약은 게시됐어요. 이어지는 메시지의 게시 여부를 확인한 뒤 필요한 부분만 올려 주세요: {error}")
                    break
                sent += 1
        out = {"action": action, "title": f"{name} ({code})", "thread_id": thread, "messages": sent,
               "image": bool(image), "url": self._jump(thread)}
        if details.strip():
            out["message_id"] = first.get("id")
            out["messages_expected"] = 1 + len(followups)
            out["publication_status"] = "posted" if sent == out["messages_expected"] else "partial"
            if image:
                out["attachment_id"] = next((item.get("id") for item in first.get("attachments", [])
                                             if item.get("filename", "").startswith(f"{code}.")), None)
                if not out["attachment_id"]:
                    out["publication_status"] = "partial"
                    notes.append("게시 응답에서 차트 첨부를 확인하지 못했어요.")
        if notes:
            out["notes"] = notes
        return out


poster = Poster()
