"""Live monitor: active calls + their conversations, straight from LiveKit Cloud.

    uv run monitor.py            # room summary every 5 min, conversation lines live
    uv run monitor.py 60         # room summary every 60 s

Conversation lines come from the deployed agent's logs (`lk agent logs`), so they appear
as soon as each turn finishes. Needs LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET in .env.
"""

import asyncio
import json
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv
from livekit import api

load_dotenv(".env.local")
load_dotenv()

EVERY = int(sys.argv[1]) if len(sys.argv) > 1 else 300
DIM, BOLD, PINK, BLUE, YEL, RST = "\033[2m", "\033[1m", "\033[35m", "\033[36m", "\033[33m", "\033[0m"


def local_time(ts: str | None) -> str:
    try:
        return datetime.fromisoformat(ts).astimezone().strftime("%H:%M:%S")
    except (TypeError, ValueError):
        return datetime.now().strftime("%H:%M:%S")


def short(room: str | None) -> str:
    return (room or "?").rsplit("-", 1)[-1]


async def rooms_loop() -> None:
    lk = api.LiveKitAPI()
    try:
        while True:
            try:
                rooms = (await lk.room.list_rooms(api.ListRoomsRequest())).rooms
            except Exception as e:  # keep running through network blips
                print(f"{YEL}[rooms] could not list rooms: {e}{RST}", flush=True)
                rooms = None
            if rooms is not None:
                now = datetime.now().strftime("%H:%M:%S")
                if not rooms:
                    print(f"\n{BOLD}── {now}  no calls in progress ──{RST}\n", flush=True)
                else:
                    print(f"\n{BOLD}── {now}  {len(rooms)} call(s) in progress ──{RST}", flush=True)
                    for r in rooms:
                        mins = (datetime.now(timezone.utc).timestamp() - r.creation_time) / 60
                        print(
                            f"   {BOLD}{short(r.name)}{RST}  {r.num_participants} participants"
                            f"  ·  running {mins:.0f} min  ({r.name})",
                            flush=True,
                        )
                    print(flush=True)
            await asyncio.sleep(EVERY)
    finally:
        await lk.aclose()


def render(rec: dict) -> str | None:
    msg: str = rec.get("message", "")
    t, room = local_time(rec.get("timestamp")), short(rec.get("room"))
    head = f"{DIM}{t}  [{room}]{RST}"
    if msg.startswith("User: "):
        return f"{head}  {BLUE}{BOLD}User{RST}  {msg[6:]}"
    if msg.startswith("Mia: "):
        return f"{head}  {PINK}{BOLD}Mia {RST}  {msg[5:]}"
    if msg.startswith("starting session"):
        return f"{head}  {YEL}● call started ({msg.split(' in ')[-1]}){RST}"
    if msg == "avatar started" or msg.startswith("avatar failed"):
        return f"{head}  {YEL}● {msg.split(';')[0]}{RST}"
    if msg.startswith("interruption:"):
        return f"{head}  {DIM}↯ {msg[14:]}{RST}"
    if msg.startswith("no one spoke"):
        return f"{head}  {YEL}● idle, hanging up{RST}"
    if msg.startswith("TRANSCRIPT:"):
        return f"{head}  {YEL}● call ended{RST}"
    if rec.get("level") in ("ERROR", "CRITICAL"):
        return f"{head}  {YEL}! {msg[:200]}{RST}"
    return None


async def logs_loop() -> None:
    while True:
        proc = await asyncio.create_subprocess_exec(
            "lk", "agent", "logs", "-q",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env={**os.environ, "LK_NO_SKILLS_PROMPT": "1"},
        )
        assert proc.stdout
        async for raw in proc.stdout:
            line = raw.decode(errors="replace").strip()
            try:
                rec = json.loads(line[line.index("{"):])
            except ValueError:
                continue
            if out := render(rec):
                print(out, flush=True)
        await proc.wait()
        print(f"{YEL}[logs] stream closed, reconnecting in 5 s…{RST}", flush=True)
        await asyncio.sleep(5)


async def main() -> None:
    print(f"{BOLD}Mia live monitor{RST}  (calls summary every {EVERY}s, conversation live; Ctrl+C to stop)")
    await asyncio.gather(rooms_loop(), logs_loop())


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
