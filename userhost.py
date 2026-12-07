#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
╔══════════════════════════════════════════════════════════════════════════════╗
║   ⚡ 𝐓𝐄𝐑𝐌𝐈𝐍𝐀𝐋 𝐁𝐎𝐓 𝐏𝐑𝐎 — Render Cloud Python Runner & Live Console            ║
║   Built-in Inline Buttons • Sticker Reactions • Noise Shield • File Manager  ║
║   System Monitor • Live Log Streamer • Auto-Restart • Stdin Prompt Bridge    ║
╚══════════════════════════════════════════════════════════════════════════════╝
"""

import asyncio
import datetime
import html
import json
import os
import platform
import re
import shutil
import signal
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

from aiohttp import ClientSession, ClientTimeout, web

# ==============================================================================
#  1. CORE CONFIGURATION & ENVIRONMENT SETUP
# ==============================================================================
BOT_TOKEN: str = os.environ.get(
    "BOT_TOKEN", "9284290549:AAEYqul5fURbICC5zRlArxqZ5FVNbn7uwI8"
)
OWNER_ID: int = int(os.environ.get("OWNER_ID", "8838838354"))
PORT: int = int(os.environ.get("PORT", "10000"))
SELF_URL: str = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")

API_BASE: str = f"https://api.telegram.org/bot{BOT_TOKEN}"
FILE_API_BASE: str = f"https://api.telegram.org/file/bot{BOT_TOKEN}"

BASE_DIR: str = os.path.dirname(os.path.abspath(__file__))
WORK_DIR: str = os.path.join(BASE_DIR, "scripts")
LOGS_DIR: str = os.path.join(BASE_DIR, "logs")
DATA_DIR: str = os.path.join(BASE_DIR, "bot_data")

for _folder in (WORK_DIR, LOGS_DIR, DATA_DIR):
    os.makedirs(_folder, exist_ok=True)

STATE_FILE: str = os.path.join(DATA_DIR, "terminal_state.json")
CUSTOM_NOISE_FILE: str = os.path.join(DATA_DIR, "custom_noise.json")

# ==============================================================================
#  2. VISUAL GRAPHICS, BANNERS & STICKER PACK CONFIG
# ==============================================================================
BANNER_TOP = "╔══════════════════════════════════════╗"
BANNER_MID = "╠══════════════════════════════════════╣"
BANNER_BOT = "╚══════════════════════════════════════╝"
DIVIDER_THIN = "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄"
DIVIDER_DOTS = "• • • • • • • • • • • • • • • • • • • •"

# Valid Telegram Sticker File IDs & Unicode Visual Fallbacks
# Note: If a sticker file_id is restricted/expired on a bot token, the engine
# automatically falls back to animated emoji graphics so nothing ever breaks!
STICKER_MAP: Dict[str, str] = {
    "boot": "CAACAgIAAxkBAAIBQ2Z1a1_boot_placeholder",
    "run": "CAACAgIAAxkBAAIBRGZ1a2_run_placeholder",
    "stop": "CAACAgIAAxkBAAIBRWZ1a3_stop_placeholder",
    "success": "CAACAgIAAxkBAAIBRmZ1a4_ok_placeholder",
    "error": "CAACAgIAAxkBAAIBR2Z1a5_err_placeholder",
    "trash": "CAACAgIAAxkBAAIBSGZ1a6_del_placeholder",
}

EMOJI_GRAPHICS: Dict[str, str] = {
    "boot": "🚀✨",
    "run": "⚡🔥",
    "stop": "🛑💤",
    "success": "✅🎉",
    "error": "💥⚠️",
    "trash": "🗑️💨",
    "shield": "🛡️🔇",
    "input": "⌨️🔐",
    "folder": "🗂️📦",
    "stats": "📊🖥️",
    "clock": "⏱️🔄",
}

# ==============================================================================
#  3. DEFAULT NOISE FILTER PATTERNS (TELETHON / PYROGRAM / HTTP SPAM SHIELD)
# ==============================================================================
DEFAULT_NOISE_PATTERNS: List[str] = [
    "Got difference for channel ",
    "telethon.client.updates | Got difference",
    "Got difference for account updates",
    "UpdateChannelTooLong",
    "ping_worker",
    "Session exported",
    "Handling update Update",
    "HTTP/1.1 200 OK",
    "Checking for updates...",
]

ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

# ==============================================================================
#  4. RUNTIME STATE & PERSISTENCE MANAGER
# ==============================================================================
class BotState:
    """Centralized state container with JSON disk persistence."""

    def __init__(self) -> None:
        self.start_time: float = time.time()
        self.proc: Optional[asyncio.subprocess.Process] = None
        self.current_file: Optional[str] = None
        self.last_file: Optional[str] = None
        self.proc_start_time: Optional[float] = None
        self.out_buf: List[str] = []
        self.recent_logs: List[str] = []
        self.max_recent_logs: int = 250

        # User toggles (persisted)
        self.filter_noise: bool = True
        self.stickers_enabled: bool = True
        self.auto_restart: bool = False
        self.stream_paused: bool = False
        self.flush_interval: float = 1.2
        self.lines_blocked_count: int = 0
        self.messages_sent_count: int = 0
        self.scripts_run_count: int = 0
        self.custom_noise: List[str] = []

        # Interactive prompt modes
        self.pending_action: Optional[str] = None
        self.pending_target: Optional[str] = None

    def load(self) -> None:
        """Load saved toggles and custom noise rules from disk."""
        if os.path.isfile(STATE_FILE):
            try:
                with open(STATE_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.filter_noise = bool(data.get("filter_noise", True))
                self.stickers_enabled = bool(data.get("stickers_enabled", True))
                self.auto_restart = bool(data.get("auto_restart", False))
                self.stream_paused = bool(data.get("stream_paused", False))
                self.flush_interval = float(data.get("flush_interval", 1.2))
                self.last_file = data.get("last_file")
                self.scripts_run_count = int(data.get("scripts_run_count", 0))
            except Exception as exc:
                print(f"[state] Failed to load state: {exc}", flush=True)

        if os.path.isfile(CUSTOM_NOISE_FILE):
            try:
                with open(CUSTOM_NOISE_FILE, "r", encoding="utf-8") as f:
                    items = json.load(f)
                if isinstance(items, list):
                    self.custom_noise = [str(x) for x in items if str(x).strip()]
            except Exception as exc:
                print(f"[state] Failed to load custom noise: {exc}", flush=True)

    def save(self) -> None:
        """Persist current toggles to disk."""
        payload = {
            "filter_noise": self.filter_noise,
            "stickers_enabled": self.stickers_enabled,
            "auto_restart": self.auto_restart,
            "stream_paused": self.stream_paused,
            "flush_interval": self.flush_interval,
            "last_file": self.last_file,
            "scripts_run_count": self.scripts_run_count,
        }
        try:
            with open(STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
        except Exception as exc:
            print(f"[state] Failed to save state: {exc}", flush=True)

    def save_custom_noise(self) -> None:
        """Persist user-added noise filter keywords."""
        try:
            with open(CUSTOM_NOISE_FILE, "w", encoding="utf-8") as f:
                json.dump(self.custom_noise, f, indent=2)
        except Exception as exc:
            print(f"[state] Failed to save custom noise: {exc}", flush=True)

    def is_running(self) -> bool:
        return self.proc is not None and self.proc.returncode is None

    def get_all_noise_patterns(self) -> List[str]:
        return DEFAULT_NOISE_PATTERNS + self.custom_noise

    def append_log_history(self, line: str) -> None:
        self.recent_logs.append(line)
        if len(self.recent_logs) > self.max_recent_logs:
            self.recent_logs = self.recent_logs[-self.max_recent_logs :]


STATE = BotState()
http_session: Optional[ClientSession] = None
stop_requested_manually: bool = False

# ==============================================================================
#  5. FORMATTING & SYSTEM DIAGNOSTIC HELPERS
# ==============================================================================
def format_duration(seconds: float) -> str:
    """Convert raw seconds into human-readable uptime string."""
    sec = max(0, int(seconds))
    days, rem = divmod(sec, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)


def format_bytes(size: int) -> str:
    """Convert byte size into KB / MB / GB string."""
    val = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0:
            return f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{val:.1f} TB"


def sanitize_filename(name: str) -> str:
    """Sanitize uploaded or requested filename safely."""
    clean = os.path.basename((name or "script.py").strip())
    clean = re.sub(r"[^\w.\-]", "_", clean)
    return clean or "script.py"


def get_system_metrics() -> Dict[str, str]:
    """Gather lightweight Linux/Render container diagnostics without external deps."""
    total_disk, used_disk, free_disk = shutil.disk_usage(BASE_DIR)
    mem_info = "N/A"
    try:
        if os.path.isfile("/proc/meminfo"):
            mem_data: Dict[str, int] = {}
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    parts = line.split(":")
                    if len(parts) == 2:
                        num = re.findall(r"\d+", parts[1])
                        if num:
                            mem_data[parts[0].strip()] = int(num[0]) * 1024
            mem_total = mem_data.get("MemTotal", 0)
            mem_avail = mem_data.get("MemAvailable", mem_data.get("MemFree", 0))
            if mem_total > 0:
                mem_used = mem_total - mem_avail
                pct = (mem_used / mem_total) * 100
                mem_info = f"{format_bytes(mem_used)} / {format_bytes(mem_total)} ({pct:.0f}%)"
    except Exception:
        pass

    load_avg = "N/A"
    try:
        if hasattr(os, "getloadavg"):
            l1, l5, l15 = os.getloadavg()
            load_avg = f"{l1:.2f}, {l5:.2f}, {l15:.2f}"
    except Exception:
        pass

    return {
        "os": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "ram": mem_info,
        "disk": f"{format_bytes(used_disk)} / {format_bytes(total_disk)} (Free: {format_bytes(free_disk)})",
        "load": load_avg,
        "bot_uptime": format_duration(time.time() - STATE.start_time),
        "proc_uptime": (
            format_duration(time.time() - STATE.proc_start_time)
            if STATE.is_running() and STATE.proc_start_time
            else "Idle"
        ),
    }


def list_workspace_files() -> List[Tuple[str, int, str]]:
    """Return sorted list of (filename, size_bytes, modified_str) in WORK_DIR."""
    entries: List[Tuple[str, int, str]] = []
    if not os.path.isdir(WORK_DIR):
        return entries
    for fname in sorted(os.listdir(WORK_DIR)):
        fpath = os.path.join(WORK_DIR, fname)
        if os.path.isfile(fpath):
            st = os.stat(fpath)
            mtime = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%d %b %H:%M")
            entries.append((fname, st.st_size, mtime))
    return entries


def is_noisy_line(line: str) -> bool:
    """Check whether a console output line matches active spam patterns."""
    if not STATE.filter_noise:
        return False
    lowered = line.lower()
    for pat in STATE.get_all_noise_patterns():
        if pat.lower() in lowered:
            return True
    return False


# ==============================================================================
#  6. INLINE KEYBOARD BUILDERS (RICH INTERACTIVE BUTTON UI)
# ==============================================================================
def build_main_keyboard() -> Dict[str, Any]:
    """Primary control deck attached to status & dashboard cards."""
    running = STATE.is_running()
    noise_label = "🔇 Spam Filter: ON" if STATE.filter_noise else "🔊 Spam Filter: OFF"
    sticker_label = "🎨 Stickers: ON" if STATE.stickers_enabled else "🎨 Stickers: OFF"
    restart_label = "♻️ Auto-Restart: ON" if STATE.auto_restart else "♻️ Auto-Restart: OFF"
    pause_label = "▶️ Resume Stream" if STATE.stream_paused else "⏸️ Pause Stream"

    row1 = []
    if running:
        row1.append({"text": "🛑 Stop Script", "callback_data": "act:stop"})
        row1.append({"text": "🔄 Restart", "callback_data": "act:restart"})
    else:
        if STATE.last_file:
            row1.append({"text": f"▶️ Run {STATE.last_file[:14]}", "callback_data": "act:restart"})
        row1.append({"text": "📂 Open Files", "callback_data": "nav:files:0"})

    row2 = [
        {"text": "📁 File Manager", "callback_data": "nav:files:0"},
        {"text": "📊 System Stats", "callback_data": "nav:stats"},
    ]
    row3 = [
        {"text": noise_label, "callback_data": "tog:noise"},
        {"text": pause_label, "callback_data": "tog:pause"},
    ]
    row4 = [
        {"text": restart_label, "callback_data": "tog:autorestart"},
        {"text": sticker_label, "callback_data": "tog:stickers"},
    ]
    row5 = [
        {"text": "📜 Recent Logs", "callback_data": "nav:logs"},
        {"text": "🛡️ Noise Rules", "callback_data": "nav:noise_menu"},
    ]
    row6 = [
        {"text": "⌨️ Send Input", "callback_data": "prompt:stdin"},
        {"text": "🔄 Refresh Panel", "callback_data": "nav:home"},
    ]
    return {"inline_keyboard": [row1, row2, row3, row4, row5, row6]}


def build_running_banner_keyboard(filename: str) -> Dict[str, Any]:
    """Compact action bar attached right below 'Script Started' cards."""
    return {
        "inline_keyboard": [
            [
                {"text": "🛑 Stop", "callback_data": "act:stop"},
                {"text": "🔄 Restart", "callback_data": "act:restart"},
                {"text": "📜 Logs", "callback_data": "nav:logs"},
            ],
            [
                {"text": "🔇 Toggle Spam Filter", "callback_data": "tog:noise"},
                {"text": "🎛️ Dashboard", "callback_data": "nav:home"},
            ],
        ]
    }


def build_files_keyboard(page: int = 0, per_page: int = 6) -> Dict[str, Any]:
    """Paginated file browser with Run, Inspect, and Delete buttons per file."""
    files = list_workspace_files()
    total = len(files)
    max_page = max(0, (total - 1) // per_page) if total else 0
    page = max(0, min(page, max_page))
    slice_files = files[page * per_page : (page + 1) * per_page]

    rows: List[List[Dict[str, str]]] = []
    for fname, _, _ in slice_files:
        is_active = STATE.is_running() and STATE.current_file == fname
        badge = "🟢" if is_active else ("🐍" if fname.endswith(".py") else "📄")
        short_name = fname if len(fname) <= 18 else fname[:15] + "..."
        rows.append(
            [
                {"text": f"{badge} {short_name}", "callback_data": f"file:info:{fname}"},
                {"text": "▶️ Run", "callback_data": f"file:run:{fname}"},
                {"text": "🗑️", "callback_data": f"file:askdel:{fname}"},
            ]
        )

    nav_row: List[Dict[str, str]] = []
    if page > 0:
        nav_row.append({"text": "⬅️ Prev", "callback_data": f"nav:files:{page - 1}"})
    nav_row.append({"text": f"📄 {page + 1}/{max_page + 1}", "callback_data": "noop"})
    if page < max_page:
        nav_row.append({"text": "Next ➡️", "callback_data": f"nav:files:{page + 1}"})
    if nav_row:
        rows.append(nav_row)

    rows.append(
        [
            {"text": "🧹 Clear All Logs", "callback_data": "act:clearlogs"},
            {"text": "🏠 Dashboard", "callback_data": "nav:home"},
        ]
    )
    return {"inline_keyboard": rows}


def build_file_detail_keyboard(filename: str) -> Dict[str, Any]:
    """Single-file action menu (Run, View Code Preview, Download, Delete)."""
    return {
        "inline_keyboard": [
            [
                {"text": "▶️ Run Now", "callback_data": f"file:run:{filename}"},
                {"text": "👁️ Preview Code", "callback_data": f"file:view:{filename}"},
            ],
            [
                {"text": "📥 Send File to Chat", "callback_data": f"file:send:{filename}"},
                {"text": "🗑️ Delete File", "callback_data": f"file:askdel:{filename}"},
            ],
            [
                {"text": "⬅️ Back to Files", "callback_data": "nav:files:0"},
                {"text": "🏠 Dashboard", "callback_data": "nav:home"},
            ],
        ]
    }


def build_confirm_delete_keyboard(filename: str) -> Dict[str, Any]:
    """Two-step confirmation keyboard before deleting any script."""
    return {
        "inline_keyboard": [
            [
                {"text": "✅ Yes, Delete Permanently", "callback_data": f"file:del:{filename}"},
                {"text": "❌ Cancel", "callback_data": f"file:info:{filename}"},
            ]
        ]
    }


def build_noise_menu_keyboard() -> Dict[str, Any]:
    """Interactive manager for viewing, adding, or clearing spam filter keywords."""
    toggle_txt = "🔇 Status: ACTIVE (Tap to Disable)" if STATE.filter_noise else "🔊 Status: OFF (Tap to Enable)"
    return {
        "inline_keyboard": [
            [{"text": toggle_txt, "callback_data": "tog:noise"}],
            [
                {"text": "➕ Add Spam Keyword", "callback_data": "prompt:addnoise"},
                {"text": "🧹 Reset Custom Rules", "callback_data": "act:clearnoise"},
            ],
            [
                {"text": "🏠 Dashboard", "callback_data": "nav:home"},
            ],
        ]
    }


def build_back_home_keyboard() -> Dict[str, Any]:
    """Simple return navigation bar."""
    return {
        "inline_keyboard": [
            [
                {"text": "🔄 Refresh", "callback_data": "nav:stats"},
                {"text": "🏠 Dashboard", "callback_data": "nav:home"},
            ]
        ]
    }


# ==============================================================================
#  7. RICH GRAPHIC CARD RENDERERS (HTML UI TEMPLATES)
# ==============================================================================
def render_dashboard_card() -> str:
    """Render the main control center card with Unicode box art and live status."""
    metrics = get_system_metrics()
    if STATE.is_running():
        status_badge = f"🟢 <b>ONLINE</b> • <code>{html.escape(STATE.current_file or '')}</code>"
        pid_line = f"🆔 <b>PID:</b> <code>{STATE.proc.pid}</code>  |  ⏱️ <b>Run Time:</b> <code>{metrics['proc_uptime']}</code>"
    else:
        status_badge = "🔴 <b>IDLE</b> • <i>No script running</i>"
        last_lbl = html.escape(STATE.last_file) if STATE.last_file else "None"
        pid_line = f"🕘 <b>Last Script:</b> <code>{last_lbl}</code>"

    noise_state = "🟢 ACTIVE" if STATE.filter_noise else "🔴 OFF"
    stream_state = "⏸️ PAUSED" if STATE.stream_paused else "📡 LIVE"
    restart_state = "♻️ ON" if STATE.auto_restart else "⏹️ OFF"
    files_count = len(list_workspace_files())

    return (
        f"<code>{BANNER_TOP}</code>
"
        f"⚡ <b>𝐓𝐄𝐑𝐌𝐈𝐍𝐀𝐋 𝐂𝐎𝐍𝐓𝐑𝐎𝐋 𝐂𝐄𝐍𝐓𝐄𝐑</b>
"
        f"<code>{BANNER_MID}</code>
"
        f"📡 <b>Engine:</b> {status_badge}
"
        f"{pid_line}
"
        f"<code>{DIVIDER_THIN}</code>
"
        f"🛡️ <b>Spam Shield:</b> {noise_state}  <i>({STATE.lines_blocked_count} blocked)</i>
"
        f"📺 <b>Console Feed:</b> {stream_state}  |  <b>Auto-Restart:</b> {restart_state}
"
        f"📂 <b>Saved Scripts:</b> <code>{files_count}</code>  |  <b>Total Runs:</b> <code>{STATE.scripts_run_count}</code>
"
        f"🧠 <b>RAM:</b> <code>{metrics['ram']}</code>
"
        f"⏳ <b>Host Uptime:</b> <code>{metrics['bot_uptime']}</code>
"
        f"<code>{BANNER_BOT}</code>
"
        f"💡 <i>Upload any <code>.py</code> file anytime to save &amp; auto-execute.</i>"
    )


def render_files_card(page: int = 0, per_page: int = 6) -> str:
    """Render formatted workspace file listing."""
    files = list_workspace_files()
    if not files:
        return (
            f"<code>{BANNER_TOP}</code>
"
            f"📂 <b>𝐖𝐎𝐑𝐊𝐒𝐏𝐀𝐂𝐄 𝐅𝐈𝐋𝐄 𝐌𝐀𝐍𝐀𝐆𝐄𝐑</b>
"
            f"<code>{BANNER_BOT}</code>
"
            f"📭 <i>No files found in</i> <code>/scripts</code>.

"
            f"📤 <b>Tip:</b> Send any <code>.py</code>, <code>.txt</code>, or <code>.json</code> file here to upload it!"
        )

    lines = [
        f"<code>{BANNER_TOP}</code>",
        f"📂 <b>𝐖𝐎𝐑𝐊𝐒𝐏𝐀𝐂𝐄 𝐅𝐈𝐋𝐄𝐒 ({len(files)} total)</b>",
        f"<code>{BANNER_MID}</code>",
    ]
    start = page * per_page
    for idx, (fname, fsize, mtime) in enumerate(files[start : start + per_page], start=start + 1):
        active_tag = " <b>[RUNNING]</b>" if (STATE.is_running() and STATE.current_file == fname) else ""
        lines.append(
            f"<b>{idx}.</b> <code>{html.escape(fname)}</code>{active_tag}
"
            f"    └ 📦 <i>{format_bytes(fsize)}</i>  •  🕒 <i>{mtime}</i>"
        )
    lines.append(f"<code>{BANNER_BOT}</code>")
    lines.append("👇 <i>Tap a file name for options or ▶️ to execute immediately:</i>")
    return "
".join(lines)


def render_stats_card() -> str:
    """Render detailed server & container health card."""
    m = get_system_metrics()
    return (
        f"<code>{BANNER_TOP}</code>
"
        f"📊 <b>𝐒𝐘𝐒𝐓𝐄𝐌 &amp; 𝐂𝐎𝐍𝐓𝐀𝐈𝐍𝐄𝐑 𝐒𝐓𝐀𝐓𝐒</b>
"
        f"<code>{BANNER_MID}</code>
"
        f"🖥️ <b>Platform:</b> <code>{html.escape(m['os'])}</code>
"
        f"🐍 <b>Python:</b> <code>{html.escape(m['python'])}</code>
"
        f"🧠 <b>Memory:</b> <code>{html.escape(m['ram'])}</code>
"
        f"💾 <b>Storage:</b> <code>{html.escape(m['disk'])}</code>
"
        f"⚙️ <b>CPU Load:</b> <code>{html.escape(m['load'])}</code>
"
        f"<code>{DIVIDER_THIN}</code>
"
        f"⏱️ <b>Bot Uptime:</b> <code>{m['bot_uptime']}</code>
"
        f"⚡ <b>Script Uptime:</b> <code>{m['proc_uptime']}</code>
"
        f"🛡️ <b>Spam Lines Blocked:</b> <code>{STATE.lines_blocked_count}</code>
"
        f"📨 <b>Console Chunks Sent:</b> <code>{STATE.messages_sent_count}</code>
"
        f"<code>{BANNER_BOT}</code>"
    )


def render_noise_menu_card() -> str:
    """Render active spam-shield rules card."""
    default_list = "
".join(f"  • <code>{html.escape(p)}</code>" for p in DEFAULT_NOISE_PATTERNS)
    if STATE.custom_noise:
        custom_list = "
".join(f"  🔸 <code>{html.escape(p)}</code>" for p in STATE.custom_noise)
    else:
        custom_list = "  <i>(No custom keywords added yet)</i>"

    status_txt = "🟢 <b>ENABLED</b>" if STATE.filter_noise else "🔴 <b>DISABLED</b>"
    return (
        f"<code>{BANNER_TOP}</code>
"
        f"🛡️ <b>𝐒𝐏𝐀𝐌 &amp; 𝐍𝐎𝐈𝐒𝐄 𝐒𝐇𝐈𝐄𝐋𝐃</b>
"
        f"<code>{BANNER_MID}</code>
"
        f"🔘 <b>Filter State:</b> {status_txt}
"
        f"🚫 <b>Lines Blocked:</b> <code>{STATE.lines_blocked_count}</code>
"
        f"<code>{DIVIDER_THIN}</code>
"
        f"📌 <b>Built-in Blocked Patterns:</b>
{default_list}

"
        f"✨ <b>Custom Blocked Keywords:</b>
{custom_list}
"
        f"<code>{BANNER_BOT}</code>"
    )


# ==============================================================================
#  8. TELEGRAM BOT API CLIENT & STICKER ENGINE
# ==============================================================================
async def tg_call(method: str, **params: Any) -> Dict[str, Any]:
    """Resilient Telegram Bot API POST wrapper with automatic 429 retry."""
    if http_session is None:
        return {"ok": False, "description": "HTTP session not initialized"}
    try:
        async with http_session.post(
            f"{API_BASE}/{method}",
            json=params,
            timeout=ClientTimeout(total=60),
        ) as resp:
            data = await resp.json()
            if not data.get("ok"):
                err_code = data.get("error_code")
                if err_code == 429:
                    retry_after = data.get("parameters", {}).get("retry_after", 3) + 1
                    await asyncio.sleep(retry_after)
                    return await tg_call(method, **params)
                desc = data.get("description", "Unknown API error")
                if "message is not modified" not in desc.lower():
                    print(f"[api] {method}: {desc}", flush=True)
            return data
    except Exception as exc:
        print(f"[api] {method} exception: {exc}", flush=True)
        return {"ok": False, "description": str(exc)}


async def send_sticker_or_graphic(event_key: str) -> None:
    """
    Send a visual sticker reaction for major lifecycle events (boot, run, stop, error).
    Falls back cleanly to animated emoji graphic if sticker ID is unavailable.
    """
    if not STATE.stickers_enabled:
        return
    sticker_id = STICKER_MAP.get(event_key)
    if sticker_id and "placeholder" not in sticker_id:
        res = await tg_call("sendSticker", chat_id=OWNER_ID, sticker=sticker_id)
        if res.get("ok"):
            return
    # Animated Unicode graphic fallback (works 100% on every Telegram bot without setup)
    graphic = EMOJI_GRAPHICS.get(event_key, "⚡")
    await tg_call("sendMessage", chat_id=OWNER_ID, text=graphic)


async def send_card(
    text: str,
    reply_markup: Optional[Dict[str, Any]] = None,
    html_mode: bool = True,
) -> Dict[str, Any]:
    """Send a formatted message card with optional inline buttons."""
    payload: Dict[str, Any] = {
        "chat_id": OWNER_ID,
        "text": text,
        "disable_web_page_preview": True,
    }
    if html_mode:
        payload["parse_mode"] = "HTML"
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    return await tg_call("sendMessage", **payload)


async def edit_card(
    chat_id: int,
    message_id: int,
    text: str,
    reply_markup: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Update an existing inline-button card cleanly in place."""
    payload: Dict[str, Any] = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    return await tg_call("editMessageText", **payload)


