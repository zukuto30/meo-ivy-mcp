"""
Mèo Ivy MCP Server cho bé Tuệ Nhi (Lớp 5) — kết nối trực tiếp Điểm cuối MCP của xiaozhi.me.
- Rút câu hỏi / bài toán / từ vựng Tiếng Anh NGẪU NHIÊN KHÔNG LẶP (Fisher-Yates).
- Tự động tương thích cả 2 chuẩn khung gói WebSocket của xiaozhi.me (JSON-RPC 2.0 thuần & bọc type="mcp").
- Tích hợp sẵn HTTP /health (mặc định cổng $PORT hoặc 7860) để deploy 24/7 miễn phí trên Hugging Face Spaces / Render / Koyeb.
"""
import asyncio
import json
import logging
import os
import random
import threading
import time
import urllib.request
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional

import websockets

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [MEO-IVY-MCP] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("meo-ivy")

BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = (BASE_DIR / "data" / "study_data.json") if (BASE_DIR / "data" / "study_data.json").exists() else (BASE_DIR / "study_data.json")
PROGRESS_PATH = Path(os.environ.get("PROGRESS_FILE", str(BASE_DIR / "progress.json")))

# ---------------------------------------------------------------------------
# Load .env cleanly if present (for easy PC testing; cloud uses Env Secrets)
# ---------------------------------------------------------------------------
def load_dotenv_file(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


load_dotenv_file(BASE_DIR / ".env")


# ---------------------------------------------------------------------------
# Non-Repeating Fisher-Yates Study Engine + Star Progress
# ---------------------------------------------------------------------------
class StudyEngine:
    def __init__(self, data_path: Path, progress_path: Path):
        self.data = json.loads(data_path.read_text(encoding="utf-8"))
        self.progress_path = progress_path
        self.lock = threading.Lock()
        self.state = self._load_progress()
        self.session_streak = 0
        self.vocab_streak = 0

    def _default_progress(self) -> Dict[str, Any]:
        return {
            "student": "Tuệ Nhi",
            "grade": 5,
            "stars": 0,
            "quiz_asked": 0,
            "math_asked": 0,
            "vocab_asked": 0,
            "last_day": "",
            "streak_days": 0,
            "seen": {},  # bucket_name -> list of used indices
        }

    def _load_progress(self) -> Dict[str, Any]:
        if self.progress_path.exists():
            try:
                loaded = json.loads(self.progress_path.read_text(encoding="utf-8"))
                base = self._default_progress()
                base.update(loaded)
                return base
            except Exception as e:
                log.warning("Could not read progress.json (%s), resetting.", e)
        return self._default_progress()

    def _save_progress(self) -> None:
        try:
            self.progress_path.parent.mkdir(parents=True, exist_ok=True)
            self.progress_path.write_text(
                json.dumps(self.state, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception as e:
            log.warning("Could not save progress.json: %s", e)

    def _touch_streak(self) -> None:
        today = date.today().isoformat()
        last = self.state.get("last_day", "")
        if last != today:
            self.state["streak_days"] = int(self.state.get("streak_days", 0)) + 1
            self.state["last_day"] = today

    def _draw_non_repeating(self, bucket: str, valid_indices: List[int]) -> int:
        if not valid_indices:
            raise ValueError(f"Empty pool for bucket {bucket}")
        seen_map = self.state.setdefault("seen", {})
        used = set(seen_map.get(bucket, []))
        unseen = [i for i in valid_indices if i not in used]
        if not unseen:
            # Completed full cycle -> reshuffle cleanly!
            used.clear()
            unseen = list(valid_indices)
        random.shuffle(unseen)
        chosen = unseen[0]
        used.add(chosen)
        seen_map[bucket] = list(used)
        self._touch_streak()
        self._save_progress()
        return chosen

    def get_random_quiz(self, chu_de: str = "ngau_nhien") -> str:
        with self.lock:
            key = (chu_de or "ngau_nhien").strip().lower()
            aliases = {
                "all": "ngau_nhien",
                "random": "ngau_nhien",
                "bất kỳ": "ngau_nhien",
                "ngẫu nhiên": "ngau_nhien",
                "khoa học": "khoa_hoc",
                "khtn": "khoa_hoc",
                "science": "khoa_hoc",
                "địa lý": "dia_ly",
                "địa lí": "dia_ly",
                "lịch sử": "lich_su",
                "tiếng việt": "tieng_viet",
                "văn": "tieng_viet",
                "tiếng anh": "tieng_anh",
                "english": "tieng_anh",
                "đố vui": "ngau_nhien",
                "do_vui": "ngau_nhien",
            }
            cat = aliases.get(key, key)
            quizzes = self.data["quiz"]

            if cat in ("khoa_hoc", "dia_ly", "lich_su", "tieng_viet", "tieng_anh"):
                idxs = [i for i, q in enumerate(quizzes) if q["cat"] == cat]
            else:
                cat = "ngau_nhien"
                idxs = list(range(len(quizzes)))

            chosen_idx = self._draw_non_repeating(f"quiz_{cat}", idxs)
            q = quizzes[chosen_idx]
            self.state["quiz_asked"] = int(self.state.get("quiz_asked", 0)) + 1
            self.session_streak += 1
            self._save_progress()

            ans_num = q["ans"] + 1
            opts = q["opts"]
            if self.session_streak % 12 == 0:
                flow_hint = (
                    f"LƯU Ý NHỊP CHƠI (đã chơi {self.session_streak} câu): Sau khi chấm xong câu này, "
                    "hãy hỏi nhẹ xem Tuệ Nhi muốn chơi tiếp hay nghỉ mắt một chút nhé."
                )
            else:
                flow_hint = (
                    f"LƯU Ý NHỊP CHƠI (câu thứ {self.session_streak} trong chuỗi): KHÔNG hỏi 'em có muốn chơi tiếp không'! "
                    "Sau khi Tuệ Nhi trả lời xong câu này, khen ngắn 1 lần + giải thích 1 câu rồi gọi ngay lay_cau_do_lop5 để đố liền câu tiếp theo."
                )
            return (
                f"[CÂU ĐỐ LỚP 5 - CHỦ ĐỀ: {q['cat_vi']}]\n"
                f"Câu hỏi: {q['q']}\n"
                f"Bốn lựa chọn (đọc đúng bằng tiếng Việt, KHÔNG dùng chữ A B C D):\n"
                f"Một là {opts[0]}; hai là {opts[1]}; ba là {opts[2]}; bốn là {opts[3]}.\n"
                f"(Bí mật để chấm điểm - KHÔNG đọc lộ trước khi Tuệ Nhi trả lời): "
                f"Đáp án đúng là số {ans_num} ({opts[q['ans']]}). Giải thích ngắn: {q['exp']}\n"
                f"{flow_hint}"
            )

    def get_random_vocab(self, cap_do: str = "ngau_nhien") -> str:
        with self.lock:
            lv = (cap_do or "ngau_nhien").strip().upper()
            cards = self.data["vocab"]
            if lv in ("A1", "A2"):
                idxs = [i for i, c in enumerate(cards) if c["lv"] == lv]
                bucket = f"vocab_{lv}"
            else:
                idxs = list(range(len(cards)))
                bucket = "vocab_all"
            chosen_idx = self._draw_non_repeating(bucket, idxs)
            c = cards[chosen_idx]
            self.state["vocab_asked"] = int(self.state.get("vocab_asked", 0)) + 1
            self.vocab_streak += 1
            self._save_progress()

            # Build 3 Vietnamese meaning choices so Tuệ Nhi can answer in Vietnamese (100% ASR-accurate)
            correct_vi = c["vi"].strip()
            other_meanings = list({
                x["vi"].strip() for i, x in enumerate(cards)
                if i != chosen_idx and x["vi"].strip().lower() != correct_vi.lower()
            })
            distractors = random.sample(other_meanings, min(2, len(other_meanings)))
            choices = [correct_vi] + distractors
            random.shuffle(choices)
            ans_num = choices.index(correct_vi) + 1

            if self.vocab_streak % 8 == 0:
                flow_hint = (
                    f"LƯU Ý NHỊP HỌC (đã học {self.vocab_streak} từ): Sau khi hoàn thành từ này, "
                    "hỏi nhẹ Tuệ Nhi muốn học thêm từ mới hay nghỉ tay một chút nhé."
                )
            else:
                flow_hint = (
                    f"LƯU Ý NHỊP HỌC (từ thứ {self.vocab_streak}): KHÔNG hỏi 'em có muốn học tiếp không' sau mỗi từ! "
                    "Xong từ này thì khen ngắn 1 lần, cộng 1 sao rồi gọi ngay lay_tu_tieng_anh dạy liền từ tiếp theo."
                )

            return (
                f"[THẺ TỪ TIẾNG ANH LỚP 5 - MỨC {c['lv']}]\n"
                f"Từ tiếng Anh: {c['w']} (loại từ: {c['pos']})\n"
                f"Nghĩa tiếng Việt đúng: {correct_vi}\n"
                f"Ví dụ tiếng Anh: {c['ex']}\n"
                f"3 lựa chọn nghĩa tiếng Việt để đố bé (bé trả lời bằng tiếng Việt để micro nhận chuẩn 100%):\n"
                f"Một là {choices[0]}; hai là {choices[1]}; ba là {choices[2]}.\n"
                f"(Bí mật chấm điểm: Đáp án đúng là số {ans_num} - {correct_vi}).\n"
                f"CÁCH DẠY CHỐNG LỖI MICRO TIẾNG VIỆT (BẮT BUỘC): "
                f"1) Đọc rõ từ '{c['w']}' 2 lần + đọc 1 câu ví dụ ngắn, rồi đố Tuệ Nhi chọn nghĩa tiếng Việt (Một là..., hai là..., ba là...) để bé trả lời bằng tiếng Việt. "
                f"2) TUYỆT ĐỐI KHÔNG bắt bé đọc lặp lại tiếng Anh để chấm điểm vì micro loa chỉ nhận diện tiếng Việt (bé đọc tiếng Anh sẽ bị micro ghi thành chữ tiếng Việt méo). "
                f"Nếu bé tự đọc theo tiếng Anh mà micro ghi ra chữ tiếng Việt gần âm/khó hiểu, hãy hiểu là bé đã đọc theo tốt, khen ngay và chuyển bước kế tiếp, KHÔNG bao giờ bảo bé đọc sai hay bắt đọc lại!\n"
                f"{flow_hint}"
            )

    def add_stars(self, so_sao: int = 1, ly_do: str = "") -> str:
        with self.lock:
            delta = max(1, min(10, int(so_sao)))
            self.state["stars"] = int(self.state.get("stars", 0)) + delta
            self._touch_streak()
            self._save_progress()
            return (
                f"OK: +{delta} sao (tổng {self.state['stars']} sao). "
                "Lưu ý: Chỉ báo ngắn gọn tổng số sao rồi chuyển ngay sang câu mới, "
                "TUYỆT ĐỐI KHÔNG lặp lại lời khen như 'chính xác em' thêm lần nữa."
            )

    def get_stats(self) -> str:
        with self.lock:
            s = self.state
            return (
                f"Thành tích của Tuệ Nhi (Lớp 5): Tổng cộng {s['stars']} ngôi sao, "
                f"đã học {s['streak_days']} ngày, chơi {s['quiz_asked']} câu đố vui "
                f"và học {s['vocab_asked']} từ tiếng Anh."
            )


# ---------------------------------------------------------------------------
# MCP JSON-RPC 2.0 Tool Registry & Dispatcher
# ---------------------------------------------------------------------------
TOOLS_SCHEMA = [
    {
        "name": "lay_cau_do_lop5",
        "description": (
            "Lấy NGẪU NHIÊN KHÔNG LẶP 1 câu đố vui trắc nghiệm 4 đáp án chuẩn Lớp 5 cho bé Tuệ Nhi "
            "(Khoa học, Địa lý, Lịch sử, Tiếng Việt, Tiếng Anh). "
            "BẮT BUỘC gọi công cụ này MỖI KHI Tuệ Nhi muốn chơi đố vui, trắc nghiệm, hoặc nói 'câu tiếp đi' / 'đố nữa đi'. "
            "Không bao giờ tự bịa câu hỏi khi có thể gọi công cụ này."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "chu_de": {
                    "type": "string",
                    "description": (
                        "Chủ đề muốn đố: 'do_vui' / 'ngau_nhien' (trộn Khoa học, Địa lý, Lịch sử, Tiếng Việt, Tiếng Anh), "
                        "hoặc chọn riêng 'khoa_hoc', 'dia_ly', 'lich_su', 'tieng_viet', 'tieng_anh'."
                    ),
                    "enum": ["ngau_nhien", "do_vui", "khoa_hoc", "dia_ly", "lich_su", "tieng_viet", "tieng_anh"],
                }
            },
        },
    },
    {
        "name": "lay_tu_tieng_anh",
        "description": (
            "Lấy NGẪU NHIÊN KHÔNG LẶP 1 từ vựng Tiếng Anh chuẩn Oxford A1-A2 kèm 3 lựa chọn nghĩa tiếng Việt cho Tuệ Nhi học. "
            "BẮT BUỘC gọi công cụ này mỗi khi Tuệ Nhi nói muốn học tiếng Anh, học từ mới, hoặc 'từ tiếp theo đi'."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "cap_do": {
                    "type": "string",
                    "description": "Cấp độ từ vựng: 'A1' (cơ bản), 'A2' (nâng cao lớp 5), hoặc 'ngau_nhien'.",
                    "enum": ["ngau_nhien", "A1", "A2"],
                }
            },
        },
    },
    {
        "name": "cong_sao_tue_nhi",
        "description": "Cộng sao thưởng thật vào bảng thành tích của Tuệ Nhi mỗi khi em trả lời đúng câu hỏi hoặc hoàn thành bài học.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "so_sao": {"type": "integer", "description": "Số sao thưởng (thường là 1 hoặc 2).", "default": 1},
                "ly_do": {"type": "string", "description": "Lý do thưởng sao ngắn gọn."},
            },
        },
    },
    {
        "name": "xem_thanh_tich_tue_nhi",
        "description": "Xem tổng số sao, số ngày học và số câu Tuệ Nhi đã làm được.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]

runtime_status = {
    "connected": False,
    "last_connected": None,
    "calls_handled": 0,
    "last_tool": None,
    "error": None,
}


def dispatch_jsonrpc(engine: StudyEngine, rpc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    method = rpc.get("method", "")
    msg_id = rpc.get("id")
    params = rpc.get("params") or {}

    # Notifications (no "id") do not expect a JSON-RPC response
    if msg_id is None and method.startswith("notifications/"):
        log.info("Received notification: %s", method)
        return None

    if method == "initialize":
        log.info("MCP initialize handshake OK")
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": params.get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "meo-ivy-tue-nhi-mcp", "version": "1.0.0"},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        log.info("Exposed %d tools to xiaozhi.me", len(TOOLS_SCHEMA))
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS_SCHEMA}}

    if method == "tools/call":
        tname = params.get("name", "")
        raw_args = params.get("arguments")
        if isinstance(raw_args, str):
            try:
                args = json.loads(raw_args) if raw_args.strip() else {}
            except Exception:
                args = {}
        elif isinstance(raw_args, dict):
            args = raw_args
        else:
            args = {}
        log.info("Tool call -> %s(%s)", tname, json.dumps(args, ensure_ascii=False))
        runtime_status["calls_handled"] += 1
        runtime_status["last_tool"] = tname
        try:
            if tname == "lay_cau_do_lop5":
                text = engine.get_random_quiz(args.get("chu_de") or "ngau_nhien")
            elif tname == "lay_tu_tieng_anh":
                text = engine.get_random_vocab(args.get("cap_do") or "ngau_nhien")
            elif tname == "cong_sao_tue_nhi":
                text = engine.add_stars(args.get("so_sao") or 1, args.get("ly_do") or "")
            elif tname == "xem_thanh_tich_tue_nhi":
                text = engine.get_stats()
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32601, "message": f"Unknown tool: {tname}"},
                }
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"content": [{"type": "text", "text": text}], "isError": False},
            }
        except Exception as e:
            log.exception("Tool %s error", tname)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"content": [{"type": "text", "text": f"Lỗi công cụ: {e}"}], "isError": True},
            }

    if msg_id is not None:
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    return None


