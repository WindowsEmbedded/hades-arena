"""WebSocket room server and authoritative game loops for Hades Arena."""
from __future__ import annotations

import asyncio
import json
import mimetypes
import os
import posixpath
import random
import sys
import time
import traceback
import unicodedata
from pathlib import Path
from typing import Any, Dict, Optional

import websockets
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Response

import game
from player_ai import AIController

PORT = int(os.environ.get("PORT", "8765"))
SPECTATOR_LIMIT = 20
ROOM_IDLE_TIMEOUT = 15 * 60
SESSION_IDLE_TIMEOUT = 15 * 60
ROOM_CLEANUP_INTERVAL = 30.0
DEFAULT_MAX_ROOMS = 10
CONFIG_NAME = "server-config.json"


if getattr(sys, "frozen", False):
    ROOT = Path(getattr(sys, "_MEIPASS"))
else:
    ROOT = Path(__file__).resolve().parent.parent


def _config_candidates() -> list[Path]:
    if getattr(sys, "frozen", False):
        return [Path(sys.executable).resolve().parent / CONFIG_NAME, ROOT / CONFIG_NAME]
    return [ROOT / CONFIG_NAME]


def load_server_config(path: Optional[Path] = None) -> Dict[str, int]:
    """Load the editable server config, falling back only when it is absent."""
    if path is None:
        path = next((p for p in _config_candidates() if p.is_file()), None)
    elif not path.is_file():
        path = None
    if path is None:
        return {"max_rooms": DEFAULT_MAX_ROOMS}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"无法读取服务器配置 {path}: {exc}") from exc
    value = data.get("max_rooms") if isinstance(data, dict) else None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise RuntimeError(f"服务器配置 {path} 中 max_rooms 必须是正整数")
    return {"max_rooms": value}


def _static_response(path: str) -> Optional[Response]:
    """Serve the web build (index.html / out/ / img/ / manifest) over HTTP."""
    clean = posixpath.normpath(path.lstrip("/"))
    if clean in ("", ".", "index.html"):
        clean = "index.html"
    if not (clean == "index.html" or clean.startswith("out/")
            or clean.startswith("img/") or clean == "manifest.webmanifest"):
        return Response(404, "Not Found", Headers(), b"not found")
    fp = (ROOT / clean).resolve()
    if not str(fp).startswith(str(ROOT)) or not fp.is_file():
        return Response(404, "Not Found", Headers(), b"not found")
    ctype = mimetypes.guess_type(str(fp))[0] or "application/octet-stream"
    if ctype == "text/html":
        ctype = "text/html; charset=utf-8"
    headers = Headers({
        "Content-Type": ctype,
        "Cache-Control": "no-cache",
        "Access-Control-Allow-Origin": "*",
    })
    return Response(200, "OK", headers, fp.read_bytes())


async def process_request(_connection, request) -> Optional[Response]:
    """WebSocket upgrades pass through; everything else is served as static files."""
    if (request.headers.get("Upgrade") or "").lower() == "websocket":
        return None
    return _static_response(request.path)


class Player:
    def __init__(self, pid: int, name: str, weapon: str, ws) -> None:
        self.id = pid
        self.name = name
        self.weapon = weapon
        self.weapon_variant = "none"
        self.ws = ws
        self.host = False
        self.ship_id: Optional[str] = None
        self.shield = "none"
        self.shield_variant = "none"
        self.combat_modules: list[str] = ["", "", "", ""]
        self.combat_module_variants: list[str] = ["none", "none", "none", "none"]
        self.drone_modules: list[str] = ["", ""]
        self.drone_module_variants: list[str] = ["none", "none"]
        self.spectator = False
        self.is_ai = False