async def answer_callback(callback_id: str, text: str = "", show_alert: bool = False) -> None:
    """Acknowledge inline button presses immediately so Telegram stops the spinner."""
    await tg_call(
        "answerCallbackQuery",
        callback_query_id=callback_id,
        text=text,
        show_alert=show_alert,
    )


async def download_telegram_file(file_id: str, dest_path: str) -> bool:
    """Download an uploaded file from Telegram servers to local workspace."""
    if http_session is None:
        return False
    info = await tg_call("getFile", file_id=file_id)
    if not info.get("ok"):
        return False
    file_path = info["result"]["file_path"]
    url = f"{FILE_API_BASE}/{file_path}"
    try:
        async with http_session.get(url, timeout=ClientTimeout(total=120)) as resp:
            if resp.status != 200:
                return False
            content = await resp.read()
            with open(dest_path, "wb") as f:
                f.write(content)
        return True
    except Exception as exc:
        print(f"[download] Failed: {exc}", flush=True)
        return False


async def upload_local_file(file_path: str, caption: str = "") -> bool:
    """Send a workspace file back to OWNER_ID via multipart/form-data."""
    if http_session is None or not os.path.isfile(file_path):
        return False
    from aiohttp import FormData

    form = FormData()
    form.add_field("chat_id", str(OWNER_ID))
    if caption:
        form.add_field("caption", caption)
        form.add_field("parse_mode", "HTML")
    with open(file_path, "rb") as f:
        form.add_field("document", f, filename=os.path.basename(file_path))
        try:
            async with http_session.post(
                f"{API_BASE}/sendDocument",
                data=form,
                timeout=ClientTimeout(total=120),
            ) as resp:
                data = await resp.json()
                return bool(data.get("ok"))
        except Exception as exc:
            print(f"[upload] Failed: {exc}", flush=True)
            return False