# ---------------------------------------------------------------------------
# Lightweight HTTP Health & Live Status Server (For HF Spaces / Render / PC)
# ---------------------------------------------------------------------------
def start_health_server(engine: StudyEngine, port: int) -> None:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return  # keep console clean

        def do_GET(self):
            if self.path == "/health":
                body = json.dumps({"ok": True, "connected": runtime_status["connected"]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(body)
                return

            c = engine.data["meta"]["counts"]
            s = engine.state
            status_badge = "🟢 ĐÃ KẾT NỐI XIAOZHI.ME" if runtime_status["connected"] else "🟡 ĐANG CHỜ KẾT NỐI"
            err_line = f"<p style='color:#f87171'>Lỗi gần nhất: {runtime_status['error']}</p>" if runtime_status["error"] else ""
            html = f"""<!doctype html><html lang="vi"><head><meta charset="utf-8">
            <meta name="viewport" content="width=device-width,initial-scale=1">
            <title>Mèo Ivy MCP · Tuệ Nhi Lớp 5</title>
            <style>body{{font-family:system-ui,sans-serif;background:#0f172a;color:#f1f5f9;margin:0;padding:24px;}}
            .card{{max-width:560px;margin:auto;background:#1e293b;border:1px solid #334155;border-radius:16px;padding:20px;}}
            .grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:14px 0;}}
            .box{{background:#0f172a;border-radius:10px;padding:12px;text-align:center;}}
            .num{{font-size:22px;font-weight:800;color:#fde047;}}.lbl{{font-size:12px;color:#94a3b8;}}</style></head>
            <body><div class="card">
            <h2 style="margin:0 0 6px">🐱 Mèo Ivy MCP Server · Bé Tuệ Nhi (Lớp 5)</h2>
            <p style="margin:0 0 12px;font-weight:700">{status_badge}</p>{err_line}
            <div class="grid">
              <div class="box"><div class="num">⭐ {s['stars']}</div><div class="lbl">Tổng sao</div></div>
              <div class="box"><div class="num">{runtime_status['calls_handled']}</div><div class="lbl">Lượt gọi MCP</div></div>
              <div class="box"><div class="num">{c['quiz_total'] + c['vocab_en']}</div><div class="lbl">Kho bài sạch</div></div>
            </div>
            <p style="font-size:13px;color:#cbd5e1;margin:0">
              Kho dữ liệu: <b>{c['quiz_total']}</b> câu đố vui lớp 5 ·
              <b>{c['vocab_en']}</b> từ Tiếng Anh A1–A2.
              Công cụ gọi gần nhất: <code>{runtime_status['last_tool'] or 'chưa gọi'}</code>.
            </p></div></body></html>""".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html)

    srv = HTTPServer(("0.0.0.0", port), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    log.info("HTTP status & health server running on http://0.0.0.0:%d", port)


# ---------------------------------------------------------------------------
# Outbound WebSocket Loop to xiaozhi.me MCP Endpoint
# ---------------------------------------------------------------------------
async def run_mcp_client(engine: StudyEngine, endpoint: str) -> None:
    backoff = 2
    while True:
        try:
            log.info("Connecting to xiaozhi.me MCP endpoint...")
            async with websockets.connect(
                endpoint,
                ping_interval=20,
                ping_timeout=20,
                max_size=4 * 1024 * 1024,
            ) as ws:
                runtime_status["connected"] = True
                runtime_status["last_connected"] = time.strftime("%Y-%m-%d %H:%M:%S")
                runtime_status["error"] = None
                backoff = 2
                log.info("CONNECTED! Mèo Ivy MCP is LIVE and ready for Tuệ Nhi!")

                async for raw_msg in ws:
                    try:
                        data = json.loads(raw_msg)
                    except json.JSONDecodeError:
                        log.warning("Non-JSON message ignored: %s", str(raw_msg)[:120])
                        continue

                    # Auto-detect wrapped Xiaozhi envelope vs raw JSON-RPC 2.0
                    if isinstance(data, dict) and data.get("type") == "mcp" and isinstance(data.get("payload"), dict):
                        resp = dispatch_jsonrpc(engine, data["payload"])
                        if resp is not None:
                            await ws.send(json.dumps({
                                "session_id": data.get("session_id"),
                                "type": "mcp",
                                "payload": resp,
                            }, ensure_ascii=False))
                    elif isinstance(data, dict) and "jsonrpc" in data:
                        resp = dispatch_jsonrpc(engine, data)
                        if resp is not None:
                            await ws.send(json.dumps(resp, ensure_ascii=False))
                    else:
                        log.debug("Ignored non-MCP frame: %s", str(data)[:120])
            runtime_status["connected"] = False
            log.info("Connection closed by server. Reconnecting in %ds...", backoff)
            await asyncio.sleep(backoff)
        except Exception as e:
            runtime_status["connected"] = False
            runtime_status["error"] = str(e)
            log.warning("Disconnected (%s). Reconnecting in %ds...", e, backoff)
            await asyncio.sleep(backoff)
            backoff = min(30, backoff * 2)


async def self_keepalive_loop() -> None:
    """Ping Render external /health every 8 minutes so free tier never idles out at 15 min."""
    ext_url = os.environ.get("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
    if not ext_url:
        return
    health_url = f"{ext_url}/health"
    log.info("Self-keepalive enabled every 8m -> %s", health_url)
    while True:
        await asyncio.sleep(480)
        try:
            def _ping():
                req = urllib.request.Request(health_url, headers={"User-Agent": "meo-ivy-keepalive"})
                with urllib.request.urlopen(req, timeout=15) as r:
                    return r.status
            code = await asyncio.to_thread(_ping)
            log.info("Self-keepalive ping OK (%s)", code)
        except Exception as e:
            log.warning("Self-keepalive ping warning: %s", e)


async def main() -> None:
    engine = StudyEngine(DATA_PATH, PROGRESS_PATH)
    port = int(os.environ.get("PORT", "7860"))
    start_health_server(engine, port)

    endpoint = os.environ.get("MCP_ENDPOINT", "").strip()
    if not endpoint or "DAN_TOKEN" in endpoint:
        runtime_status["error"] = "Chưa cấu hình MCP_ENDPOINT (wss://api.xiaozhi.me/mcp/?token=...)"
        log.error("CHƯA CÓ MCP_ENDPOINT! Hãy dán đường link từ xiaozhi.me -> Mở rộng -> Điểm cuối MCP vào file .env (hoặc Secret trên cloud).")
        while True:
            await asyncio.sleep(60)
    else:
        asyncio.create_task(self_keepalive_loop())
        await run_mcp_client(engine, endpoint)


if __name__ == "__main__":
    asyncio.run(main())
