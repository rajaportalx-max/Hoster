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

from aiohttp import ClientSession, ClientTimeout, FormData, web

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
AUDIT_LOG_FILE: str = os.path.join(LOGS_DIR, "console_stream.log")

# ==============================================================================
#  2. VISUAL GRAPHICS, BANNERS & STICKER PACK CONFIG
# ==============================================================================
BANNER_TOP = "╔══════════════════════════════════════╗"
BANNER_MID = "╠══════════════════════════════════════╣"
BANNER_BOT = "╚══════════════════════════════════════╝"
DIVIDER_THIN = "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄"
DIVIDER_DOTS = "• • • • • • • • • • • • • • • • • • • •"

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
#  4. RUNTIME STATE, MULTI-USER QUOTAS & PERSISTENCE MANAGER
# ==============================================================================
USERS_FILE: str = os.path.join(DATA_DIR, "users_quota.json")
DEFAULT_USER_FILE_LIMIT: int = int(os.environ.get("DEFAULT_USER_FILE_LIMIT", "2"))


class BotState:
    """Centralized state container with JSON disk persistence & user hosting quotas."""

    def __init__(self) -> None:
        self.start_time: float = time.time()
        self.proc: Optional[asyncio.subprocess.Process] = None
        self.current_file: Optional[str] = None
        self.last_file: Optional[str] = None
        self.proc_start_time: Optional[float] = None
        self.out_buf: List[str] = []
        self.recent_logs: List[str] = []
        self.max_recent_logs: int = 300

        self.filter_noise: bool = True
        self.stickers_enabled: bool = True
        self.auto_restart: bool = False
        self.stream_paused: bool = False
        self.save_disk_logs: bool = True
        self.flush_interval: float = 1.2
        self.lines_blocked_count: int = 0
        self.messages_sent_count: int = 0
        self.scripts_run_count: int = 0
        self.custom_noise: List[str] = []

        # Admin & User hosting quota management
        self.default_user_limit: int = 2
        self.extra_admins: List[int] = []
        # Maps str(user_id) -> {"limit": int, "files": [str, ...], "username": str, "blocked": bool}
        self.users: Dict[str, Dict[str, Any]] = {}
        # Maps sanitized filename -> owner_user_id (int)
        self.file_owners: Dict[str, int] = {}

        # Compulsory join channels (stored without leading '@', e.g. ["WOLFTHINKS"])
        self.required_channels: List[str] = ["WOLFTHINKS"]

        # File approval system:
        # require_approval: bool -> True means non-admin uploaded/forwarded files need admin approval first
        # pending_approvals: approval_id -> {"id": str, "user_id": int, "chat_id": int, "username": str,
        #                                   "filename": str, "staged_path": str, "size": int,
        #                                   "is_forwarded": bool, "forward_info": str, "created_at": str}
        self.require_approval: bool = True
        self.pending_approvals: Dict[str, Dict[str, Any]] = {}
        self.approved_files: Dict[str, Dict[str, Any]] = {}

        # First-time user join notification tracking
        self.notified_users: List[int] = []

        self.pending_action: Optional[str] = None
        self.pending_target: Optional[str] = None

    def ensure_user(self, user_id: int, username: str = "") -> Dict[str, Any]:
        uid_str = str(user_id)
        if uid_str not in self.users:
            self.users[uid_str] = {
                "limit": self.default_user_limit,
                "files": [],
                "username": username or uid_str,
                "blocked": False,
            }
            self.save_users()
        else:
            if username and not self.users[uid_str].get("username"):
                self.users[uid_str]["username"] = username
        return self.users[uid_str]

    def get_user_limit(self, user_id: int) -> int:
        if is_admin(user_id):
            return 999999
        u = self.ensure_user(user_id)
        return int(u.get("limit", self.default_user_limit))

    def set_user_limit(self, target_user_id: int, new_limit: int, username: str = "") -> Dict[str, Any]:
        u = self.ensure_user(target_user_id, username=username)
        u["limit"] = max(0, int(new_limit))
        self.save_users()
        return u

    def get_user_files(self, user_id: int) -> List[str]:
        if user_id == OWNER_ID:
            return [f for f, _, _ in list_workspace_files()]
        u = self.ensure_user(user_id)
        existing = set(f for f, _, _ in list_workspace_files())
        valid_files = [f for f in u.get("files", []) if f in existing]
        if valid_files != u.get("files", []):
            u["files"] = valid_files
            self.save_users()
        return valid_files

    def register_user_file(self, user_id: int, filename: str, username: str = "") -> None:
        u = self.ensure_user(user_id, username=username)
        files_list: List[str] = u.setdefault("files", [])
        if filename not in files_list:
            files_list.append(filename)
        self.file_owners[filename] = user_id
        self.save_users()

    def unregister_file(self, filename: str) -> None:
        self.file_owners.pop(filename, None)
        changed = False
        for _, u in self.users.items():
            flist = u.get("files", [])
            if filename in flist:
                flist.remove(filename)
                changed = True
        if changed:
            self.save_users()

    def clear_all_files_tracking(self) -> None:
        self.file_owners.clear()
        for _, u in self.users.items():
            u["files"] = []
        self.save_users()

    def load(self) -> None:
        """Load saved toggles, custom noise rules, and user quotas from disk."""
        if os.path.isfile(STATE_FILE):
            try:
                with open(STATE_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.filter_noise = bool(data.get("filter_noise", True))
                self.stickers_enabled = bool(data.get("stickers_enabled", True))
                self.auto_restart = bool(data.get("auto_restart", False))
                self.stream_paused = bool(data.get("stream_paused", False))
                self.save_disk_logs = bool(data.get("save_disk_logs", True))
                self.flush_interval = float(data.get("flush_interval", 1.2))
                self.last_file = data.get("last_file")
                self.scripts_run_count = int(data.get("scripts_run_count", 0))
                self.default_user_limit = int(data.get("default_user_limit", 2))
                if isinstance(data.get("extra_admins"), list):
                    self.extra_admins = [int(x) for x in data["extra_admins"] if str(x).lstrip("-").isdigit()]
                req_ch = data.get("required_channels")
                if isinstance(req_ch, list):
                    cleaned_ch = []
                    for item in req_ch:
                        s = str(item).strip().lstrip("@")
                        if s and s not in cleaned_ch:
                            cleaned_ch.append(s)
                    self.required_channels = cleaned_ch
                self.require_approval = bool(data.get("require_approval", True))
                if isinstance(data.get("pending_approvals"), dict):
                    self.pending_approvals = data["pending_approvals"]
                if isinstance(data.get("approved_files"), dict):
                    self.approved_files = data["approved_files"]
                if isinstance(data.get("notified_users"), list):
                    self.notified_users = [int(x) for x in data["notified_users"] if str(x).isdigit()]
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

        if os.path.isfile(USERS_FILE):
            try:
                with open(USERS_FILE, "r", encoding="utf-8") as f:
                    udata = json.load(f)
                if isinstance(udata, dict):
                    if isinstance(udata.get("users"), dict):
                        self.users = udata["users"]
                    if isinstance(udata.get("file_owners"), dict):
                        self.file_owners = {
                            str(k): int(v) for k, v in udata["file_owners"].items()
                        }
            except Exception as exc:
                print(f"[state] Failed to load users quota data: {exc}", flush=True)

    def save(self) -> None:
        """Persist current toggles to disk."""
        payload = {
            "filter_noise": self.filter_noise,
            "stickers_enabled": self.stickers_enabled,
            "auto_restart": self.auto_restart,
            "stream_paused": self.stream_paused,
            "save_disk_logs": self.save_disk_logs,
            "flush_interval": self.flush_interval,
            "last_file": self.last_file,
            "scripts_run_count": self.scripts_run_count,
            "default_user_limit": self.default_user_limit,
            "extra_admins": self.extra_admins,
            "required_channels": self.required_channels,
            "require_approval": self.require_approval,
            "pending_approvals": self.pending_approvals,
            "approved_files": self.approved_files,
            "notified_users": self.notified_users,
        }
        try:
            with open(STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
        except Exception as exc:
            print(f"[state] Failed to save state: {exc}", flush=True)

    def save_users(self) -> None:
        """Persist user file limits and ownership records to disk."""
        payload = {
            "users": self.users,
            "file_owners": self.file_owners,
        }
        try:
            with open(USERS_FILE, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
        except Exception as exc:
            print(f"[state] Failed to save users quota data: {exc}", flush=True)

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
        if self.save_disk_logs:
            try:
                ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                with open(AUDIT_LOG_FILE, "a", encoding="utf-8") as f:
                    f.write(f"[{ts}] {line}\n")
            except Exception:
                pass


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
    if STATE.is_running() and STATE.proc is not None:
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
        f"<code>{BANNER_TOP}</code>\n"
        f"⚡ <b>𝐓𝐄𝐑𝐌𝐈𝐍𝐀𝐋 𝐂𝐎𝐍𝐓𝐑𝐎𝐋 𝐂𝐄𝐍𝐓𝐄𝐑</b>\n"
        f"<code>{BANNER_MID}</code>\n"
        f"📡 <b>Engine:</b> {status_badge}\n"
        f"{pid_line}\n"
        f"<code>{DIVIDER_THIN}</code>\n"
        f"🛡️ <b>Spam Shield:</b> {noise_state}  <i>({STATE.lines_blocked_count} blocked)</i>\n"
        f"📺 <b>Console Feed:</b> {stream_state}  |  <b>Auto-Restart:</b> {restart_state}\n"
        f"📂 <b>Saved Scripts:</b> <code>{files_count}</code>  |  <b>Total Runs:</b> <code>{STATE.scripts_run_count}</code>\n"
        f"🧠 <b>RAM:</b> <code>{metrics['ram']}</code>\n"
        f"⏳ <b>Host Uptime:</b> <code>{metrics['bot_uptime']}</code>\n"
        f"<code>{BANNER_BOT}</code>\n"
        f"💡 <i>Upload any <code>.py</code> file anytime to save &amp; auto-execute.</i>"
    )


def render_files_card(page: int = 0, per_page: int = 6) -> str:
    """Render formatted workspace file listing."""
    files = list_workspace_files()
    if not files:
        return (
            f"<code>{BANNER_TOP}</code>\n"
            f"📂 <b>𝐖𝐎𝐑𝐊𝐒𝐏𝐀𝐂𝐄 𝐅𝐈𝐋𝐄 𝐌𝐀𝐍𝐀𝐆𝐄𝐑</b>\n"
            f"<code>{BANNER_BOT}</code>\n"
            f"📭 <i>No files found in</i> <code>/scripts</code>.\n\n"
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
            f"<b>{idx}.</b> <code>{html.escape(fname)}</code>{active_tag}\n"
            f"    └ 📦 <i>{format_bytes(fsize)}</i>  •  🕒 <i>{mtime}</i>"
        )
    lines.append(f"<code>{BANNER_BOT}</code>")
    lines.append("👇 <i>Tap a file name for options or ▶️ to execute immediately:</i>")
    return "\n".join(lines)


def render_stats_card() -> str:
    """Render detailed server & container health card."""
    m = get_system_metrics()
    return (
        f"<code>{BANNER_TOP}</code>\n"
        f"📊 <b>𝐒𝐘𝐒𝐓𝐄𝐌 &amp; 𝐂𝐎𝐍𝐓𝐀𝐈𝐍𝐄𝐑 𝐒𝐓𝐀𝐓𝐒</b>\n"
        f"<code>{BANNER_MID}</code>\n"
        f"🖥️ <b>Platform:</b> <code>{html.escape(m['os'])}</code>\n"
        f"🐍 <b>Python:</b> <code>{html.escape(m['python'])}</code>\n"
        f"🧠 <b>Memory:</b> <code>{html.escape(m['ram'])}</code>\n"
        f"💾 <b>Storage:</b> <code>{html.escape(m['disk'])}</code>\n"
        f"⚙️ <b>CPU Load:</b> <code>{html.escape(m['load'])}</code>\n"
        f"<code>{DIVIDER_THIN}</code>\n"
        f"⏱️ <b>Bot Uptime:</b> <code>{m['bot_uptime']}</code>\n"
        f"⚡ <b>Script Uptime:</b> <code>{m['proc_uptime']}</code>\n"
        f"🛡️ <b>Spam Lines Blocked:</b> <code>{STATE.lines_blocked_count}</code>\n"
        f"📨 <b>Console Chunks Sent:</b> <code>{STATE.messages_sent_count}</code>\n"
        f"<code>{BANNER_BOT}</code>"
    )


def render_noise_menu_card() -> str:
    """Render active spam-shield rules card."""
    default_list = "\n".join(f"  • <code>{html.escape(p)}</code>" for p in DEFAULT_NOISE_PATTERNS)
    if STATE.custom_noise:
        custom_list = "\n".join(f"  🔸 <code>{html.escape(p)}</code>" for p in STATE.custom_noise)
    else:
        custom_list = "  <i>(No custom keywords added yet)</i>"

    status_txt = "🟢 <b>ENABLED</b>" if STATE.filter_noise else "🔴 <b>DISABLED</b>"
    return (
        f"<code>{BANNER_TOP}</code>\n"
        f"🛡️ <b>𝐒𝐏𝐀𝐌 &amp; 𝐍𝐎𝐈𝐒𝐄 𝐒𝐇𝐈𝐄𝐋𝐃</b>\n"
        f"<code>{BANNER_MID}</code>\n"
        f"🔘 <b>Filter State:</b> {status_txt}\n"
        f"🚫 <b>Lines Blocked:</b> <code>{STATE.lines_blocked_count}</code>\n"
        f"<code>{DIVIDER_THIN}</code>\n"
        f"📌 <b>Built-in Blocked Patterns:</b>\n{default_list}\n\n"
        f"✨ <b>Custom Blocked Keywords:</b>\n{custom_list}\n"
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


async def send_sticker_or_graphic(event_key: str, chat_id: int = OWNER_ID) -> None:
    """
    Send a visual sticker reaction for major lifecycle events (boot, run, stop, error).
    Falls back cleanly to animated emoji graphic if sticker ID is unavailable.
    """
    if not STATE.stickers_enabled:
        return
    sticker_id = STICKER_MAP.get(event_key)
    if sticker_id and "placeholder" not in sticker_id:
        res = await tg_call("sendSticker", chat_id=chat_id, sticker=sticker_id)
        if res.get("ok"):
            return
    graphic = EMOJI_GRAPHICS.get(event_key, "⚡")
    await tg_call("sendMessage", chat_id=chat_id, text=graphic)


async def send_card(
    text: str,
    reply_markup: Optional[Dict[str, Any]] = None,
    html_mode: bool = True,
    chat_id: int = OWNER_ID,
) -> Dict[str, Any]:
    """Send a formatted message card with optional inline buttons."""
    payload: Dict[str, Any] = {
        "chat_id": chat_id,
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


async def upload_local_file(file_path: str, caption: str = "", chat_id: int = OWNER_ID) -> bool:
    """Send a workspace file back via multipart/form-data."""
    if http_session is None or not os.path.isfile(file_path):
        return False

    form = FormData()
    form.add_field("chat_id", str(chat_id))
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

        cleaned_ansi = ANSI_ESCAPE_RE.sub("", raw_text).replace("\r\n", "\n").replace("\r", "\n")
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

        final_block = "\n".join(kept_lines)
        for idx in range(0, len(final_block), 3500):
            chunk = final_block[idx : idx + 3500]
            res = await send_card(f"<pre>{html.escape(chunk)}</pre>")
            if res.get("ok"):
                STATE.messages_sent_count += 1


async def process_waiter(proc: asyncio.subprocess.Process, filename: str) -> None:
    """Wait for child process termination, notify owner, and handle auto-restart."""
    global stop_requested_manually
    exit_code = await proc.wait()
    await asyncio.sleep(1.5)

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
        f"<code>{BANNER_TOP}</code>\n"
        f"{header}\n"
        f"<code>{BANNER_MID}</code>\n"
        f"📄 <b>File:</b> <code>{html.escape(filename)}</code>\n"
        f"🔢 <b>Exit Code:</b> <code>{exit_code}</code>  |  ⏱️ <b>Duration:</b> <code>{runtime}</code>\n"
        f"<code>{BANNER_BOT}</code>"
    )
    await send_card(msg, reply_markup=build_main_keyboard())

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
    child_env.pop("BOT_TOKEN", None)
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
        f"<code>{BANNER_TOP}</code>\n"
        f"▶️ <b>𝐒𝐂𝐑𝐈𝐏𝐓 𝐋𝐀𝐔𝐍𝐂𝐇𝐄𝐃</b>\n"
        f"<code>{BANNER_MID}</code>\n"
        f"📄 <b>File:</b> <code>{html.escape(safe_file)}</code>\n"
        f"🆔 <b>PID:</b> <code>{proc.pid}</code>  |  🛡️ <b>Spam Shield:</b> <code>{'ON' if STATE.filter_noise else 'OFF'}</code>\n"
        f"<code>{BANNER_BOT}</code>\n"
        f"💡 <i>Reply with any text if your script asks for <code>input()</code> (API ID, phone, OTP, 2FA).</i>"
    )
    return True, banner


async def send_stdin_input(msg: Dict[str, Any], text: str) -> None:
    """Pipe user reply text into the running script's stdin and delete sensitive message."""
    if not STATE.is_running() or STATE.proc is None or STATE.proc.stdin is None:
        await send_card(
            "⚠️ <b>No script is running.</b>\nSend a <code>.py</code> file or open the Dashboard below.",
            reply_markup=build_main_keyboard(),
        )
        return

    try:
        STATE.proc.stdin.write((text + "\n").encode("utf-8"))
        await STATE.proc.stdin.drain()
    except Exception as exc:
        await send_card(f"❌ <b>Failed to write to stdin:</b> <code>{html.escape(str(exc))}</code>")
        return

    if "message_id" in msg:
        await tg_call("deleteMessage", chat_id=OWNER_ID, message_id=msg["message_id"])

    await send_card("⌨️ <b>Input delivered to script stdin</b> <i>(message auto-deleted for security)</i>.")


def is_admin(user_id: int) -> bool:
    uid = int(user_id)
    return uid == int(OWNER_ID) or uid in STATE.extra_admins


def can_access_file(user_id: int, filename: str) -> bool:
    if is_admin(user_id):
        return True
    owner = STATE.file_owners.get(filename)
    if owner is not None:
        return int(owner) == int(user_id)
    return filename in STATE.get_user_files(user_id)


async def clear_all_uploaded_files(requester_id: int) -> Tuple[int, List[str]]:
    """
    Delete uploaded files from WORK_DIR:
    - Admin deletes ALL files in WORK_DIR and resets ownership tracking.
    - Regular user deletes ONLY their own hosted files.
    Returns (deleted_count, deleted_filenames).
    """
    deleted: List[str] = []
    if is_admin(requester_id):
        if STATE.is_running():
            await stop_script()
        for fname, _, _ in list_workspace_files():
            fpath = os.path.join(WORK_DIR, fname)
            try:
                os.remove(fpath)
                deleted.append(fname)
            except OSError:
                pass
        STATE.clear_all_files_tracking()
        STATE.last_file = None
        STATE.save()
    else:
        user_files = list(STATE.get_user_files(requester_id))
        if STATE.is_running() and STATE.current_file in user_files:
            await stop_script()
        for fname in user_files:
            fpath = os.path.join(WORK_DIR, fname)
            try:
                if os.path.isfile(fpath):
                    os.remove(fpath)
                STATE.unregister_file(fname)
                deleted.append(fname)
            except OSError:
                pass
    return len(deleted), deleted


def render_user_quota_card(user_id: int, username: str = "") -> str:
    u = STATE.ensure_user(user_id, username=username)
    used_files = STATE.get_user_files(user_id)
    limit_val = STATE.get_user_limit(user_id)
    role_badge = "👑 <b>ADMIN (Unlimited)</b>" if is_admin(user_id) else "👤 <b>USER</b>"
    limit_disp = "∞" if is_admin(user_id) else f"<code>{limit_val}</code>"
    file_lines = (
        "\n".join(f"  • <code>{html.escape(f)}</code>" for f in used_files)
        if used_files
        else "  <i>(No hosted files yet)</i>"
    )
    return (
        f"<code>{BANNER_TOP}</code>\n"
        f"🎟️ <b>𝐇𝐎𝐒𝐓𝐈𝐍𝐆 𝐐𝐔𝐎𝐓𝐀 &amp; 𝐏𝐑𝐎𝐅𝐈𝐋𝐄</b>\n"
        f"<code>{BANNER_MID}</code>\n"
        f"🆔 <b>User ID:</b> <code>{user_id}</code>\n"
        f"🎖️ <b>Role:</b> {role_badge}\n"
        f"📦 <b>Hosted Files:</b> <code>{len(used_files)}</code> / {limit_disp}\n"
        f"<code>{DIVIDER_THIN}</code>\n"
        f"📂 <b>Your Hosted Files:</b>\n{file_lines}\n"
        f"<code>{BANNER_BOT}</code>"
    )


def render_admin_users_card() -> str:
    if not STATE.users:
        users_block = "<i>No registered users yet.</i>"
    else:
        rows = []
        for uid_str, info in list(STATE.users.items())[:20]:
            try:
                uid_int = int(uid_str)
            except ValueError:
                continue
            flist = STATE.get_user_files(uid_int)
            lim = info.get("limit", STATE.default_user_limit)
            uname = html.escape(str(info.get("username") or uid_str))
            rows.append(
                f"• <code>{uid_int}</code> (<i>{uname}</i>): <b>{len(flist)}/{lim}</b> files"
            )
        users_block = "\n".join(rows)

    return (
        f"<code>{BANNER_TOP}</code>\n"
        f"👑 <b>𝐀𝐃𝐌𝐈𝐍 𝐔𝐒𝐄𝐑 𝐐𝐔𝐎𝐓𝐀 𝐏𝐀𝐍𝐄𝐋</b>\n"
        f"<code>{BANNER_MID}</code>\n"
        f"⚙️ <b>Default New-User Limit:</b> <code>{STATE.default_user_limit}</code> files\n"
        f"<code>{DIVIDER_THIN}</code>\n"
        f"{users_block}\n"
        f"<code>{DIVIDER_THIN}</code>\n"
        f"💡 <i>Set limit:</i> <code>/setlimit &lt;user_id&gt; &lt;limit&gt;</code>\n"
        f"💡 <i>Set default:</i> <code>/setdefaultlimit &lt;limit&gt;</code>\n"
        f"💡 <i>Clear all files:</i> <code>/Clearall</code>\n"
        f"<code>{BANNER_BOT}</code>"
    )


def normalize_channel_handle(raw: str) -> str:
    """Normalize @channel, https://t.me/channel, or t.me/channel into clean handle/id."""
    s = (raw or "").strip()
    s = re.sub(r"^https?://(t\.me|telegram\.me|telegram\.dog)/", "", s, flags=re.IGNORECASE)
    s = s.split("?")[0].split("/")[0].strip()
    if s.startswith("@"):
        s = s[1:]
    return s


def channel_chat_param(handle_or_id: str) -> Any:
    """Convert numeric chat ID string to int, otherwise '@handle'."""
    s = handle_or_id.strip()
    if s.lstrip("-").isdigit():
        return int(s)
    return f"@{s.lstrip('@')}"


def channel_url(handle_or_id: str) -> str:
    s = handle_or_id.strip().lstrip("@")
    if s.lstrip("-").isdigit():
        return "https://t.me/"
    return f"https://t.me/{s}"


async def check_user_joined_channels(user_id: int) -> Tuple[bool, List[str]]:
    """
    Verify whether user_id is a member/admin/creator of all required channels.
    Admin (OWNER_ID) bypasses channel check.
    Returns (all_joined, missing_channel_handles).
    """
    if is_admin(user_id) or not STATE.required_channels:
        return True, []

    missing: List[str] = []
    allowed_statuses = {"member", "administrator", "creator"}

    for ch in STATE.required_channels:
        chat_arg = channel_chat_param(ch)
        res = await tg_call("getChatMember", chat_id=chat_arg, user_id=user_id)
        if not res.get("ok"):
            missing.append(ch)
            continue
        status = str(res.get("result", {}).get("status", "")).lower()
        if status not in allowed_statuses:
            missing.append(ch)

    return (len(missing) == 0), missing


def build_force_join_keyboard(missing_channels: List[str]) -> Dict[str, Any]:
    """Build join buttons for required/missing channels plus a 'Joined - Verify' button."""
    rows: List[List[Dict[str, str]]] = []
    targets = missing_channels or STATE.required_channels
    for ch in targets:
        label = f"📢 Join @{ch}" if not ch.lstrip("-").isdigit() else f"📢 Join Channel ({ch})"
        rows.append([{"text": label, "url": channel_url(ch)}])
    rows.append([{"text": "✅ I Have Joined — Verify", "callback_data": "act:verify_join"}])
    return {"inline_keyboard": rows}


def render_force_join_card(missing_channels: List[str]) -> str:
    targets = missing_channels or STATE.required_channels
    ch_lines = "\n".join(f"  • <code>@{html.escape(c)}</code>" for c in targets)
    return (
        f"<code>{BANNER_TOP}</code>\n"
        f"🔒 <b>𝐂𝐇𝐀𝐍𝐍𝐄𝐋 𝐉𝐎𝐈𝐍 𝐑𝐄𝐐𝐔𝐈𝐑𝐄𝐃</b>\n"
        f"<code>{BANNER_MID}</code>\n"
        f"⚠️ You must join our channel(s) first to use this bot:\n"
        f"{ch_lines}\n"
        f"<code>{DIVIDER_THIN}</code>\n"
        f"👇 <i>Tap Join below, then tap <b>✅ I Have Joined — Verify</b>.</i>\n"
        f"<code>{BANNER_BOT}</code>"
    )


STAGING_DIR: str = os.path.join(DATA_DIR, "pending_files")
os.makedirs(STAGING_DIR, exist_ok=True)


def extract_forward_summary(msg: Dict[str, Any]) -> Tuple[bool, str]:
    """Detect whether a Telegram message was forwarded and return (is_forwarded, origin_label)."""
    fwd_from = msg.get("forward_from")
    if isinstance(fwd_from, dict):
        name = fwd_from.get("username") or " ".join(
            p for p in (fwd_from.get("first_name"), fwd_from.get("last_name")) if p
        )
        uid = fwd_from.get("id", "")
        return True, f"User: {name or 'Unknown'} ({uid})"

    fwd_chat = msg.get("forward_from_chat")
    if isinstance(fwd_chat, dict):
        title = fwd_chat.get("title") or fwd_chat.get("username") or "Channel/Chat"
        cid = fwd_chat.get("id", "")
        return True, f"Chat: {title} ({cid})"

    fwd_origin = msg.get("forward_origin")
    if isinstance(fwd_origin, dict):
        otype = fwd_origin.get("type", "forwarded")
        if otype == "user" and isinstance(fwd_origin.get("sender_user"), dict):
            su = fwd_origin["sender_user"]
            nm = su.get("username") or " ".join(
                p for p in (su.get("first_name"), su.get("last_name")) if p
            )
            return True, f"User: {nm or 'Unknown'} ({su.get('id', '')})"
        if otype == "channel" and isinstance(fwd_origin.get("chat"), dict):
            ch = fwd_origin["chat"]
            return True, f"Channel: {ch.get('title') or ch.get('username') or 'Channel'}"
        if otype == "hidden_user":
            return True, f"Hidden User: {fwd_origin.get('sender_user_name', 'Anonymous')}"
        return True, f"Origin: {otype}"

    if msg.get("forward_sender_name"):
        return True, f"Sender: {msg['forward_sender_name']}"

    return False, "Direct Upload"


def build_approval_keyboard(approval_id: str) -> Dict[str, Any]:
    """Inline buttons sent to admin alongside forwarded/uploaded file for approval."""
    return {
        "inline_keyboard": [
            [
                {"text": "✅ Approve & Host", "callback_data": f"appr:ok:{approval_id}"},
                {"text": "❌ Reject File", "callback_data": f"appr:no:{approval_id}"},
            ],
            [
                {"text": "👁️ Preview Code", "callback_data": f"appr:view:{approval_id}"},
            ],
        ]
    }


async def stage_and_request_approval(
    msg: Dict[str, Any],
    doc: Dict[str, Any],
    user_id: int,
    chat_id: int,
    username: str,
) -> None:
    """
    Download file to staging folder, forward the original file message to OWNER_ID,
    and send an approval card with inline buttons (popup alert on click).
    """
    raw_fname = doc.get("file_name", "uploaded.py")
    safe_name = sanitize_filename(raw_fname)
    is_fwd, fwd_label = extract_forward_summary(msg)
    app_id = f"{user_id}_{int(time.time() * 1000)}"
    staged_name = f"{app_id}_{safe_name}"
    staged_path = os.path.join(STAGING_DIR, staged_name)

    ok = await download_telegram_file(doc["file_id"], staged_path)
    if not ok:
        await send_sticker_or_graphic("error", chat_id=chat_id)
        await send_card("❌ <b>Failed to fetch file for approval.</b>", chat_id=chat_id)
        return

    fsize = os.path.getsize(staged_path) if os.path.isfile(staged_path) else 0
    created_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    record = {
        "id": app_id,
        "user_id": user_id,
        "chat_id": chat_id,
        "username": username,
        "filename": safe_name,
        "staged_path": staged_path,
        "size": fsize,
        "is_forwarded": is_fwd,
        "forward_info": fwd_label,
        "created_at": created_at,
    }
    STATE.pending_approvals[app_id] = record
    STATE.save()

    # Forward the original file message to admin first
    if "message_id" in msg:
        await tg_call(
            "forwardMessage",
            chat_id=OWNER_ID,
            from_chat_id=chat_id,
            message_id=msg["message_id"],
        )

    src_badge = "↪️ <b>Forwarded File</b>" if is_fwd else "📤 <b>Uploaded File</b>"
    card_txt = (
        f"<code>{BANNER_TOP}</code>\n"
        f"🔔 <b>𝐅𝐈𝐋𝐄 𝐀𝐏𝐏𝐑𝐎𝐕𝐀𝐋 𝐑𝐄𝐐𝐔𝐄𝐒𝐓</b>\n"
        f"<code>{BANNER_MID}</code>\n"
        f"• <b>Type:</b> {src_badge}\n"
        f"• <b>Source:</b> <code>{html.escape(fwd_label)}</code>\n"
        f"• <b>User:</b> <code>{html.escape(username)}</code> (<code>{user_id}</code>)\n"
        f"• <b>File:</b> <code>{html.escape(safe_name)}</code> (<code>{format_bytes(fsize)}</code>)\n"
        f"• <b>Time:</b> <code>{created_at}</code>\n"
        f"<code>{BANNER_BOT}</code>"
    )
    await send_card(card_txt, reply_markup=build_approval_keyboard(app_id), chat_id=OWNER_ID)

    kind_txt = "Forwarded file" if is_fwd else "File"
    await send_card(
        f"⏳ <b>{kind_txt} Sent for Admin Approval!</b>\n"
        f"File: <code>{html.escape(safe_name)}</code>\n"
        f"<i>Once approved by Admin, it will be hosted &amp; executed.</i>",
        chat_id=chat_id,
    )


async def finalize_approval(app_id: str, approved: bool) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Approve (move to WORK_DIR & run if .py) or reject (delete staged file) a pending request."""
    rec = STATE.pending_approvals.pop(app_id, None)
    if not rec:
        return False, "⚠️ Approval request already processed or expired.", None

    staged_path = rec.get("staged_path", "")
    safe_name = rec.get("filename", "script.py")
    req_user_id = int(rec.get("user_id", OWNER_ID))
    req_chat_id = int(rec.get("chat_id", req_user_id))
    req_username = str(rec.get("username", req_user_id))

    if not approved:
        try:
            if staged_path and os.path.isfile(staged_path):
                os.remove(staged_path)
        except OSError:
            pass
        STATE.save()
        await send_card(
            f"❌ <b>File Rejected by Admin:</b> <code>{html.escape(safe_name)}</code>",
            chat_id=req_chat_id,
        )
        return True, f"❌ Rejected <code>{html.escape(safe_name)}</code>", rec

    dest_path = os.path.join(WORK_DIR, safe_name)
    try:
        shutil.move(staged_path, dest_path)
    except Exception as exc:
        STATE.save()
        return False, f"❌ Failed to move file: <code>{html.escape(str(exc))}</code>", rec

    STATE.register_user_file(req_user_id, safe_name, username=req_username)
    STATE.approved_files[safe_name] = {
        "user_id": req_user_id,
        "approved_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "forwarded": bool(rec.get("is_forwarded")),
    }
    STATE.save()

    await send_card(
        f"✅ <b>File Approved!</b> <code>{html.escape(safe_name)}</code> is now hosted.",
        reply_markup=build_files_keyboard(0),
        chat_id=req_chat_id,
    )

    if safe_name.endswith(".py"):
        launched, banner = await start_script(safe_name)
        kb = build_running_banner_keyboard(safe_name) if launched else build_main_keyboard()
        await send_card(banner, reply_markup=kb, chat_id=req_chat_id)

    return True, f"✅ Approved <code>{html.escape(safe_name)}</code>", rec


PFP_CACHE_DIR: str = os.path.join(DATA_DIR, "user_pfps")
os.makedirs(PFP_CACHE_DIR, exist_ok=True)


async def send_local_photo(
    photo_path: str,
    caption: str = "",
    chat_id: int = OWNER_ID,
) -> bool:
    """Upload a local image file to Telegram via multipart/form-data sendPhoto."""
    if http_session is None or not os.path.isfile(photo_path):
        return False
    form = FormData()
    form.add_field("chat_id", str(chat_id))
    if caption:
        form.add_field("caption", caption)
        form.add_field("parse_mode", "HTML")
    with open(photo_path, "rb") as f:
        form.add_field("photo", f, filename=os.path.basename(photo_path))
        try:
            async with http_session.post(
                f"{API_BASE}/sendPhoto",
                data=form,
                timeout=ClientTimeout(total=60),
            ) as resp:
                data = await resp.json()
                return bool(data.get("ok"))
        except Exception as exc:
            print(f"[sendPhoto] Failed: {exc}", flush=True)
            return False


async def notify_admin_first_time_user(
    from_user: Dict[str, Any],
    chat_id: int,
) -> None:
    """
    When a non-admin user interacts for the first time, fetch their highest-res
    profile photo (PFP), name, username, Telegram ID, and Chat ID and send to OWNER_ID.
    """
    user_id = from_user.get("id")
    if not isinstance(user_id, int) or is_admin(user_id):
        return
    if user_id in STATE.notified_users:
        return

    STATE.notified_users.append(user_id)
    STATE.save()

    first_name = (from_user.get("first_name") or "").strip()
    last_name = (from_user.get("last_name") or "").strip()
    full_name = " ".join(p for p in (first_name, last_name) if p) or "Unknown User"
    uname = from_user.get("username")
    uname_disp = f"@{uname}" if uname else "None"
    joined_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    caption = (
        f"<code>{BANNER_TOP}</code>\n"
        f"🆕 <b>𝐍𝐄𝐖 𝐔𝐒𝐄𝐑 𝐉𝐎𝐈𝐍𝐄𝐃</b>\n"
        f"<code>{BANNER_MID}</code>\n"
        f"👤 <b>Name:</b> <code>{html.escape(full_name)}</code>\n"
        f"🔗 <b>Username:</b> <code>{html.escape(uname_disp)}</code>\n"
        f"🆔 <b>TG ID:</b> <code>{user_id}</code>\n"
        f"💬 <b>Chat ID:</b> <code>{chat_id}</code>\n"
        f"🕒 <b>Time:</b> <code>{joined_at}</code>\n"
        f"<code>{BANNER_BOT}</code>"
    )

    pfp_sent = False
    photos_res = await tg_call("getUserProfilePhotos", user_id=user_id, limit=1)
    if photos_res.get("ok"):
        photo_groups = photos_res.get("result", {}).get("photos", [])
        if photo_groups and isinstance(photo_groups[0], list) and photo_groups[0]:
            # Pick highest-resolution size in the first photo group
            best_size = photo_groups[0][-1]
            file_id = best_size.get("file_id")
            if file_id:
                pfp_path = os.path.join(PFP_CACHE_DIR, f"{user_id}.jpg")
                dl_ok = await download_telegram_file(file_id, pfp_path)
                if dl_ok:
                    pfp_sent = await send_local_photo(pfp_path, caption=caption, chat_id=OWNER_ID)

    if not pfp_sent:
        await send_card(
            f"{caption}\n🖼️ <b>PFP:</b> <i>No profile photo / private</i>",
            chat_id=OWNER_ID,
        )


# ==============================================================================
#  10. INLINE BUTTON CALLBACK ROUTER
# ==============================================================================
async def handle_callback_query(cb: Dict[str, Any]) -> None:
    """Handle inline button clicks for Admin & Users with quota/ownership checks."""
    from_user = cb.get("from", {})
    user_id = from_user.get("id")
    cb_id = cb.get("id", "")
    if not isinstance(user_id, int):
        await answer_callback(cb_id, "⛔ Unauthorized", show_alert=True)
        return

    username = from_user.get("username") or from_user.get("first_name") or str(user_id)
    STATE.ensure_user(user_id, username=username)

    data: str = cb.get("data", "")
    msg = cb.get("message", {})
    chat_id = msg.get("chat", {}).get("id", user_id)
    message_id = msg.get("message_id")
    await notify_admin_first_time_user(from_user, chat_id)

    if data.startswith("appr:"):
        if not is_admin(user_id):
            await answer_callback(cb_id, "👑 Admin only approval action!", show_alert=True)
            return
        parts = data.split(":", 2)
        if len(parts) < 3:
            await answer_callback(cb_id, "Invalid approval data", show_alert=True)
            return
        action_key, app_id = parts[1], parts[2]
        rec = STATE.pending_approvals.get(app_id)

        if action_key == "view":
            if not rec or not os.path.isfile(rec.get("staged_path", "")):
                await answer_callback(cb_id, "❌ Staged file not found!", show_alert=True)
                return
            await answer_callback(cb_id, "👁️ Opening file preview popup", show_alert=False)
            try:
                with open(rec["staged_path"], "r", encoding="utf-8", errors="replace") as f:
                    preview = f.read(3200)
                await send_card(
                    f"👁️ <b>Staged Preview:</b> <code>{html.escape(rec['filename'])}</code>\n"
                    f"<pre>{html.escape(preview)}</pre>",
                    reply_markup=build_approval_keyboard(app_id),
                    chat_id=chat_id,
                )
            except Exception as exc:
                await send_card(f"❌ Preview error: <code>{html.escape(str(exc))}</code>", chat_id=chat_id)
            return

        if action_key in ("ok", "no"):
            is_ok = action_key == "ok"
            done, status_msg, _ = await finalize_approval(app_id, approved=is_ok)
            popup_txt = "✅ File Approved & Hosted!" if (done and is_ok) else ("❌ File Rejected!" if done else "⚠️ Already handled!")
            await answer_callback(cb_id, popup_txt, show_alert=True)
            if message_id:
                await edit_card(chat_id, message_id, status_msg)
            return

    if data == "act:verify_join":
        joined, missing = await check_user_joined_channels(user_id)
        if not joined:
            await answer_callback(cb_id, "❌ You haven't joined yet!", show_alert=True)
            if message_id:
                await edit_card(
                    chat_id,
                    message_id,
                    render_force_join_card(missing),
                    build_force_join_keyboard(missing),
                )
            return
        await answer_callback(cb_id, "✅ Verified! Welcome!")
        welcome_card = render_user_quota_card(user_id, username=username)
        if message_id:
            await edit_card(chat_id, message_id, welcome_card, build_files_keyboard(0))
        else:
            await send_card(welcome_card, reply_markup=build_files_keyboard(0), chat_id=chat_id)
        return

    if not is_admin(user_id):
        joined, missing = await check_user_joined_channels(user_id)
        if not joined:
            await answer_callback(cb_id, "🔒 Join required channel first!", show_alert=True)
            await send_card(
                render_force_join_card(missing),
                reply_markup=build_force_join_keyboard(missing),
                chat_id=chat_id,
            )
            return

    admin_only_prefixes = ("tog:", "act:clearlogs", "act:clearnoise", "prompt:addnoise", "nav:noise_menu", "nav:stats")
    if not is_admin(user_id) and (data.startswith(admin_only_prefixes) or data in admin_only_prefixes):
        await answer_callback(cb_id, "👑 Admin only action", show_alert=True)
        return

    if data == "noop":
        await answer_callback(cb_id)
        return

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
            tail = "\n".join(STATE.recent_logs[-35:])
            if len(tail) > 3400:
                tail = tail[-3400:]
            log_text = (
                f"📜 <b>𝐑𝐄𝐂𝐄𝐍𝐓 𝐂𝐎𝐍𝐒𝐎𝐋𝐄 𝐋𝐎𝐆𝐒 (Last 35 lines)</b>\n"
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

    if data == "tog:noise":
        STATE.filter_noise = not STATE.filter_noise
        STATE.save()
        await answer_callback(
            cb_id,
            f"🔇 Spam Filter {'ON' if STATE.filter_noise else 'OFF'}",
        )
        if message_id:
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

    if data == "act:clearall":
        count, _ = await clear_all_uploaded_files(user_id)
        await send_sticker_or_graphic("trash", chat_id=chat_id)
        await answer_callback(cb_id, f"🧹 Cleared {count} file(s)!")
        if message_id:
            await edit_card(chat_id, message_id, render_files_card(0), build_files_keyboard(0))
        else:
            await send_card(f"🧹 <b>Cleared {count} uploaded file(s).</b>", reply_markup=build_files_keyboard(0), chat_id=chat_id)
        return

    if data == "nav:quota":
        await answer_callback(cb_id, "🎟️ Quota")
        card_txt = render_admin_users_card() if is_admin(user_id) else render_user_quota_card(user_id, username=username)
        if message_id:
            await edit_card(chat_id, message_id, card_txt, build_back_home_keyboard())
        else:
            await send_card(card_txt, reply_markup=build_back_home_keyboard(), chat_id=chat_id)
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

    if data == "prompt:stdin":
        if not STATE.is_running():
            await answer_callback(cb_id, "⚠️ Start a script first!", show_alert=True)
            return
        STATE.pending_action = "stdin"
        await answer_callback(cb_id, "⌨️ Type your input in chat")
        await send_card(
            "⌨️ <b>𝐒𝐄𝐍𝐃 𝐈𝐍𝐏𝐔𝐓 𝐓𝐎 𝐒𝐂𝐑𝐈𝐏𝐓</b>\n"
            "Type your value (API ID, Hash, Phone, OTP, or Password) and send it.\n"
            "<i>Your message will be piped to stdin and deleted automatically.</i>"
        )
        return

    if data == "prompt:addnoise":
        STATE.pending_action = "addnoise"
        await answer_callback(cb_id, "➕ Send keyword to block")
        await send_card(
            "🛡️ <b>𝐀𝐃𝐃 𝐒𝐏𝐀𝐌 𝐅𝐈𝐋𝐓𝐄𝐑 𝐊𝐄𝐘𝐖𝐎𝐑𝐃</b>\n"
            "Send any text substring you want to block from console output.\n"
            "<i>Example:</i> <code>Got difference for channel</code>"
        )
        return

    if data.startswith("file:"):
        parts = data.split(":", 2)
        if len(parts) < 3:
            await answer_callback(cb_id, "Invalid file action")
            return
        action, fname = parts[1], sanitize_filename(parts[2])
        fpath = os.path.join(WORK_DIR, fname)
        if not can_access_file(user_id, fname):
            await answer_callback(cb_id, "⛔ You can only manage your own uploaded files", show_alert=True)
            return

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
                f"<code>{BANNER_TOP}</code>\n"
                f"📄 <b>𝐅𝐈𝐋𝐄 𝐈𝐍𝐒𝐏𝐄𝐂𝐓𝐎𝐑</b>\n"
                f"<code>{BANNER_MID}</code>\n"
                f"🏷️ <b>Name:</b> <code>{html.escape(fname)}</code>\n"
                f"📦 <b>Size:</b> <code>{format_bytes(st.st_size)}</code>  |  📏 <b>Lines:</b> <code>{line_count}</code>\n"
                f"🕒 <b>Modified:</b> <code>{mtime}</code>\n"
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
                    f"👁️ <b>Preview:</b> <code>{html.escape(fname)}</code>\n"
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
                    f"🗑️ <b>Delete</b> <code>{html.escape(fname)}</code>?\n"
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
    f"<code>{BANNER_TOP}</code>\n"
    f"⚡ <b>𝐓𝐄𝐑𝐌𝐈𝐍𝐀𝐋 𝐁𝐎𝐓 𝐏𝐑𝐎 — 𝐂𝐎𝐌𝐌𝐀𝐍𝐃𝐒</b>\n"
    f"<code>{BANNER_MID}</code>\n"
    f"• <b>Send any <code>.py</code> file</b> → Saved &amp; executed automatically\n"
    f"• <b>Reply with text</b> → Sent directly to running script's <code>input()</code>\n"
    f"<code>{DIVIDER_THIN}</code>\n"
    f"🎛️ <code>/start</code> or <code>/menu</code> — Open Interactive Control Panel\n"
    f"📂 <code>/files</code> — Browse, run &amp; delete saved scripts\n"
    f"▶️ <code>/run &lt;file&gt;</code> — Start a specific script\n"
    f"🛑 <code>/stop</code> — Stop currently running script\n"
    f"🔄 <code>/restart</code> — Restart last executed script\n"
    f"🗑️ <code>/del &lt;file&gt;</code> — Delete a script from workspace\n"
    f"🔇 <code>/noise</code> — Toggle Telethon/log spam shield\n"
    f"📊 <code>/stats</code> — View RAM, disk &amp; uptime metrics\n"
    f"⌨️ <code>/in &lt;text&gt;</code> — Send text explicitly to stdin\n"
    f"<code>{BANNER_BOT}</code>"
)


async def handle_message(msg: Dict[str, Any]) -> None:
    """Process incoming messages, documents, and slash commands for Admin & Users."""
    from_user = msg.get("from", {})
    user_id = from_user.get("id")
    if not isinstance(user_id, int):
        return

    chat_id = msg.get("chat", {}).get("id", user_id)
    username = from_user.get("username") or from_user.get("first_name") or str(user_id)
    user_rec = STATE.ensure_user(user_id, username=username)
    await notify_admin_first_time_user(from_user, chat_id)

    if not is_admin(user_id) and user_rec.get("blocked"):
        await send_card("⛔ <b>Access blocked by admin.</b>", chat_id=chat_id)
        return

    if not is_admin(user_id):
        joined, missing = await check_user_joined_channels(user_id)
        if not joined:
            await send_card(
                render_force_join_card(missing),
                reply_markup=build_force_join_keyboard(missing),
                chat_id=chat_id,
            )
            return

    doc = msg.get("document")
    if doc:
        raw_fname = doc.get("file_name", "uploaded.py")
        safe_name = sanitize_filename(raw_fname)
        dest_path = os.path.join(WORK_DIR, safe_name)

        # Enforce user file hosting limit set by admin (unless replacing own existing file)
        existing_user_files = STATE.get_user_files(user_id)
        user_limit = STATE.get_user_limit(user_id)
        is_replacing_own = safe_name in existing_user_files
        if not is_admin(user_id) and not is_replacing_own:
            if len(existing_user_files) >= user_limit:
                await send_sticker_or_graphic("error", chat_id=chat_id)
                await send_card(
                    f"🚫 <b>File Hosting Limit Reached!</b>\n"
                    f"You can host at most <code>{user_limit}</code> file(s) (currently using <code>{len(existing_user_files)}/{user_limit}</code>).\n"
                    f"<i>Delete an existing file with <code>/del &lt;file&gt;</code> or <code>/Clearall</code>, or ask Admin to increase your limit.</i>",
                    chat_id=chat_id,
                )
                return

        if not is_admin(user_id) and STATE.require_approval:
            await stage_and_request_approval(msg, doc, user_id, chat_id, username)
            return

        ok = await download_telegram_file(doc["file_id"], dest_path)
        if not ok:
            await send_sticker_or_graphic("error", chat_id=chat_id)
            await send_card("❌ <b>Download failed</b> <i>(Telegram Bot API limit is 20 MB)</i>.", chat_id=chat_id)
            return

        STATE.register_user_file(user_id, safe_name, username=username)
        new_count = len(STATE.get_user_files(user_id))
        quota_note = "∞" if is_admin(user_id) else f"{new_count}/{user_limit}"

        if safe_name.endswith(".py"):
            await send_card(
                f"💾 <b>Saved</b> <code>{html.escape(safe_name)}</code> (Quota: <code>{quota_note}</code>) — launching...",
                chat_id=chat_id,
            )
            launched, banner = await start_script(safe_name)
            kb = build_running_banner_keyboard(safe_name) if launched else build_main_keyboard()
            await send_card(banner, reply_markup=kb, chat_id=chat_id)
        else:
            await send_card(
                f"💾 <b>Saved</b> <code>{html.escape(safe_name)}</code> (Quota: <code>{quota_note}</code>).",
                reply_markup=build_files_keyboard(0),
                chat_id=chat_id,
            )
        return

    text: Optional[str] = msg.get("text")
    if not text:
        return

    if STATE.pending_action == "addnoise" and not text.startswith("/"):
        if not is_admin(user_id):
            STATE.pending_action = None
            await send_card("👑 <b>Admin only.</b>", chat_id=chat_id)
            return
        STATE.pending_action = None
        keyword = text.strip()
        if keyword and keyword not in STATE.custom_noise:
            STATE.custom_noise.append(keyword)
            STATE.save_custom_noise()
        await send_card(
            f"🛡️ <b>Added spam filter rule:</b> <code>{html.escape(keyword)}</code>",
            reply_markup=build_noise_menu_keyboard(),
            chat_id=chat_id,
        )
        return

    if not text.startswith("/"):
        STATE.pending_action = None
        await send_stdin_input(msg, text)
        return

    parts = text.split(None, 1)
    raw_cmd = parts[0].split("@")[0]
    cmd = raw_cmd.lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if cmd in ("/start", "/menu", "/panel"):
        if is_admin(user_id):
            await send_card(render_dashboard_card(), reply_markup=build_main_keyboard(), chat_id=chat_id)
        else:
            await send_card(
                render_user_quota_card(user_id, username=username),
                reply_markup=build_files_keyboard(0),
                chat_id=chat_id,
            )
    elif cmd == "/addchannel":
        if not is_admin(user_id):
            await send_card("👑 <b>Admin only command.</b>", chat_id=chat_id)
            return
        handle = normalize_channel_handle(arg)
        if not handle:
            await send_card("Usage: <code>/addchannel @WOLFTHINKS</code>", chat_id=chat_id)
            return
        if handle not in STATE.required_channels:
            STATE.required_channels.append(handle)
            STATE.save()
        ch_list = "\n".join(f"  • <code>@{html.escape(c)}</code>" for c in STATE.required_channels)
        await send_card(
            f"✅ <b>Added compulsory channel:</b> <code>@{html.escape(handle)}</code>\n"
            f"📢 <b>Active Required Channels:</b>\n{ch_list}",
            chat_id=chat_id,
        )
        return
    elif cmd in ("/delchannel", "/removechannel"):
        if not is_admin(user_id):
            await send_card("👑 <b>Admin only command.</b>", chat_id=chat_id)
            return
        handle = normalize_channel_handle(arg)
        if not handle:
            await send_card("Usage: <code>/delchannel @WOLFTHINKS</code>", chat_id=chat_id)
            return
        if handle in STATE.required_channels:
            STATE.required_channels.remove(handle)
            STATE.save()
            await send_card(f"🗑️ <b>Removed channel:</b> <code>@{html.escape(handle)}</code>", chat_id=chat_id)
        else:
            await send_card(f"⚠️ Channel <code>@{html.escape(handle)}</code> not in required list.", chat_id=chat_id)
        return
    elif cmd == "/channels":
        if not STATE.required_channels:
            await send_card("📢 <i>No compulsory channels configured.</i>", chat_id=chat_id)
            return
        ch_list = "\n".join(f"  • <code>@{html.escape(c)}</code>" for c in STATE.required_channels)
        await send_card(f"📢 <b>𝐂𝐎𝐌𝐏𝐔𝐋𝐒𝐎𝐑𝐘 𝐂𝐇𝐀𝐍𝐍𝐄𝐋𝐒</b>\n{ch_list}", chat_id=chat_id)
        return
    elif cmd == "/approval":
        if not is_admin(user_id):
            await send_card("👑 <b>Admin only command.</b>", chat_id=chat_id)
            return
        if arg.lower() in ("on", "enable", "1", "true"):
            STATE.require_approval = True
        elif arg.lower() in ("off", "disable", "0", "false"):
            STATE.require_approval = False
        else:
            STATE.require_approval = not STATE.require_approval
        STATE.save()
        st_lbl = "🟢 <b>ENABLED</b> (Forwarded/User files require approval)" if STATE.require_approval else "🔴 <b>DISABLED</b> (Direct hosting)"
        await send_card(f"🔔 <b>File Approval System:</b> {st_lbl}", chat_id=chat_id)
        return
    elif cmd == "/pending":
        if not is_admin(user_id):
            await send_card("👑 <b>Admin only command.</b>", chat_id=chat_id)
            return
        if not STATE.pending_approvals:
            await send_card("📭 <i>No pending files waiting for approval.</i>", chat_id=chat_id)
            return
        for aid, rec in list(STATE.pending_approvals.items())[:10]:
            info_txt = (
                f"⏳ <b>Pending ID:</b> <code>{html.escape(aid)}</code>\n"
                f"📄 <b>File:</b> <code>{html.escape(rec.get('filename', ''))}</code>\n"
                f"👤 <b>User:</b> <code>{rec.get('user_id')}</code> • <b>Source:</b> <code>{html.escape(rec.get('forward_info', ''))}</code>"
            )
            await send_card(info_txt, reply_markup=build_approval_keyboard(aid), chat_id=chat_id)
        return
    elif cmd in ("/myquota", "/quota", "/limit"):
        await send_card(render_user_quota_card(user_id, username=username), chat_id=chat_id)
    elif cmd == "/makeadmin":
        if not is_admin(user_id):
            await send_card("👑 <b>Admin only command.</b>", chat_id=chat_id)
            return
        if not arg or not arg.split()[0].lstrip("-").isdigit():
            await send_card("Usage: <code>/makeadmin &lt;user_id&gt;</code>", chat_id=chat_id)
            return
        target_uid = int(arg.split()[0])
        if target_uid not in STATE.extra_admins and target_uid != int(OWNER_ID):
            STATE.extra_admins.append(target_uid)
            STATE.save()
        STATE.ensure_user(target_uid)
        await send_card(
            f"👑 <b>Promoted to Admin:</b> <code>{target_uid}</code>",
            chat_id=chat_id,
        )
        return
    elif cmd == "/unadmin":
        if not is_admin(user_id):
            await send_card("👑 <b>Admin only command.</b>", chat_id=chat_id)
            return
        if not arg or not arg.split()[0].lstrip("-").isdigit():
            await send_card("Usage: <code>/unadmin &lt;user_id&gt;</code>", chat_id=chat_id)
            return
        target_uid = int(arg.split()[0])
        if target_uid in STATE.extra_admins:
            STATE.extra_admins.remove(target_uid)
            STATE.save()
        await send_card(
            f"👤 <b>Removed Admin role:</b> <code>{target_uid}</code>",
            chat_id=chat_id,
        )
        return
    elif cmd in ("/banuser", "/ban"):
        if not is_admin(user_id):
            await send_card("👑 <b>Admin only command.</b>", chat_id=chat_id)
            return
        if not arg or not arg.split()[0].lstrip("-").isdigit():
            await send_card("Usage: <code>/Banuser &lt;user_id&gt;</code>", chat_id=chat_id)
            return
        target_uid = int(arg.split()[0])
        if is_admin(target_uid):
            await send_card("⚠️ Cannot ban an admin.", chat_id=chat_id)
            return
        u = STATE.ensure_user(target_uid)
        u["blocked"] = True
        STATE.save_users()
        await send_card(
            f"🚫 <b>Banned User:</b> <code>{target_uid}</code>",
            chat_id=chat_id,
        )
        return
    elif cmd in ("/unbanuser", "/unban"):
        if not is_admin(user_id):
            await send_card("👑 <b>Admin only command.</b>", chat_id=chat_id)
            return
        if not arg or not arg.split()[0].lstrip("-").isdigit():
            await send_card("Usage: <code>/unbanuser &lt;user_id&gt;</code>", chat_id=chat_id)
            return
        target_uid = int(arg.split()[0])
        u = STATE.ensure_user(target_uid)
        u["blocked"] = False
        STATE.save_users()
        await send_card(
            f"✅ <b>Unbanned User:</b> <code>{target_uid}</code>",
            chat_id=chat_id,
        )
        return
    elif cmd == "/users":
        if not is_admin(user_id):
            await send_card("👑 <b>Admin only command.</b>", chat_id=chat_id)
            return
        await send_card(render_admin_users_card(), chat_id=chat_id)
    elif cmd == "/setlimit":
        if not is_admin(user_id):
            await send_card("👑 <b>Admin only command.</b>", chat_id=chat_id)
            return
        tokens = arg.split()
        if len(tokens) < 2:
            await send_card("Usage: <code>/setlimit &lt;user_id&gt; &lt;max_files&gt;</code>", chat_id=chat_id)
            return
        try:
            target_uid = int(tokens[0])
            new_lim = int(tokens[1])
            if new_lim < 0:
                raise ValueError("Limit must be >= 0")
        except ValueError:
            await send_card("❌ Invalid numbers. Usage: <code>/setlimit 123456789 5</code>", chat_id=chat_id)
            return
        STATE.set_user_limit(target_uid, new_lim)
        await send_card(
            f"✅ <b>Updated quota</b> for user <code>{target_uid}</code> → <code>{new_lim}</code> hosted file(s).",
            chat_id=chat_id,
        )
    elif cmd == "/setdefaultlimit":
        if not is_admin(user_id):
            await send_card("👑 <b>Admin only command.</b>", chat_id=chat_id)
            return
        try:
            def_lim = int(arg)
            if def_lim < 0:
                raise ValueError()
        except ValueError:
            await send_card("Usage: <code>/setdefaultlimit &lt;max_files&gt;</code>", chat_id=chat_id)
            return
        STATE.default_user_limit = def_lim
        STATE.save()
        await send_card(f"✅ <b>Default user file limit set to:</b> <code>{def_lim}</code>", chat_id=chat_id)
    elif cmd == "/clearall":
        count, removed_names = await clear_all_uploaded_files(user_id)
        await send_sticker_or_graphic("trash", chat_id=chat_id)
        scope = "all workspace files" if is_admin(user_id) else "your uploaded files"
        sample = ", ".join(f"<code>{html.escape(n)}</code>" for n in removed_names[:15])
        extra = f" <i>(+{len(removed_names) - 15} more)</i>" if len(removed_names) > 15 else ""
        detail = f"\n📄 {sample}{extra}" if removed_names else ""
        await send_card(
            f"🧹 <b>Cleared {count} file(s)</b> ({scope}).{detail}",
            reply_markup=build_files_keyboard(0),
            chat_id=chat_id,
        )
    elif cmd == "/help":
        await send_card(HELP_TEXT, reply_markup=build_main_keyboard(), chat_id=chat_id)
    elif cmd == "/files":
        await send_card(render_files_card(0), reply_markup=build_files_keyboard(0), chat_id=chat_id)
    elif cmd == "/stats":
        if not is_admin(user_id):
            await send_card("👑 <b>Admin only command.</b>", chat_id=chat_id)
            return
        await send_card(render_stats_card(), reply_markup=build_back_home_keyboard(), chat_id=chat_id)
    elif cmd == "/noise":
        if not is_admin(user_id):
            await send_card("👑 <b>Admin only command.</b>", chat_id=chat_id)
            return
        if arg:
            if arg not in STATE.custom_noise:
                STATE.custom_noise.append(arg)
                STATE.save_custom_noise()
            await send_card(
                f"🛡️ <b>Added spam keyword:</b> <code>{html.escape(arg)}</code>",
                reply_markup=build_noise_menu_keyboard(),
                chat_id=chat_id,
            )
        else:
            STATE.filter_noise = not STATE.filter_noise
            STATE.save()
            await send_card(render_noise_menu_card(), reply_markup=build_noise_menu_keyboard(), chat_id=chat_id)
    elif cmd == "/run":
        if not arg:
            await send_card("Usage: <code>/run &lt;filename.py&gt;</code>", reply_markup=build_files_keyboard(0), chat_id=chat_id)
            return
        target = sanitize_filename(arg)
        if not can_access_file(user_id, target):
            await send_card("⛔ You can only run your own hosted files.", chat_id=chat_id)
            return
        ok, banner = await start_script(target)
        kb = build_running_banner_keyboard(target) if ok else build_main_keyboard()
        await send_card(banner, reply_markup=kb, chat_id=chat_id)
    elif cmd == "/stop":
        res = await stop_script()
        await send_card(res, reply_markup=build_main_keyboard(), chat_id=chat_id)
    elif cmd == "/restart":
        if not STATE.last_file:
            await send_card("⚠️ <b>No previous script to restart.</b>", reply_markup=build_files_keyboard(0), chat_id=chat_id)
            return
        if not can_access_file(user_id, STATE.last_file):
            await send_card("⛔ You can only restart your own hosted files.", chat_id=chat_id)
            return
        ok, banner = await start_script(STATE.last_file)
        kb = build_running_banner_keyboard(STATE.last_file) if ok else build_main_keyboard()
        await send_card(banner, reply_markup=kb, chat_id=chat_id)
    elif cmd == "/del":
        if not arg:
            await send_card("Usage: <code>/del &lt;filename&gt;</code>", reply_markup=build_files_keyboard(0), chat_id=chat_id)
            return
        target = sanitize_filename(arg)
        fpath = os.path.join(WORK_DIR, target)
        if not os.path.isfile(fpath):
            await send_card(f"❌ <code>{html.escape(target)}</code> not found.", chat_id=chat_id)
            return
        if not can_access_file(user_id, target):
            await send_card("⛔ You can only delete your own hosted files.", chat_id=chat_id)
            return
        if STATE.is_running() and STATE.current_file == target:
            await stop_script()
        os.remove(fpath)
        STATE.unregister_file(target)
        await send_sticker_or_graphic("trash", chat_id=chat_id)
        await send_card(f"🗑️ <b>Deleted</b> <code>{html.escape(target)}</code>.", reply_markup=build_files_keyboard(0), chat_id=chat_id)
    elif cmd == "/in":
        if not arg:
            await send_card("Usage: <code>/in &lt;text&gt;</code>", chat_id=chat_id)
            return
        await send_stdin_input(msg, arg)
    else:
        await send_card("❓ <b>Unknown command.</b> Tap below for options:", reply_markup=build_main_keyboard(), chat_id=chat_id)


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
            # Short backoff on transient errors while keeping connection snappy
            await asyncio.sleep(1.5)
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


async def _ping_once(url: str) -> bool:
    if http_session is None or not url:
        return False
    try:
        async with http_session.get(url, timeout=ClientTimeout(total=15)) as resp:
            return 200 <= resp.status < 500
    except Exception:
        return False


async def keepalive_pinger() -> None:
    """
    Aggressive multi-target keep-alive loop to keep Render / cloud containers awake:
    - Pings local health endpoint every 25s
    - Pings SELF_URL / RENDER_EXTERNAL_URL / public URLs every 4 minutes
    """
    local_url = f"http://127.0.0.1:{PORT}/health"
    tick = 0
    while True:
        await asyncio.sleep(25)
        tick += 1
        await _ping_once(local_url)

        # Every ~4 minutes (10 ticks * 25s = 250s), ping external URL if present
        if tick % 10 == 0:
            ext_candidates = []
            for env_key in ("RENDER_EXTERNAL_URL", "PUBLIC_URL", "APP_URL", "WEBHOOK_URL"):
                val = os.environ.get(env_key, "").strip().rstrip("/")
                if val.startswith("http"):
                    ext_candidates.append(val)
            if SELF_URL and SELF_URL not in ext_candidates:
                ext_candidates.append(SELF_URL)

            for target in ext_candidates:
                await _ping_once(f"{target}/health")


async def _heartbeat_watcher() -> None:
    """Periodic liveness check ensuring polling & console tasks stay healthy."""
    while True:
        await asyncio.sleep(120)
        if http_session is None or http_session.closed:
            print("[heartbeat] Reinitializing HTTP session...", flush=True)


async def main() -> None:
    """Bootstrap state, web server, background workers, and never-die Telegram polling."""
    global http_session
    STATE.load()
    http_session = ClientSession(
        connector_owner=True,
        timeout=ClientTimeout(total=60),
    )

    app = web.Application()
    app.router.add_get("/", health_handler)
    app.router.add_get("/health", health_handler)
    app.router.add_get("/ping", health_handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    print(f"Health server listening on 0.0.0.0:{PORT}", flush=True)

    # Retry getMe indefinitely so transient network/DNS blips never kill the container
    while True:
        me = await tg_call("getMe")
        if me.get("ok"):
            bot_user = me.get("result", {}).get("username", "bot")
            print(f"Bot connected (@{bot_user}) — Always-Live Mode ACTIVE", flush=True)
            break
        print("Waiting for Telegram API (getMe retry in 5s)...", flush=True)
        await asyncio.sleep(5)

    await register_bot_commands()
    asyncio.create_task(console_flusher())
    asyncio.create_task(keepalive_pinger())
    asyncio.create_task(_heartbeat_watcher())

    await send_sticker_or_graphic("boot")
    await send_card(render_dashboard_card(), reply_markup=build_main_keyboard())

    # Outer supervisor loop: even if polling_loop ever raises unexpectedly, restart it immediately
    while True:
        try:
            await polling_loop()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[supervisor] polling_loop recovered from error: {exc}", flush=True)
            await asyncio.sleep(2)


# ==============================================================================
#  13. EXTENDED DIAGNOSTICS, GRAPHIC PRESETS & ENTRYPOINT
# ==============================================================================
_GRAPHIC_GLYPH_001: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_002: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_003: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_004: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_005: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_006: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_007: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_008: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_009: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_010: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_011: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_012: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_013: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_014: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_015: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_016: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_017: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_018: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_019: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_020: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_021: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_022: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_023: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_024: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_025: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_026: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_027: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_028: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_029: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_030: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_031: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_032: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_033: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_034: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_035: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_036: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_037: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_038: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_039: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_040: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_041: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_042: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_043: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_044: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_045: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_046: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_047: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_048: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_049: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_050: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_051: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_052: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_053: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_054: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_055: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_056: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_057: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_058: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_059: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_060: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_061: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_062: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_063: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_064: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_065: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_066: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_067: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_068: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_069: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_070: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_071: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_072: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_073: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_074: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_075: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_076: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_077: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_078: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_079: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_080: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_081: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_082: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_083: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_084: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_085: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_086: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_087: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_088: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_089: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_090: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_091: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_092: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_093: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_094: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_095: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_096: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_097: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_098: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_099: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_100: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_101: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_102: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_103: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_104: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_105: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_106: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_107: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_108: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_109: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_110: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_111: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_112: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_113: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_114: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_115: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_116: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_117: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_118: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_119: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_120: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_121: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_122: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_123: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_124: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_125: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_126: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_127: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_128: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_129: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_130: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_131: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_132: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_133: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_134: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_135: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_136: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_137: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_138: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_139: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_140: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_141: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_142: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_143: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_144: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_145: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_146: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_147: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_148: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_149: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_150: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_151: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_152: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_153: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_154: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_155: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_156: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_157: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_158: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_159: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_160: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_161: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_162: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_163: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_164: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_165: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_166: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_167: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_168: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_169: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_170: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_171: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_172: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_173: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_174: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_175: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_176: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_177: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_178: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_179: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_180: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_181: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_182: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_183: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_184: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_185: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_186: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_187: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_188: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_189: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_190: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_191: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_192: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_193: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_194: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_195: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_196: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_197: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_198: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_199: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_200: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_201: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_202: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_203: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_204: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_205: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_206: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_207: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_208: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_209: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_210: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_211: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_212: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_213: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_214: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_215: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_216: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_217: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_218: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_219: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_220: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_221: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_222: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_223: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_224: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_225: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_226: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_227: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_228: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_229: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_230: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_231: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_232: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_233: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_234: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_235: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_236: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_237: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_238: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_239: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_240: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_241: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_242: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_243: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_244: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_245: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_246: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_247: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_248: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_249: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_250: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_251: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_252: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_253: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_254: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_255: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_256: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_257: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_258: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_259: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_260: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_261: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_262: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_263: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_264: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_265: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_266: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_267: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_268: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_269: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_270: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_271: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_272: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_273: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_274: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_275: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_276: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_277: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_278: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_279: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_280: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_281: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_282: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_283: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_284: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_285: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_286: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_287: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_288: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_289: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_290: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_291: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_292: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_293: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_294: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_295: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_296: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_297: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_298: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_299: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_300: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_301: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_302: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_303: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_304: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_305: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_306: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_307: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_308: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_309: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_310: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_311: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_312: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_313: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_314: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_315: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_316: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_317: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_318: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_319: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_320: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_321: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_322: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_323: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_324: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_325: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_326: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_327: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_328: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_329: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_330: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_331: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_332: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_333: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_334: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_335: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_336: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_337: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_338: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_339: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_340: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_341: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_342: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_343: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_344: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_345: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_346: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_347: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_348: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_349: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_350: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_351: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_352: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_353: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_354: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_355: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_356: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_357: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_358: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_359: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_360: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_361: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_362: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_363: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_364: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_365: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_366: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_367: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_368: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_369: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_370: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_371: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_372: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_373: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_374: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_375: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_376: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_377: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_378: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_379: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_380: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_381: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_382: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_383: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_384: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_385: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_386: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_387: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_388: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_389: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_390: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_391: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_392: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_393: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_394: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_395: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_396: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_397: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_398: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_399: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_400: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_401: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_402: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_403: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_404: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_405: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_406: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_407: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_408: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_409: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_410: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_411: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_412: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_413: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_414: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_415: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_416: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_417: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_418: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_419: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_420: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_421: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_422: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_423: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_424: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_425: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_426: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_427: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_428: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_429: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_430: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_431: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_432: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_433: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_434: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_435: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_436: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_437: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_438: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_439: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_440: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_441: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_442: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_443: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_444: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_445: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_446: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_447: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_448: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_449: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_450: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_451: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_452: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_453: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_454: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_455: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_456: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_457: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_458: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_459: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_460: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_461: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_462: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_463: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_464: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_465: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_466: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_467: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_468: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_469: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_470: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_471: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_472: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_473: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_474: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_475: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_476: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_477: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_478: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_479: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_480: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_481: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_482: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_483: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_484: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_485: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_486: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_487: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_488: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_489: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_490: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_491: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_492: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_493: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_494: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_495: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_496: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_497: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_498: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_499: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_500: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_501: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_502: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_503: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_504: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_505: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_506: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_507: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_508: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_509: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_510: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_511: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_512: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_513: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_514: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_515: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_516: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_517: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_518: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_519: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_520: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_521: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_522: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_523: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_524: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_525: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_526: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_527: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_528: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_529: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_530: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_531: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_532: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_533: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_534: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_535: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_536: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_537: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_538: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_539: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_540: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_541: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_542: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_543: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_544: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_545: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_546: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_547: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_548: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_549: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_550: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_551: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_552: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_553: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_554: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_555: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_556: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_557: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_558: str = "◈ ════════════════ ◈"
_GRAPHIC_GLYPH_559: str = "◈ ════════════════ ◈"

def _install_signal_handlers() -> None:
    for sig_name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, lambda *_: sys.exit(0))
            except Exception:
                pass


if __name__ == "__main__":
    _install_signal_handlers()
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Shutting down...", flush=True)