class Room:
    def __init__(self, number: int, name: str, idle_timeout: float) -> None:
        self.number = number
        self.name = name
        self.idle_timeout = idle_timeout
        self.created_at = time.monotonic()
        self.last_activity = self.created_at
        self.closed = False
        self.players: Dict[Any, Player] = {}
        self.spectators: Dict[Any, Player] = {}
        self.ai_players: list[Player] = []
        self.ai_controllers: list[AIController] = []
        self.ai_count = 0
        self.ai_template: Dict[str, Any] = {
            "weapon": "battery", "weapon_variant": "none",
            "shield": "none", "shield_variant": "none",
            "combat_modules": ["", "", "", ""],
            "combat_module_variants": ["none", "none", "none", "none"],
            "drone_modules": ["", ""],
            "drone_module_variants": ["none", "none"],
        }
        self.next_pid = 1
        self.target_count = 5
        self.cerberus_level = "off"
        self.status = "lobby"  # lobby | waiting | playing
        self.host_ws: Optional[Any] = None
        self.game: Optional[game.Game] = None
        self.queue: asyncio.Queue = asyncio.Queue()
        self.loop_task: Optional[asyncio.Task] = None

    def touch(self) -> None:
        self.last_activity = time.monotonic()


class ClientSession:
    def __init__(self, ws) -> None:
        self.ws = ws
        self.room: Optional[Room] = None
        self.player: Optional[Player] = None
        self.name = ""
        self.name_key = ""
        self.last_activity = time.monotonic()
        self.idle_closing = False


class RoomManager:
    def __init__(self, max_rooms: int, idle_timeout: float = ROOM_IDLE_TIMEOUT,
                 rng: Optional[random.Random] = None) -> None:
        self.max_rooms = max_rooms
        self.idle_timeout = idle_timeout
        self.rooms: Dict[int, Room] = {}
        self.rng = rng or random.SystemRandom()

    def _new_room_number(self) -> int:
        while True:
            number = self.rng.randint(100000, 999999)
            if number not in self.rooms:
                return number

    def create_room(self, name: str = "") -> Optional[Room]:
        if len(self.rooms) >= self.max_rooms:
            return None
        number = self._new_room_number()
        clean_name = name.strip()[:24] or f"房间 {number}"
        room = Room(number, clean_name, self.idle_timeout)
        self.rooms[number] = room
        return room

    def get_room(self, number: int) -> Optional[Room]:
        return self.rooms.get(number)

    def remove_room(self, room: Room) -> None:
        self.rooms.pop(room.number, None)
        room.closed = True

    def expire_idle(self, now: Optional[float] = None) -> list[Room]:
        now = time.monotonic() if now is None else now
        return [
            room for room in self.rooms.values()
            if room.status != "playing" and now - room.last_activity >= room.idle_timeout
        ]


server_config = load_server_config()
room_manager = RoomManager(server_config["max_rooms"])
sessions: Dict[Any, ClientSession] = {}


def _normalize_weapon(weapon: Any) -> str:
    return weapon if weapon in game.WEAPONS else "battery"


def _normalize_shield(shield: Any) -> str:
    return shield if shield in game.SHIELDS else "none"


def _normalize_module(module: Any) -> str:
    return module if module in game.COMBAT_MODULE_KEYS else ""


def _normalize_drone(module: Any) -> str:
    return module if module in game.DRONE_MODULE_KEYS else ""


def _normalize_player_name(raw: Any, fallback: str = "玩家") -> str:
    name = unicodedata.normalize("NFKC", str(raw or fallback)).strip()
    return name[:16] or fallback


def _player_name_key(name: str) -> str:
    return name.casefold()


async def _claim_player_name(session: ClientSession,
                             msg: Dict[str, Any]) -> bool:
    if session.name_key:
        return True
    name = _normalize_player_name(msg.get("name"))
    key = _player_name_key(name)
    if any(other is not session and other.name_key == key
           for other in sessions.values()):
        await _send_error(session.ws, "该昵称已被连接中的玩家使用", "name_taken")
        return False
    session.name = name
    session.name_key = key
    return True


