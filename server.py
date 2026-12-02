"""Tiny local test UI: serves web/index.html and issues tokens that dispatch the agent
with the chosen voice mode.  Run: uv run server.py  ->  http://localhost:8000
"""

import json
import os
import uuid
from pathlib import Path

from aiohttp import web
from dotenv import load_dotenv
from livekit import api

load_dotenv(".env.local")
load_dotenv()

AGENT_NAME = os.getenv("AGENT_NAME", "dating-onboarding")
# Voice modes the test page may start. Default: all of them (fly sets the same list in fly.toml).
MODES = set(os.getenv("MODES", "pipeline,gemini,duplex").split(","))
# One page; after Connect the user picks no face, the in-browser 3D face (web/face3d.js)
# or the cloud video face (LemonSlice).
WEB = Path(__file__).parent / "web"
INDEX = WEB / "index.html"
# Set ALLOW_LEMONSLICE=0 to make sure no call can start a paid LemonSlice session.
ALLOW_LEMONSLICE = os.getenv("ALLOW_LEMONSLICE", "1") != "0"
AVATAR = Path(__file__).parent / "avatar" / "mia.png"


async def index(_: web.Request) -> web.FileResponse:
    return web.FileResponse(INDEX)


async def page_3d(_: web.Request) -> web.Response:
    raise web.HTTPFound("/")  # the 3D face is now an option on the main page


async def face3d_js(_: web.Request) -> web.FileResponse:
    return web.FileResponse(WEB / "face3d.js", headers={"Content-Type": "text/javascript"})


async def face3d_pic(_: web.Request) -> web.FileResponse:
    return web.FileResponse(WEB / "face-3d.jpg")


# Experimental Rive face: web/face-rive.js drives web/mia.riv (built by avatar/rive/build_mia_riv.py).
async def face_rive_js(_: web.Request) -> web.FileResponse:
    return web.FileResponse(WEB / "face-rive.js", headers={"Content-Type": "text/javascript"})


async def face_rive_riv(_: web.Request) -> web.FileResponse:
    return web.FileResponse(WEB / "mia.riv", headers={"Content-Type": "application/octet-stream"})


async def face_rive_pic(_: web.Request) -> web.FileResponse:
    return web.FileResponse(WEB / "face-rive.jpg")


# Live planner panel (web/planner.js + planner.css), shown during calls with the planner on.
async def planner_js(_: web.Request) -> web.FileResponse:
    return web.FileResponse(WEB / "planner.js", headers={"Content-Type": "text/javascript"})


async def planner_css(_: web.Request) -> web.FileResponse:
    return web.FileResponse(WEB / "planner.css", headers={"Content-Type": "text/css"})


async def avatar(_: web.Request) -> web.FileResponse:
    return web.FileResponse(AVATAR)


# Body-pose pictures for the Portrait puppet's hand gestures (web/poses/<pose>.webp|jpg|png).
# Only files that are really in that folder are served; with none, the puppet keeps the portrait's arms.
POSES = WEB / "poses"
POSE_TYPES = {".webp", ".jpg", ".png"}


def pose_files() -> list[str]:
    if not POSES.is_dir():
        return []
    return sorted(f.name for f in POSES.iterdir() if f.is_file() and f.suffix in POSE_TYPES)


async def poses_index(_: web.Request) -> web.Response:
    return web.json_response({"poses": pose_files()})


async def pose_pic(req: web.Request) -> web.FileResponse:
    name = req.match_info["name"]
    if name not in pose_files():
        raise web.HTTPNotFound()
    return web.FileResponse(POSES / name, headers={"Cache-Control": "public, max-age=3600"})


# Cartesia voices the pipeline may use, with a pre-made sample each (web/voices/<id>.mp3).
def voice_ids() -> set[str]:
    return {v["id"] for v in json.loads((WEB / "voices" / "index.json").read_text())}


async def voices_index(_: web.Request) -> web.FileResponse:
    return web.FileResponse(WEB / "voices" / "index.json")


async def voice_sample(req: web.Request) -> web.FileResponse:
    vid = req.match_info["id"]
    if vid not in voice_ids():
        raise web.HTTPNotFound()
    return web.FileResponse(WEB / "voices" / f"{vid}.mp3", headers={"Content-Type": "audio/mpeg"})


async def modes(_: web.Request) -> web.Response:
    return web.json_response({"modes": sorted(MODES), "video_face": ALLOW_LEMONSLICE})


async def token(req: web.Request) -> web.Response:
    mode = req.query.get("mode", "pipeline")
    show_face = ALLOW_LEMONSLICE and req.query.get("avatar", "1") != "0"
    if mode not in MODES:
        raise web.HTTPBadRequest(text=f"mode must be one of {sorted(MODES)}")
    voice = req.query.get("voice") or None
    if voice and voice not in voice_ids():
        raise web.HTTPBadRequest(text="unknown voice")
    meta = {"mode": mode, "avatar": show_face, "voice": voice}
    planner = req.query.get("planner")  # interview planner: off | shadow | on (agent default if absent)
    if planner:
        if planner not in ("off", "shadow", "on"):
            raise web.HTTPBadRequest(text="planner must be off, shadow or on")
        meta["planner"] = planner
    room = f"onboarding-{mode}-{uuid.uuid4().hex[:6]}"
    identity = f"user-{uuid.uuid4().hex[:6]}"
    jwt = (
        api.AccessToken()
        .with_identity(identity)
        .with_grants(api.VideoGrants(room_join=True, room=room))
        .with_room_config(
            api.RoomConfiguration(
                empty_timeout=10,  # close the room soon after everyone leaves
                departure_timeout=10,
                agents=[
                    api.RoomAgentDispatch(
                        agent_name=AGENT_NAME, metadata=json.dumps(meta)
                    )
                ]
            )
        )
        .to_jwt()
    )
    return web.json_response({"url": os.environ["LIVEKIT_URL"], "token": jwt, "room": room})


async def client_error(req: web.Request) -> web.Response:
    """Browser-side errors (e.g. mic blocked), so they show up in `fly logs`."""
    try:
        data = await req.json()
    except ValueError:
        data = {}
    print(
        "CLIENT ERROR:",
        str(data.get("name"))[:60],
        "|",
        str(data.get("message"))[:300],
        "|",
        str(data.get("ua"))[:200],
        flush=True,
    )
    return web.Response(status=204)


app = web.Application()
app.add_routes(
    [
        web.get("/", index),
        web.get("/3d", page_3d),
        web.get("/token", token),
        web.get("/modes", modes),
        web.get("/voices/index.json", voices_index),
        web.get("/voices/{id}.mp3", voice_sample),
        web.get("/avatar.png", avatar),
        web.get("/planner.js", planner_js),
        web.get("/planner.css", planner_css),
        web.get("/face3d.js", face3d_js),
        web.get("/face-3d.jpg", face3d_pic),
        web.get("/poses/index.json", poses_index),
        web.get("/poses/{name}", pose_pic),
        web.get("/face-rive.js", face_rive_js),
        web.get("/mia.riv", face_rive_riv),
        web.get("/face-rive.jpg", face_rive_pic),
        web.post("/client-error", client_error),
    ]
)

if __name__ == "__main__":
    web.run_app(app, host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))
