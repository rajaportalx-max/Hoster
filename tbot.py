# Telegram Terminal Bot for Render  (token + chat id built in)
#
# Render terminal shows only:  "Bot connected"
# Your Telegram bot IS the terminal:
#   • Send any .py file → saved and run
#   • Output (stdout/stderr) comes back in chat
#   • When the script calls input() — API ID, API HASH, phone, OTP, 2FA password —
#     just type the answer in the chat; your next message goes to the script's stdin
#
# Uses the plain Telegram Bot API (no API ID/HASH needed for this bot itself).
# Env vars are optional — the values below are used if env vars are not set.
#
# Commands (owner only):
#   /start  /files  /run <file>  /stop  /restart  /del <file>  /in <text>

import asyncio
import html
import os
import re
import sys
import time

from aiohttp import ClientSession, ClientTimeout, web

# ── BUILT-IN CONFIG ──────────────────────────────────────────────
BOT_TOKEN = os.environ.get("BOT_TOKEN", "9284290549:AAEYqul5fURbICC5zRlArxqZ5FVNbn7uwI8")
OWNER_ID = int(os.environ.get("OWNER_ID", "8838838354"))
# ─────────────────────────────────────────────────────────────────

PORT = int(os.environ.get("PORT", "10000"))
SELF_URL = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
API = f"https://api.telegram.org/bot{BOT_TOKEN}"
FILE_API = f"https://api.telegram.org/file/bot{BOT_TOKEN}"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WORK_DIR = os.path.join(BASE_DIR, "scripts")
os.makedirs(WORK_DIR, exist_ok=True)

http: ClientSession = None  # created in main()
proc = None
current_file = None
last_file = None
out_buf: list = []
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


# ── Bot API helpers ──────────────────────────────────────────────
async def call(method: str, **params):
    try:
        async with http.post(f"{API}/{method}", json=params,
                             timeout=ClientTimeout(total=60)) as r:
            data = await r.json()
            if not data.get("ok"):
                if data.get("error_code") == 429:
                    await asyncio.sleep(data.get("parameters", {}).get("retry_after", 3) + 1)
                    return await call(method, **params)
                print(f"[api] {method}: {data.get('description')}", flush=True)
            return data
    except Exception as e:
        print(f"[api] {method} failed: {e}", flush=True)
        return {"ok": False}


async def say(text: str, html_mode: bool = True):
    return await call("sendMessage", chat_id=OWNER_ID, text=text,
                      **({"parse_mode": "HTML"} if html_mode else {}))


async def download(file_id: str, dest: str) -> bool:
    info = await call("getFile", file_id=file_id)
    if not info.get("ok"):
        return False
    url = f"{FILE_API}/{info['result']['file_path']}"
    async with http.get(url, timeout=ClientTimeout(total=120)) as r:
        if r.status != 200:
            return False
        with open(dest, "wb") as f:
            f.write(await r.read())
    return True


def running() -> bool:
    return proc is not None and proc.returncode is None


def safe_name(name: str) -> str:
    name = os.path.basename(name or "file")
    return re.sub(r"[^\w.\-]", "_", name) or "file"


# ── Output streaming ─────────────────────────────────────────────
async def reader(p):
    while True:
        chunk = await p.stdout.read(1024)
        if not chunk:
            break
        out_buf.append(chunk.decode(errors="replace"))


async def flusher():
    """Every second push whatever the script printed to the chat."""
    while True:
        await asyncio.sleep(1)
        if not out_buf:
            continue
        text = ANSI.sub("", "".join(out_buf)).replace("\r\n", "\n").replace("\r", "\n")
        out_buf.clear()
        if not text.strip():
            continue
        for i in range(0, len(text), 3500):
            await say(f"<pre>{html.escape(text[i:i + 3500])}</pre>")


async def waiter(p, name):
    code = await p.wait()
    await asyncio.sleep(1.5)  # let flusher deliver the last output
    await say(f"{'✅' if code == 0 else '⚠️'} <code>{html.escape(name)}</code> exited with code <code>{code}</code>")


# ── Process control ──────────────────────────────────────────────
async def run_file(name: str) -> str:
    global proc, current_file, last_file
    if not os.path.isfile(os.path.join(WORK_DIR, name)):
        return f"❌ <code>{html.escape(name)}</code> not found. Send the file first."
    if running():
        await stop_proc()
    env = os.environ.copy()
    env.pop("BOT_TOKEN", None)  # scripts never see the terminal bot's token
    env.update({"PYTHONUNBUFFERED": "1", "TG_OWNER_ID": str(OWNER_ID)})
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-u", name,
        cwd=WORK_DIR, env=env,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    current_file = last_file = name
    asyncio.create_task(reader(proc))
    asyncio.create_task(waiter(proc, name))
    return (f"▶️ Running <code>{html.escape(name)}</code> (pid {proc.pid})\n"
            "💡 When it asks for input (API ID, hash, phone, OTP, password), just reply here.")