def _normalize_loadout(data: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize a complete human/AI loadout payload."""
    weapon = _normalize_weapon(data.get("weapon"))
    shield = _normalize_shield(data.get("shield"))
    raw_modules = list(data.get("combat_modules") or [])
    raw_variants = list(data.get("combat_module_variants") or [])
    combat_pairs = [
        (m, raw_variants[i] if i < len(raw_variants) else "none")
        for i, m in enumerate(raw_modules) if m in game.COMBAT_MODULE_KEYS
    ][:4]
    combat_pairs += [("", "none")] * (4 - len(combat_pairs))
    seen_combat = set()
    unique_combat = []
    for module, variant in combat_pairs:
        if module and module in seen_combat:
            module, variant = "", "none"
        if module:
            seen_combat.add(module)
        unique_combat.append((module, variant))
    combat_pairs = unique_combat
    raw_drones = list(data.get("drone_modules") or [])
    raw_drone_variants = list(data.get("drone_module_variants") or [])
    drone_pairs = [
        (m, raw_drone_variants[i] if i < len(raw_drone_variants) else "none")
        for i, m in enumerate(raw_drones) if m in game.DRONE_MODULE_KEYS
    ][:2]
    drone_pairs += [("", "none")] * (2 - len(drone_pairs))
    seen_drones = set()
    unique_drones = []
    for module, variant in drone_pairs:
        if module and module in seen_drones:
            module, variant = "", "none"
        if module:
            seen_drones.add(module)
        unique_drones.append((module, variant))
    drone_pairs = unique_drones
    return {
        "weapon": weapon,
        "weapon_variant": game.normalize_variant(
            "weapon", weapon, data.get("weapon_variant")),
        "shield": shield,
        "shield_variant": game.normalize_variant(
            "shield", shield, data.get("shield_variant")),
        "combat_modules": [m for m, _v in combat_pairs],
        "combat_module_variants": [
            game.normalize_variant("combat", m, v) for m, v in combat_pairs],
        "drone_modules": [m for m, _v in drone_pairs],
        "drone_module_variants": [
            game.normalize_variant("drone", m, v) for m, v in drone_pairs],
    }


def _apply_loadout(player: Player, loadout: Dict[str, Any]) -> None:
    player.weapon = loadout["weapon"]
    player.weapon_variant = loadout["weapon_variant"]
    player.shield = loadout["shield"]
    player.shield_variant = loadout["shield_variant"]
    player.combat_modules = list(loadout["combat_modules"])
    player.combat_module_variants = list(loadout["combat_module_variants"])
    player.drone_modules = list(loadout["drone_modules"])
    player.drone_module_variants = list(loadout["drone_module_variants"])


def _all_players(room: Room) -> list[Player]:
    return [*room.players.values(), *room.ai_players]


def _ai_difficulty(room: Room) -> str:
    return "high" if room.cerberus_level == "off" else room.cerberus_level


def _sync_ai_players(room: Room) -> None:
    max_ai = max(0, room.target_count - len(room.players))
    room.ai_count = max(0, min(room.ai_count, max_ai))
    while len(room.ai_players) > room.ai_count:
        room.ai_players.pop()
    while len(room.ai_players) < room.ai_count:
        index = len(room.ai_players) + 1
        ai = Player(room.next_pid, f"AI {index}", "battery", None)
        ai.is_ai = True
        room.next_pid += 1
        room.ai_players.append(ai)
    for ai in room.ai_players:
        _apply_loadout(ai, room.ai_template)


def _host_player(room: Room) -> Optional[Player]:
    return room.players.get(room.host_ws) if room.host_ws is not None else None


def _room_summary(room: Room) -> Dict[str, Any]:
    host = _host_player(room)
    players = _all_players(room)
    return {
        "room_no": room.number,
        "name": room.name,
        "status": room.status,
        "player_count": len(players),
        "human_count": len(room.players),
        "target_count": room.target_count,
        "spectator_count": len(room.spectators),
        "host_name": host.name if host else "",
    }


def _room_list_payload() -> Dict[str, Any]:
    return {
        "type": "room_list",
        "max_rooms": room_manager.max_rooms,
        "rooms": [_room_summary(room) for room in room_manager.rooms.values()],
    }


async def _send(ws, obj: Dict[str, Any]) -> None:
    await ws.send(json.dumps(obj, ensure_ascii=False))


async def _send_error(ws, message: str, code: str = "room_error") -> None:
    await _send(ws, {"type": "error", "code": code, "message": message})


async def broadcast_room_list() -> None:
    payload = _room_list_payload()
    for session in list(sessions.values()):
        if session.room is not None:
            continue
        try:
            await _send(session.ws, payload)
        except Exception:
            pass


async def broadcast(room: Room, obj: Dict[str, Any]) -> None:
    dead = []
    for ws in list(room.players) + list(room.spectators):
        try:
            await _send(ws, obj)
        except Exception:
            dead.append(ws)
    for ws in dead:
        room.players.pop(ws, None)
        room.spectators.pop(ws, None)


def lobby_payload(room: Room) -> Dict[str, Any]:
    host_player = _host_player(room)
    return {
        "type": "lobby_state",
        "room_no": room.number,
        "room_name": room.name,
        "status": room.status,
        "target_count": room.target_count,
        "cerberus_level": room.cerberus_level,
        "ai_count": room.ai_count,
        "ai_template": room.ai_template,
        "ai_difficulty": _ai_difficulty(room),
        "host_id": host_player.id if host_player is not None else None,
        "spectator_count": len(room.spectators),
        "players": [
            {
                "id": p.id,
                "name": p.name,
                "weapon": p.weapon,
                "weapon_variant": p.weapon_variant,
                "shield": p.shield,
                "shield_variant": p.shield_variant,
                "combat_modules": p.combat_modules,
                "combat_module_variants": p.combat_module_variants,
                "drone_modules": p.drone_modules,
                "drone_module_variants": p.drone_module_variants,
                "host": p.host,
                "is_ai": p.is_ai,
            }
            for p in _all_players(room)
        ],
    }


async def broadcast_lobby(room: Room) -> None:
    if not room.closed:
        await broadcast(room, lobby_payload(room))


async def _send_game_start(room: Room, ws, ship_id: Optional[str],
                           spectator: bool = False) -> None:
    g = room.game
    if g is None:
        return
    ship = g.ships.get(ship_id) if ship_id else None
    await _send(ws, {
        "type": "game_start",
        "map": g.map_info(),
        "your_ship": ship_id,
        "spectator": spectator,
        "match_duration": game.MATCH_SECONDS,
        "players": [
            {
                "id": s.player_id,
                "name": s.name,
                "weapon": s.weapon,
                "weapon_variant": s.weapon_variant,
                "color": s.color,
            }
            for s in g.ships.values() if s.player_id != 0
        ],
        "you": {
            "id": 0 if spectator else None,
            "color": ship.color if ship else None,
        },
    })


def start_game(room: Room) -> None:
    if room.closed or room.status == "playing":
        return
    _sync_ai_players(room)
    players = _all_players(room)
    room.game = game.Game(players, cerberus_level=room.cerberus_level)
    for p in players:
        p.ship_id = str(p.id)
        p.host = (p.ws == room.host_ws)
    room.ai_controllers = [
        AIController(room.game, ai.ship_id, _ai_difficulty(room))
        for ai in room.ai_players if ai.ship_id
    ]
    room.status = "playing"
    room.touch()
    room.loop_task = asyncio.create_task(game_loop(room))


async def game_loop(room: Room) -> None:
    g = room.game
    assert g is not None
    completed = False
    try:
        for p in room.players.values():
            await _send_game_start(room, p.ws, p.ship_id, spectator=False)
        for ws in list(room.spectators):
            await _send_game_start(room, ws, None, spectator=True)
        while not g.over:
            while not room.queue.empty():
                player, msg = room.queue.get_nowait()
                if msg.get("type") == "cmd" and player.ship_id:
                    g.apply_cmd(player.ship_id, msg.get("waypoints") or [])
                elif msg.get("type") == "pending" and player.ship_id:
                    g.apply_pending(player.ship_id, msg.get("waypoint"))
                elif msg.get("type") == "activate_shield" and player.ship_id:
                    g.activate_shield(player.ship_id)
                elif msg.get("type") == "activate_weapon" and player.ship_id:
                    g.activate_weapon(player.ship_id)
                elif msg.get("type") == "toggle_chain_mode" and player.ship_id:
                    g.toggle_chain_mode(player.ship_id)
                elif msg.get("type") == "activate_module" and player.ship_id:
                    g.activate_module(player.ship_id, str(msg.get("module", "")))
                elif msg.get("type") == "set_teleport_target" and player.ship_id:
                    try:
                        g.set_teleport_target(player.ship_id,
                                             float(msg.get("x", 0.0)),
                                             float(msg.get("y", 0.0)))
                    except (TypeError, ValueError):
                        pass
                elif msg.get("type") == "cancel_teleport" and player.ship_id:
                    g.cancel_teleport(player.ship_id)
                elif msg.get("type") == "cancel_destiny" and player.ship_id:
                    g.cancel_destiny(player.ship_id)
                elif msg.get("type") == "set_bond_target" and player.ship_id:
                    g.set_bond_target(player.ship_id, str(msg.get("target_id", "")))
                elif msg.get("type") == "cancel_bond" and player.ship_id:
                    g.cancel_bond(player.ship_id)
                elif msg.get("type") == "set_rocket_target" and player.ship_id:
                    try:
                        g.set_rocket_target(player.ship_id,
                                            float(msg.get("x", 0.0)),
                                            float(msg.get("y", 0.0)))
                    except (TypeError, ValueError):
                        pass
                elif msg.get("type") == "set_delta_waypoint" and player.ship_id:
                    try:
                        g.set_delta_waypoint(player.ship_id,
                                             int(msg.get("missile_id", -1)),
                                             float(msg.get("x", 0.0)),
                                             float(msg.get("y", 0.0)))
                    except (TypeError, ValueError):
                        pass
                elif msg.get("type") == "cancel_rocket" and player.ship_id:
                    g.cancel_rocket(player.ship_id)
                elif msg.get("type") == "activate_drone" and player.ship_id:
                    try:
                        g.activate_drone(player.ship_id,
                                         str(msg.get("module", "")),
                                         float(msg.get("x", 0.0)),
                                         float(msg.get("y", 0.0)))
                    except (TypeError, ValueError):
                        pass
                elif msg.get("type") == "cancel_leap" and player.ship_id:
                    g.cancel_leap(player.ship_id)
            for controller in room.ai_controllers:
                controller.step()
            g.update(game.TICK_DT)
            await broadcast(room, {"type": "state", **g.snapshot()})
            if not room.players and not room.spectators:
                break
            await asyncio.sleep(game.TICK_DT)
        await broadcast(room, {"type": "game_over", "ranking": g.ranking})
        completed = True
    except Exception:
        traceback.print_exc()
    finally:
        room.game = None
        for p in room.players.values():
            p.ship_id = None
        room.ai_controllers = []
        await destroy_room(room, "match_finished" if completed else "match_error")


def _promote_host(room: Room) -> None:
    for p in room.players.values():
        p.host = False
    room.host_ws = next(iter(room.players), None)
    host = room.players.get(room.host_ws) if room.host_ws is not None else None
    if host is not None:
        host.host = True


async def destroy_room(room: Room, reason: str) -> None:
    if room.closed:
        return
    room_manager.remove_room(room)
    task = room.loop_task
    current = asyncio.current_task()
    if task is not None and task is not current and not task.done():
        task.cancel()
    members = list(room.players.items()) + list(room.spectators.items())
    payload = {
        "type": "room_closed",
        "room_no": room.number,
        "room_name": room.name,
        "reason": reason,
    }
    for ws, _player in members:
        session = sessions.get(ws)
        if session is not None and session.room is room:
            session.room = None
            session.player = None
        try:
            await _send(ws, payload)
        except Exception:
            pass
    room.players.clear()
    room.spectators.clear()
    room.ai_players.clear()
    room.ai_controllers.clear()
    room.game = None
    await broadcast_room_list()


async def _remove_member_from_room(session: ClientSession) -> None:
    room = session.room
    if room is None:
        return
    player = room.spectators.pop(session.ws, None)
    if player is None:
        player = room.players.pop(session.ws, None)
    session.room = None
    session.player = None
    if player is None:
        return
    if not player.spectator:
        if room.status == "playing" and room.game is not None and player.ship_id:
            ship = room.game.ships.get(player.ship_id)
            if ship is not None and ship.alive:
                ship.alive = False
                ship.waypoints = []
                ship.target_id = None
                room.game._death_counter += 1
                ship.death_order = room.game._death_counter
        if room.host_ws == session.ws:
            _promote_host(room)
        if room.status != "playing" and not room.players:
            await destroy_room(room, "empty")
            return
    if room.status != "playing":
        room.touch()
        await broadcast_lobby(room)
    await broadcast_room_list()


async def on_disconnect(ws) -> None:
    session = sessions.pop(ws, None)
    if session is not None:
        await _remove_member_from_room(session)


def _make_player(room: Room, msg: Dict[str, Any], ws) -> Player:
    name = _normalize_player_name(
        msg.get("name"), f"玩家{room.next_pid}")
    player = Player(
        room.next_pid,
        name,
        _normalize_weapon(msg.get("weapon")),
        ws,
    )
    _apply_loadout(player, _normalize_loadout(msg))
    room.next_pid += 1
    room.players[ws] = player
    if room.host_ws is None:
        room.host_ws = ws
        player.host = True
    return player


async def _join_as_player(session: ClientSession, room: Room,
                          msg: Dict[str, Any]) -> bool:
    if not await _claim_player_name(session, msg):
        return False
    if room.status == "playing":
        await _send_error(session.ws, "对局已经开始，只能观战", "room_playing")
        return False
    if len(_all_players(room)) >= room.target_count:
        await _send_error(session.ws, "房间已满", "room_full")
        return False
    player = _make_player(room, msg, session.ws)
    session.room = room
    session.player = player
    room.touch()
    _sync_ai_players(room)
    await _send(session.ws, {
        "type": "welcome",
        "player_id": player.id,
        "is_host": player.host,
        "room_no": room.number,
        "room_name": room.name,
    })
    await broadcast_lobby(room)
    if room.status == "waiting" and len(_all_players(room)) >= room.target_count:
        start_game(room)
    await broadcast_room_list()
    return True


async def _join_as_spectator(session: ClientSession, room: Room,
                             msg: Dict[str, Any]) -> bool:
    if not await _claim_player_name(session, msg):
        return False
    if len(room.spectators) >= SPECTATOR_LIMIT:
        await _send_error(session.ws, "观战人数已满（20）", "spectator_full")
        return False
    spec = Player(
        room.next_pid,
        session.name or f"观众{room.next_pid}",
        "battery", session.ws,
    )
    spec.spectator = True
    room.next_pid += 1
    room.spectators[session.ws] = spec
    session.room = room
    session.player = spec
    room.touch()
    await _send(session.ws, {
        "type": "welcome",
        "player_id": spec.id,
        "is_host": False,
        "spectator": True,
        "room_no": room.number,
        "room_name": room.name,
    })
    await _send_game_start(room, session.ws, None, spectator=True)
    await broadcast_room_list()
    return True


async def _join_room(session: ClientSession, room: Room, msg: Dict[str, Any]) -> bool:
    if room.status == "playing":
        return await _join_as_spectator(session, room, msg)
    return await _join_as_player(session, room, msg)


async def _quick_join(session: ClientSession, msg: Dict[str, Any]) -> bool:
    if not await _claim_player_name(session, msg):
        return False
    for room in room_manager.rooms.values():
        if room.status != "playing" and len(_all_players(room)) < room.target_count:
            return await _join_as_player(session, room, msg)
    room = room_manager.create_room(str(msg.get("room_name") or ""))
    if room is None:
        await _send_error(session.ws, "服务器房间数已达上限", "max_rooms")
        return False
    return await _join_as_player(session, room, msg)


async def _create_room(session: ClientSession, msg: Dict[str, Any]) -> None:
    if not await _claim_player_name(session, msg):
        return
    room = room_manager.create_room(str(msg.get("room_name") or ""))
    if room is None:
        await _send_error(session.ws, "服务器房间数已达上限", "max_rooms")
        return
    await _join_as_player(session, room, msg)


async def _room_cleanup_loop() -> None:
    while True:
        for room in room_manager.expire_idle():
            await destroy_room(room, "idle_timeout")
        await _kick_idle_sessions()
        await asyncio.sleep(ROOM_CLEANUP_INTERVAL)


async def _kick_idle_sessions(now: Optional[float] = None) -> None:
    now = time.monotonic() if now is None else now
    for session in list(sessions.values()):
        if (session.idle_closing
                or now - session.last_activity < SESSION_IDLE_TIMEOUT):
            continue
        session.idle_closing = True
        try:
            await session.ws.close(code=4001, reason="长时间未活动，连接已断开")
        except Exception:
            pass


async def handler(ws) -> None:
    session = ClientSession(ws)
    sessions[ws] = session
    try:
        await _send(ws, _room_list_payload())
        async for raw in ws:
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(msg, dict):
                continue
            mtype = msg.get("type")
            if mtype != "ping":
                session.last_activity = time.monotonic()
            if mtype == "list_rooms":
                await _send(ws, _room_list_payload())
                continue
            if mtype == "search_room":
                try:
                    number = int(msg.get("room_no", -1))
                except (TypeError, ValueError):
                    number = -1
                room = room_manager.get_room(number)
                if room is None:
                    await _send_error(ws, "未找到该房间", "room_not_found")
                else:
                    await _send(ws, {"type": "room_search_result",
                                     "room": _room_summary(room)})
                continue
            if mtype in ("join", "quick_join"):
                if session.room is None:
                    await _quick_join(session, msg)
                continue
            if mtype == "create_room":
                if session.room is None:
                    await _create_room(session, msg)
                else:
                    await _send_error(ws, "请先离开当前房间", "already_in_room")
                continue
            if mtype == "join_room":
                if session.room is not None:
                    await _send_error(ws, "请先离开当前房间", "already_in_room")
                    continue
                try:
                    number = int(msg.get("room_no", -1))
                except (TypeError, ValueError):
                    number = -1
                room = room_manager.get_room(number)
                if room is None:
                    await _send_error(ws, "未找到该房间", "room_not_found")
                else:
                    await _join_room(session, room, msg)
                continue
            if mtype == "leave_room":
                await _remove_member_from_room(session)
                if session.room is None:
                    await _send(ws, _room_list_payload())
                continue
            room = session.room
            if room is None:
                if mtype == "ping":
                    await _send(ws, {"type": "pong", "t": msg.get("t")})
                continue
            if mtype == "start":
                player = room.players.get(ws)
                if player is not None and player.host and room.status in ("lobby", "waiting"):
                    try:
                        room.target_count = max(2, min(8, int(msg.get("player_count", 5))))
                    except (TypeError, ValueError):
                        room.target_count = 5
                    level = str(msg.get("cerberus_level", "off"))
                    room.cerberus_level = level if level in game.CERBERUS_LEVELS else "off"
                    room.status = "waiting"
                    room.touch()
                    _sync_ai_players(room)
                    if len(_all_players(room)) >= room.target_count:
                        start_game(room)
                    else:
                        await broadcast_lobby(room)
                    await broadcast_room_list()
            elif mtype == "set_room_settings":
                player = room.players.get(ws)
                if player is not None and player.host and room.status != "playing":
                    try:
                        room.target_count = max(2, min(8, int(msg.get("player_count", 5))))
                    except (TypeError, ValueError):
                        room.target_count = 5
                    level = str(msg.get("cerberus_level", "off"))
                    room.cerberus_level = level if level in game.CERBERUS_LEVELS else "off"
                    room.touch()
                    _sync_ai_players(room)
                    if room.status == "waiting" and len(_all_players(room)) >= room.target_count:
                        start_game(room)
                    else:
                        await broadcast_lobby(room)
                    await broadcast_room_list()
            elif mtype == "set_ai_count":
                player = room.players.get(ws)
                if player is not None and player.host and room.status != "playing":
                    try:
                        requested = int(msg.get("count", 0))
                    except (TypeError, ValueError):
                        requested = 0
                    room.ai_count = max(0, min(7, requested))
                    room.touch()
                    _sync_ai_players(room)
                    if room.status == "waiting" and len(_all_players(room)) >= room.target_count:
                        start_game(room)
                    else:
                        await broadcast_lobby(room)
                    await broadcast_room_list()
            elif mtype == "set_ai_template":
                player = room.players.get(ws)
                if player is not None and player.host and room.status != "playing":
                    room.ai_template = _normalize_loadout(msg)
                    room.touch()
                    _sync_ai_players(room)
                    await broadcast_lobby(room)
            elif mtype == "set_weapon":
                player = room.players.get(ws)
                if player is not None and room.status != "playing":
                    player.weapon = _normalize_weapon(msg.get("weapon"))
                    player.weapon_variant = game.normalize_variant(
                        "weapon", player.weapon, msg.get("variant"))
                    room.touch()
                    await broadcast_lobby(room)
            elif mtype == "set_shield":
                player = room.players.get(ws)
                if player is not None and room.status != "playing":
                    player.shield = _normalize_shield(msg.get("shield"))
                    player.shield_variant = game.normalize_variant(
                        "shield", player.shield, msg.get("variant"))
                    room.touch()
                    await broadcast_lobby(room)
            elif mtype == "set_module":
                player = room.players.get(ws)
                if player is not None and room.status != "playing":
                    try:
                        slot = int(msg.get("slot", -1))
                    except (TypeError, ValueError):
                        slot = -1
                    if 0 <= slot < 4:
                        module = _normalize_module(msg.get("module"))
                        modules = list(player.combat_modules)
                        variants = list(player.combat_module_variants)
                        if module:
                            for i, existing in enumerate(modules):
                                if existing == module:
                                    modules[i] = ""
                                    variants[i] = "none"
                        modules[slot] = module
                        variants[slot] = game.normalize_variant(
                            "combat", module, msg.get("variant"))
                        player.combat_modules = modules
                        player.combat_module_variants = variants
                        room.touch()
                        await broadcast_lobby(room)
            elif mtype == "set_drone_module":
                player = room.players.get(ws)
                if player is not None and room.status != "playing":
                    try:
                        slot = int(msg.get("slot", -1))
                    except (TypeError, ValueError):
                        slot = -1
                    if 0 <= slot < 2:
                        module = _normalize_drone(msg.get("module"))
                        drones = list(player.drone_modules)
                        variants = list(player.drone_module_variants)
                        if module:
                            for i, existing in enumerate(drones):
                                if existing == module:
                                    drones[i] = ""
                                    variants[i] = "none"
                        drones[slot] = module
                        variants[slot] = game.normalize_variant(
                            "drone", module, msg.get("variant"))
                        player.drone_modules = drones
                        player.drone_module_variants = variants
                        room.touch()
                        await broadcast_lobby(room)
            elif mtype in ("cmd", "pending", "activate_shield", "activate_weapon",
                           "toggle_chain_mode",
                           "activate_module", "set_teleport_target", "cancel_teleport",
                           "cancel_destiny", "set_bond_target", "cancel_bond",
                           "set_rocket_target", "set_delta_waypoint", "cancel_rocket",
                           "activate_drone", "cancel_leap"):
                player = room.players.get(ws)
                if player is not None and room.status == "playing":
                    await room.queue.put((player, msg))
            elif mtype == "ping":
                await _send(ws, {"type": "pong", "t": msg.get("t")})
    except ConnectionClosed:
        pass
    except Exception:
        traceback.print_exc()
    finally:
        await on_disconnect(ws)


async def main() -> None:
    cleanup_task = asyncio.create_task(_room_cleanup_loop())
    async with websockets.serve(handler, "0.0.0.0", PORT,
                                process_request=process_request):
        print(f"READY http+ws://0.0.0.0:{PORT} max_rooms={room_manager.max_rooms}",
              flush=True)
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