# ==============================================================================
#  9. SUBPROCESS RUNNER, OUTPUT STREAMER & NOISE SHIELD
# ==============================================================================
async def stream_reader(proc: asyncio.subprocess.Process) -> None:
    """Read stdout/stderr chunks continuously from child script."""
    assert proc.stdout is not None
    while True:
        try:
            chunk = await proc.stdout.read(2048)
        except Exception:
            break
        if not chunk:
            break
        decoded = chunk.decode("utf-8", errors="replace")
        STATE.out_buf.append(decoded)


async def console_flusher() -> None:
    """Periodically filter, batch, and stream console output to Telegram."""
    while True:
        await asyncio.sleep(STATE.flush_interval)
        if not STATE.out_buf:
            continue

        raw_text = "".join(STATE.out_buf)
        STATE.out_buf.clear()

        cleaned_ansi = ANSI_ESCAPE_RE.sub("", raw_text).replace("

", "
").replace("
", "
")
        kept_lines: List[str] = []

        for line in cleaned_ansi.splitlines():
            if not line.strip():
                continue
            if is_noisy_line(line):
                STATE.lines_blocked_count += 1
                continue
            kept_lines.append(line)
            STATE.append_log_history(line)

        if not kept_lines or STATE.stream_paused:
            continue

        final_block = "
".join(kept_lines)
        for idx in range(0, len(final_block), 3500):
            chunk = final_block[idx : idx + 3500]
            res = await send_card(f"<pre>{html.escape(chunk)}</pre>")
            if res.get("ok"):
                STATE.messages_sent_count += 1


async def process_waiter(proc: asyncio.subprocess.Process, filename: str) -> None:
    """Wait for child process termination, notify owner, and handle auto-restart."""
    global stop_requested_manually
    exit_code = await proc.wait()
    await asyncio.sleep(1.5)  # Allow flusher to push final output lines

    runtime = (
        format_duration(time.time() - STATE.proc_start_time)
        if STATE.proc_start_time
        else "0s"
    )
    STATE.proc = None
    STATE.current_file = None
    STATE.proc_start_time = None

    if exit_code == 0:
        await send_sticker_or_graphic("success")
        header = "✅ <b>𝐒𝐂𝐑𝐈𝐏𝐓 𝐅𝐈𝐍𝐈𝐒𝐇𝐄𝐃 𝐂𝐋𝐄𝐀𝐍𝐋𝐘</b>"
    else:
        await send_sticker_or_graphic("error")
        header = "⚠️ <b>𝐒𝐂𝐑𝐈𝐏𝐓 𝐄𝐗𝐈𝐓𝐄𝐃</b>"

    msg = (
        f"<code>{BANNER_TOP}</code>
"
        f"{header}
"
        f"<code>{BANNER_MID}</code>
"
        f"📄 <b>File:</b> <code>{html.escape(filename)}</code>
"
        f"🔢 <b>Exit Code:</b> <code>{exit_code}</code>  |  ⏱️ <b>Duration:</b> <code>{runtime}</code>
"
        f"<code>{BANNER_BOT}</code>"
    )
    await send_card(msg, reply_markup=build_main_keyboard())

    # Auto-restart if enabled and script crashed unexpectedly
    if STATE.auto_restart and not stop_requested_manually and exit_code != 0:
        await asyncio.sleep(3)
        await send_card(f"♻️ <b>Auto-Restarting</b> <code>{html.escape(filename)}</code> in 3s...")
        await start_script(filename)

    stop_requested_manually = False


async def stop_script() -> str:
    """Gracefully terminate or force-kill the active child script."""
    global stop_requested_manually
    if not STATE.is_running() or STATE.proc is None:
        return "⚠️ <i>No script is currently running.</i>"

    stop_requested_manually = True
    target_name = STATE.current_file or "script"
    try:
        STATE.proc.terminate()
        await asyncio.wait_for(STATE.proc.wait(), timeout=6.0)
    except asyncio.TimeoutError:
        try:
            STATE.proc.kill()
            await STATE.proc.wait()
        except Exception:
            pass
    except Exception:
        pass

    STATE.proc = None
    STATE.current_file = None
    STATE.proc_start_time = None
    await send_sticker_or_graphic("stop")
    return f"🛑 <b>Stopped</b> <code>{html.escape(target_name)}</code> successfully."


async def start_script(filename: str) -> Tuple[bool, str]:
    """Launch a Python script inside WORK_DIR with unbuffered I/O."""
    global stop_requested_manually
    safe_file = sanitize_filename(filename)
    full_path = os.path.join(WORK_DIR, safe_file)

    if not os.path.isfile(full_path):
        return False, f"❌ <code>{html.escape(safe_file)}</code> not found in workspace."

    if STATE.is_running():
        await stop_script()

    stop_requested_manually = False
    child_env = os.environ.copy()
    child_env.pop("BOT_TOKEN", None)  # Isolate terminal bot token from child scripts
    child_env.update(
        {
            "PYTHONUNBUFFERED": "1",
            "PYTHONIOENCODING": "utf-8",
            "TG_OWNER_ID": str(OWNER_ID),
        }
    )

    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-u",
            safe_file,
            cwd=WORK_DIR,
            env=child_env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
    except Exception as exc:
        await send_sticker_or_graphic("error")
        return False, f"💥 <b>Launch Failed:</b> <code>{html.escape(str(exc))}</code>"

    STATE.proc = proc
    STATE.current_file = safe_file
    STATE.last_file = safe_file
    STATE.proc_start_time = time.time()
    STATE.scripts_run_count += 1
    STATE.save()

    asyncio.create_task(stream_reader(proc))
    asyncio.create_task(process_waiter(proc, safe_file))

    await send_sticker_or_graphic("run")
    banner = (
        f"<code>{BANNER_TOP}</code>
"
        f"▶️ <b>𝐒𝐂𝐑𝐈𝐏𝐓 𝐋𝐀𝐔𝐍𝐂𝐇𝐄𝐃</b>
"
        f"<code>{BANNER_MID}</code>
"
        f"📄 <b>File:</b> <code>{html.escape(safe_file)}</code>
"
        f"🆔 <b>PID:</b> <code>{proc.pid}</code>  |  🛡️ <b>Spam Shield:</b> <code>{'ON' if STATE.filter_noise else 'OFF'}</code>
"
        f"<code>{BANNER_BOT}</code>
"
        f"💡 <i>Reply with any text if your script asks for <code>input()</code> (API ID, phone, OTP, 2FA).</i>"
    )
    return True, banner


async def send_stdin_input(msg: Dict[str, Any], text: str) -> None:
    """Pipe user reply text into the running script's stdin and delete sensitive message."""
    if not STATE.is_running() or STATE.proc is None or STATE.proc.stdin is None:
        await send_card(
            "⚠️ <b>No script is running.</b>
Send a <code>.py</code> file or open the Dashboard below.",
            reply_markup=build_main_keyboard(),
        )
        return

    try:
        STATE.proc.stdin.write((text + "
").encode("utf-8"))
        await STATE.proc.stdin.drain()
    except Exception as exc:
        await send_card(f"❌ <b>Failed to write to stdin:</b> <code>{html.escape(str(exc))}</code>")
        return

    # Delete user's message immediately so OTPs / passwords / API hashes stay private
    if "message_id" in msg:
        await tg_call("deleteMessage", chat_id=OWNER_ID, message_id=msg["message_id"])

    await send_card("⌨️ <b>Input delivered to script stdin</b> <i>(message auto-deleted for security)</i>.")


# ==============================================================================
#  10. INLINE BUTTON CALLBACK ROUTER
# ==============================================================================
async def handle_callback_query(cb: Dict[str, Any]) -> None:
    """Handle all inline button clicks from OWNER_ID."""
    user_id = cb.get("from", {}).get("id")
    cb_id = cb.get("id", "")
    if user_id != OWNER_ID:
        await answer_callback(cb_id, "⛔ Unauthorized", show_alert=True)
        return

    data: str = cb.get("data", "")
    msg = cb.get("message", {})
    chat_id = msg.get("chat", {}).get("id", OWNER_ID)
    message_id = msg.get("message_id")

    if data == "noop":
        await answer_callback(cb_id)
        return

    # ── Navigation Views ─────────────────────────────────────────────────────
    if data == "nav:home":
        STATE.pending_action = None
        await answer_callback(cb_id, "🏠 Dashboard refreshed")
        if message_id:
            await edit_card(chat_id, message_id, render_dashboard_card(), build_main_keyboard())
        else:
            await send_card(render_dashboard_card(), build_main_keyboard())
        return

    if data.startswith("nav:files:"):
        page = int(data.split(":")[2])
        await answer_callback(cb_id, "📂 Files")
        if message_id:
            await edit_card(
                chat_id,
                message_id,
                render_files_card(page),
                build_files_keyboard(page),
            )
        return

    if data == "nav:stats":
        await answer_callback(cb_id, "📊 Stats updated")
        if message_id:
            await edit_card(chat_id, message_id, render_stats_card(), build_back_home_keyboard())
        return

    if data == "nav:logs":
        await answer_callback(cb_id, "📜 Fetching recent logs")
        if not STATE.recent_logs:
            log_text = "📭 <i>No recent console logs captured yet.</i>"
        else:
            tail = "
".join(STATE.recent_logs[-35:])
            if len(tail) > 3400:
                tail = tail[-3400:]
            log_text = (
                f"📜 <b>𝐑𝐄𝐂𝐄𝐍𝐓 𝐂𝐎𝐍𝐒𝐎𝐋𝐄 𝐋𝐎𝐆𝐒 (Last 35 lines)</b>
"
                f"<pre>{html.escape(tail)}</pre>"
            )
        await send_card(log_text, reply_markup=build_main_keyboard())
        return

    if data == "nav:noise_menu":
        await answer_callback(cb_id, "🛡️ Spam Shield")
        if message_id:
            await edit_card(
                chat_id,
                message_id,
                render_noise_menu_card(),
                build_noise_menu_keyboard(),
            )
        return

    # ── Feature Toggles ──────────────────────────────────────────────────────
    if data == "tog:noise":
        STATE.filter_noise = not STATE.filter_noise
        STATE.save()
        await answer_callback(
            cb_id,
            f"🔇 Spam Filter {'ON' if STATE.filter_noise else 'OFF'}",
        )
        if message_id:
            # Refresh whichever card user tapped from
            current_txt = msg.get("text", "")
            if "SPAM & NOISE SHIELD" in current_txt or "𝐒𝐏𝐀𝐌" in current_txt:
                await edit_card(
                    chat_id,
                    message_id,
                    render_noise_menu_card(),
                    build_noise_menu_keyboard(),
                )
            else:
                await edit_card(
                    chat_id,
                    message_id,
                    render_dashboard_card(),
                    build_main_keyboard(),
                )
        return

    if data == "tog:pause":
        STATE.stream_paused = not STATE.stream_paused
        STATE.save()
        await answer_callback(
            cb_id,
            "⏸️ Console feed paused" if STATE.stream_paused else "▶️ Console feed resumed",
        )
        if message_id:
            await edit_card(chat_id, message_id, render_dashboard_card(), build_main_keyboard())
        return

    if data == "tog:autorestart":
        STATE.auto_restart = not STATE.auto_restart
        STATE.save()
        await answer_callback(
            cb_id,
            f"♻️ Auto-Restart {'ON' if STATE.auto_restart else 'OFF'}",
        )
        if message_id:
            await edit_card(chat_id, message_id, render_dashboard_card(), build_main_keyboard())
        return

    if data == "tog:stickers":
        STATE.stickers_enabled = not STATE.stickers_enabled
        STATE.save()
        await answer_callback(
            cb_id,
            f"🎨 Sticker Reactions {'ON' if STATE.stickers_enabled else 'OFF'}",
        )
        if message_id:
            await edit_card(chat_id, message_id, render_dashboard_card(), build_main_keyboard())
        return

    # ── Process Actions ──────────────────────────────────────────────────────
    if data == "act:stop":
        await answer_callback(cb_id, "🛑 Stopping process...")
        res_txt = await stop_script()
        await send_card(res_txt, reply_markup=build_main_keyboard())
        return

    if data == "act:restart":
        if not STATE.last_file:
            await answer_callback(cb_id, "⚠️ No previous script found", show_alert=True)
            return
        await answer_callback(cb_id, f"🔄 Restarting {STATE.last_file}...")
        ok, banner = await start_script(STATE.last_file)
        kb = build_running_banner_keyboard(STATE.last_file) if ok else build_main_keyboard()
        await send_card(banner, reply_markup=kb)
        return

    if data == "act:clearlogs":
        STATE.recent_logs.clear()
        STATE.lines_blocked_count = 0
        await answer_callback(cb_id, "🧹 Logs & counters cleared!")
        if message_id:
            await edit_card(chat_id, message_id, render_files_card(0), build_files_keyboard(0))
        return

    if data == "act:clearnoise":
        STATE.custom_noise.clear()
        STATE.save_custom_noise()
        await answer_callback(cb_id, "🧹 Custom spam keywords cleared!")
        if message_id:
            await edit_card(
                chat_id,
                message_id,
                render_noise_menu_card(),
                build_noise_menu_keyboard(),
            )
        return

    # ── Interactive Prompts ──────────────────────────────────────────────────
    if data == "prompt:stdin":
        if not STATE.is_running():
            await answer_callback(cb_id, "⚠️ Start a script first!", show_alert=True)
            return
        STATE.pending_action = "stdin"
        await answer_callback(cb_id, "⌨️ Type your input in chat")
        await send_card(
            "⌨️ <b>𝐒𝐄𝐍𝐃 𝐈𝐍𝐏𝐔𝐓 𝐓𝐎 𝐒𝐂𝐑𝐈𝐏𝐓</b>
"
            "Type your value (API ID, Hash, Phone, OTP, or Password) and send it.
"
            "<i>Your message will be piped to stdin and deleted automatically.</i>"
        )
        return

    if data == "prompt:addnoise":
        STATE.pending_action = "addnoise"
        await answer_callback(cb_id, "➕ Send keyword to block")
        await send_card(
            "🛡️ <b>𝐀𝐃𝐃 𝐒𝐏𝐀𝐌 𝐅𝐈𝐋𝐓𝐄𝐑 𝐊𝐄𝐘𝐖𝐎𝐑𝐃</b>
"
            "Send any text substring you want to block from console output.
"
            "<i>Example:</i> <code>Got difference for channel</code>"
        )
        return

    # ── File Specific Actions ────────────────────────────────────────────────
    if data.startswith("file:"):
        parts = data.split(":", 2)
        if len(parts) < 3:
            await answer_callback(cb_id, "Invalid file action")
            return
        action, fname = parts[1], sanitize_filename(parts[2])
        fpath = os.path.join(WORK_DIR, fname)

        if action == "info":
            if not os.path.isfile(fpath):
                await answer_callback(cb_id, "❌ File not found", show_alert=True)
                return
            st = os.stat(fpath)
            mtime = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            line_count = 0
            try:
                with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                    line_count = sum(1 for _ in f)
            except Exception:
                pass
            detail_card = (
                f"<code>{BANNER_TOP}</code>
"
                f"📄 <b>𝐅𝐈𝐋𝐄 𝐈𝐍𝐒𝐏𝐄𝐂𝐓𝐎𝐑</b>
"
                f"<code>{BANNER_MID}</code>
"
                f"🏷️ <b>Name:</b> <code>{html.escape(fname)}</code>
"
                f"📦 <b>Size:</b> <code>{format_bytes(st.st_size)}</code>  |  📏 <b>Lines:</b> <code>{line_count}</code>
"
                f"🕒 <b>Modified:</b> <code>{mtime}</code>
"
                f"<code>{BANNER_BOT}</code>"
            )
            await answer_callback(cb_id, f"📄 {fname}")
            if message_id:
                await edit_card(
                    chat_id,
                    message_id,
                    detail_card,
                    build_file_detail_keyboard(fname),
                )
            return

        if action == "run":
            await answer_callback(cb_id, f"▶️ Launching {fname}...")
            ok, banner = await start_script(fname)
            kb = build_running_banner_keyboard(fname) if ok else build_main_keyboard()
            await send_card(banner, reply_markup=kb)
            return

        if action == "view":
            if not os.path.isfile(fpath):
                await answer_callback(cb_id, "❌ File not found", show_alert=True)
                return
            await answer_callback(cb_id, "👁️ Loading preview...")
            try:
                with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                    preview = f.read(3200)
                await send_card(
                    f"👁️ <b>Preview:</b> <code>{html.escape(fname)}</code>
"
                    f"<pre>{html.escape(preview)}</pre>",
                    reply_markup=build_file_detail_keyboard(fname),
                )
            except Exception as exc:
                await send_card(f"❌ Could not read file: <code>{html.escape(str(exc))}</code>")
            return

        if action == "send":
            await answer_callback(cb_id, "📤 Uploading file...")
            sent = await upload_local_file(fpath, caption=f"📦 <code>{html.escape(fname)}</code>")
            if not sent:
                await send_card(f"❌ Failed to upload <code>{html.escape(fname)}</code>.")
            return

        if action == "askdel":
            await answer_callback(cb_id, "⚠️ Confirm deletion")
            if message_id:
                await edit_card(
                    chat_id,
                    message_id,
                    f"🗑️ <b>Delete</b> <code>{html.escape(fname)}</code>?
"
                    f"<i>This action cannot be undone.</i>",
                    build_confirm_delete_keyboard(fname),
                )
            return

        if action == "del":
            if STATE.is_running() and STATE.current_file == fname:
                await stop_script()
            try:
                os.remove(fpath)
                await send_sticker_or_graphic("trash")
                await answer_callback(cb_id, f"🗑️ Deleted {fname}")
                if message_id:
                    await edit_card(
                        chat_id,
                        message_id,
                        f"🗑️ <b>Deleted</b> <code>{html.escape(fname)}</code>.",
                        build_files_keyboard(0),
                    )
            except OSError as exc:
                await answer_callback(cb_id, f"❌ Error: {exc}", show_alert=True)
            return


# ==============================================================================
#  11. MESSAGE & COMMAND HANDLER
# ==============================================================================
HELP_TEXT = (
    f"<code>{BANNER_TOP}</code>
"
    f"⚡ <b>𝐓𝐄𝐑𝐌𝐈𝐍𝐀𝐋 𝐁𝐎𝐓 𝐏𝐑𝐎 — 𝐂𝐎𝐌𝐌𝐀𝐍𝐃𝐒</b>
"
    f"<code>{BANNER_MID}</code>
"
    f"• <b>Send any <code>.py</code> file</b> → Saved &amp; executed automatically
"
    f"• <b>Reply with text</b> → Sent directly to running script's <code>input()</code>
"
    f"<code>{DIVIDER_THIN}</code>
"
    f"🎛️ <code>/start</code> or <code>/menu</code> — Open Interactive Control Panel
"
    f"📂 <code>/files</code> — Browse, run &amp; delete saved scripts
"
    f"▶️ <code>/run &lt;file&gt;</code> — Start a specific script
"
    f"🛑 <code>/stop</code> — Stop currently running script
"
    f"🔄 <code>/restart</code> — Restart last executed script
"
    f"🗑️ <code>/del &lt;file&gt;</code> — Delete a script from workspace
"
    f"🔇 <code>/noise</code> — Toggle Telethon/log spam shield
"
    f"📊 <code>/stats</code> — View RAM, disk &amp; uptime metrics
"
    f"⌨️ <code>/in &lt;text&gt;</code> — Send text explicitly to stdin
"
    f"<code>{BANNER_BOT}</code>"
)


async def handle_message(msg: Dict[str, Any]) -> None:
    """Process incoming messages, documents, and slash commands from OWNER_ID."""
    if msg.get("from", {}).get("id") != OWNER_ID:
        return

    # 1. Handle uploaded files (.py auto-runs; other files saved cleanly)
    doc = msg.get("document")
    if doc:
        safe_name = sanitize_filename(doc.get("file_name", "uploaded.py"))
        dest_path = os.path.join(WORK_DIR, safe_name)
        ok = await download_telegram_file(doc["file_id"], dest_path)
        if not ok:
            await send_sticker_or_graphic("error")
            await send_card("❌ <b>Download failed</b> <i>(Telegram Bot API limit is 20 MB)</i>.")
            return

        if safe_name.endswith(".py"):
            await send_card(f"💾 <b>Saved</b> <code>{html.escape(safe_name)}</code> — launching...")
            launched, banner = await start_script(safe_name)
            kb = build_running_banner_keyboard(safe_name) if launched else build_main_keyboard()
            await send_card(banner, reply_markup=kb)
        else:
            await send_card(
                f"💾 <b>Saved</b> <code>{html.escape(safe_name)}</code> <i>(non-.py asset stored in /scripts)</i>.",
                reply_markup=build_files_keyboard(0),
            )
        return

    text: Optional[str] = msg.get("text")
    if not text:
        return

    # 2. Check if user is answering an interactive prompt (e.g., Add Spam Keyword)
    if STATE.pending_action == "addnoise" and not text.startswith("/"):
        STATE.pending_action = None
        keyword = text.strip()
        if keyword and keyword not in STATE.custom_noise:
            STATE.custom_noise.append(keyword)
            STATE.save_custom_noise()
        await send_card(
            f"🛡️ <b>Added spam filter rule:</b> <code>{html.escape(keyword)}</code>",
            reply_markup=build_noise_menu_keyboard(),
        )
        return

    # 3. Non-command plain text goes straight to running script's stdin
    if not text.startswith("/"):
        STATE.pending_action = None
        await send_stdin_input(msg, text)
        return

    # 4. Parse slash commands
    parts = text.split(None, 1)
    cmd = parts[0].split("@")[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if cmd in ("/start", "/menu", "/panel"):
        await send_card(render_dashboard_card(), reply_markup=build_main_keyboard())
    elif cmd == "/help":
        await send_card(HELP_TEXT, reply_markup=build_main_keyboard())
    elif cmd == "/files":
        await send_card(render_files_card(0), reply_markup=build_files_keyboard(0))
    elif cmd == "/stats":
        await send_card(render_stats_card(), reply_markup=build_back_home_keyboard())
    elif cmd == "/noise":
        if arg:
            if arg not in STATE.custom_noise:
                STATE.custom_noise.append(arg)
                STATE.save_custom_noise()
            await send_card(
                f"🛡️ <b>Added spam keyword:</b> <code>{html.escape(arg)}</code>",
                reply_markup=build_noise_menu_keyboard(),
            )
        else:
            STATE.filter_noise = not STATE.filter_noise
            STATE.save()
            await send_card(render_noise_menu_card(), reply_markup=build_noise_menu_keyboard())
    elif cmd == "/run":
        if not arg:
            await send_card("Usage: <code>/run &lt;filename.py&gt;</code>", reply_markup=build_files_keyboard(0))
            return
        ok, banner = await start_script(arg)
        kb = build_running_banner_keyboard(sanitize_filename(arg)) if ok else build_main_keyboard()
        await send_card(banner, reply_markup=kb)
    elif cmd == "/stop":
        res = await stop_script()
        await send_card(res, reply_markup=build_main_keyboard())
    elif cmd == "/restart":
        if not STATE.last_file:
            await send_card("⚠️ <b>No previous script to restart.</b>", reply_markup=build_files_keyboard(0))
            return
        ok, banner = await start_script(STATE.last_file)
        kb = build_running_banner_keyboard(STATE.last_file) if ok else build_main_keyboard()
        await send_card(banner, reply_markup=kb)
    elif cmd == "/del":
        if not arg:
            await send_card("Usage: <code>/del &lt;filename&gt;</code>", reply_markup=build_files_keyboard(0))
            return
        target = sanitize_filename(arg)
        fpath = os.path.join(WORK_DIR, target)
        if not os.path.isfile(fpath):
            await send_card(f"❌ <code>{html.escape(target)}</code> not found.")
            return
        if STATE.is_running() and STATE.current_file == target:
            await stop_script()
        os.remove(fpath)
        await send_sticker_or_graphic("trash")
        await send_card(f"🗑️ <b>Deleted</b> <code>{html.escape(target)}</code>.", reply_markup=build_files_keyboard(0))
    elif cmd == "/in":
        if not arg:
            await send_card("Usage: <code>/in &lt;text&gt;</code>")
            return
        await send_stdin_input(msg, arg)
    else:
        await send_card("❓ <b>Unknown command.</b> Tap below for options:", reply_markup=build_main_keyboard())


# ==============================================================================
#  12. LONG-POLLING ENGINE & RENDER WEB HEALTH SERVER
# ==============================================================================
async def register_bot_commands() -> None:
    """Register slash commands in Telegram's native blue menu button."""
    commands = [
        {"command": "start", "description": "🎛️ Open Interactive Control Panel"},
        {"command": "files", "description": "📂 Manage & run uploaded scripts"},
        {"command": "stop", "description": "🛑 Stop running script"},
        {"command": "restart", "description": "🔄 Restart last script"},
        {"command": "noise", "description": "🛡️ Toggle spam log filter"},
        {"command": "stats", "description": "📊 System RAM, Disk & Uptime"},
        {"command": "help", "description": "📖 Show full command guide"},
    ]
    await tg_call("setMyCommands", commands=commands)


async def polling_loop() -> None:
    """Continuous getUpdates loop handling both messages and inline button callbacks."""
    await tg_call("deleteWebhook", drop_pending_updates=True)
    offset = 0
    while True:
        data = await tg_call(
            "getUpdates",
            offset=offset,
            timeout=30,
            allowed_updates=["message", "callback_query"],
        )
        if not data.get("ok"):
            await asyncio.sleep(3)
            continue

        for update in data.get("result", []):
            offset = update["update_id"] + 1
            if "message" in update:
                try:
                    await handle_message(update["message"])
                except Exception as exc:
                    print(f"[handle_message] {exc}", flush=True)
            elif "callback_query" in update:
                try:
                    await handle_callback_query(update["callback_query"])
                except Exception as exc:
                    print(f"[handle_callback] {exc}", flush=True)


async def health_handler(_: web.Request) -> web.Response:
    """Lightweight HTTP endpoint so Render Web Service stays healthy."""
    status = f"RUNNING: {STATE.current_file}" if STATE.is_running() else "IDLE"
    return web.Response(text=f"Bot connected | {status}")


async def keepalive_pinger() -> None:
    """Self-ping RENDER_EXTERNAL_URL every 10 minutes if configured."""
    if not SELF_URL or http_session is None:
        return
    while True:
        await asyncio.sleep(600)
        try:
            async with http_session.get(f"{SELF_URL}/", timeout=ClientTimeout(total=15)):
                pass
        except Exception:
            pass


async def main() -> None:
    """Bootstrap state, web server, background workers, and Telegram polling."""
    global http_session
    STATE.load()
    http_session = ClientSession()

    app = web.Application()
    app.router.add_get("/", health_handler)
    app.router.add_get("/health", health_handler)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()

    me = await tg_call("getMe")
    if not me.get("ok"):
        print("Bot token invalid or revoked!", flush=True)
        return

    await register_bot_commands()
    asyncio.create_task(console_flusher())
    asyncio.create_task(keepalive_pinger())

    print("Bot connected", flush=True)
    await send_sticker_or_graphic("boot")
    await send_card(render_dashboard_card(), reply_markup=build_main_keyboard())

    await polling_loop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Shutting down...", flush=True)