async def stop_proc() -> str:
    if not running():
        return "⚠️ Nothing is running."
    proc.terminate()
    try:
        await asyncio.wait_for(proc.wait(), 8)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
    return "🛑 Stopped."


async def feed_input(msg: dict, text: str):
    if not running():
        return await say("⚠️ No script is running. Send a <code>.py</code> file first.")
    try:
        proc.stdin.write((text + "\n").encode())
        await proc.stdin.drain()
    except Exception as e:
        return await say(f"❌ Could not send input: <code>{html.escape(str(e))}</code>")
    # remove the message — it may contain OTP / password / API hash
    await call("deleteMessage", chat_id=OWNER_ID, message_id=msg["message_id"])
    await say("⌨️ input sent")


# ── Update handling ──────────────────────────────────────────────
HELP = (
    "🖥 <b>Terminal Bot</b>\n━━━━━━━━━━━━━━━\n"
    "• Send a <code>.py</code> file → saved &amp; run\n"
    "• Output comes here; when the script asks <code>input()</code>, just reply\n\n"
    "/files · /run &lt;file&gt; · /stop · /restart · /del &lt;file&gt; · /in &lt;text&gt;"
)


async def handle(msg: dict):
    if msg.get("from", {}).get("id") != OWNER_ID:
        return

    doc = msg.get("document")
    if doc:
        name = safe_name(doc.get("file_name"))
        ok = await download(doc["file_id"], os.path.join(WORK_DIR, name))
        if not ok:
            return await say("❌ Download failed (Bot API limit is 20 MB).")
        if name.endswith(".py"):
            await say(f"💾 Saved <code>{html.escape(name)}</code>")
            return await say(await run_file(name))
        return await say(f"💾 Saved <code>{html.escape(name)}</code> (not a .py, so not run)")

    text = msg.get("text")
    if not text:
        return
    if not text.startswith("/"):
        return await feed_input(msg, text)

    parts = text.split(None, 1)
    cmd = parts[0].split("@")[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if cmd in ("/start", "/help"):
        await say(HELP)
    elif cmd == "/files":
        files = sorted(f for f in os.listdir(WORK_DIR) if os.path.isfile(os.path.join(WORK_DIR, f)))
        body = "\n".join(f"• <code>{html.escape(f)}</code>" for f in files) or "(empty)"
        state = f"▶️ running: <code>{html.escape(current_file)}</code>" if running() else "⏹ idle"
        await say(f"📁 <b>Files</b>\n{body}\n\n{state}")
    elif cmd == "/run":
        await say(await run_file(safe_name(arg)) if arg else "Usage: /run &lt;file&gt;")
    elif cmd == "/stop":
        await say(await stop_proc())
    elif cmd == "/restart":
        await say(await run_file(last_file) if last_file else "⚠️ No previous script.")
    elif cmd == "/del":
        if not arg:
            return await say("Usage: /del &lt;file&gt;")
        name = safe_name(arg)
        if running() and current_file == name:
            await stop_proc()
        try:
            os.remove(os.path.join(WORK_DIR, name))
            await say(f"🗑 Deleted <code>{html.escape(name)}</code>")
        except OSError:
            await say(f"❌ <code>{html.escape(name)}</code> not found.")
    elif cmd == "/in":
        if not arg:
            return await say("Usage: /in &lt;text&gt;")
        await feed_input(msg, arg)
    else:
        await say("❓ Unknown command. /help")


async def poll():
    await call("deleteWebhook", drop_pending_updates=True)
    offset = 0
    while True:
        data = await call("getUpdates", offset=offset, timeout=30, allowed_updates=["message"])
        if not data.get("ok"):
            await asyncio.sleep(3)  # e.g. 409 while an old instance shuts down
            continue
        for upd in data["result"]:
            offset = upd["update_id"] + 1
            if "message" in upd:
                try:
                    await handle(upd["message"])
                except Exception as e:
                    print(f"[handle] {e}", flush=True)


# ── Web server + keep-alive (Render needs an open $PORT) ─────────
async def health(_):
    return web.Response(text="Bot connected")


async def keepalive():
    if not SELF_URL:
        return
    while True:
        await asyncio.sleep(600)
        try:
            await http.get(SELF_URL + "/", timeout=ClientTimeout(total=15))
        except Exception:
            pass


async def main():
    global http
    http = ClientSession()
    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()

    me = await call("getMe")
    if not me.get("ok"):
        print("Bot token invalid / revoked", flush=True)
        return
    asyncio.create_task(flusher())
    asyncio.create_task(keepalive())
    print("Bot connected", flush=True)
    await say("🖥 <b>Terminal ready.</b> Send a <code>.py</code> file to run it.")
    await poll()


if __name__ == "__main__":
    asyncio.run(main())
