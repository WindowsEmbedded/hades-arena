"""WebSocket lobby + authoritative game loop for Hades Arena."""
from __future__ import annotations

import asyncio
import json
import mimetypes
import os
import posixpath
import sys
import traceback
from pathlib import Path
from typing import Any, Dict, Optional

import websockets
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Response

import game
from player_ai import AIController

PORT = int(os.environ.get("PORT", "8765"))
SPECTATOR_LIMIT = 20  # 观战人数上限


if getattr(sys, "frozen", False):
    # PyInstaller onefile: web assets are extracted next to the bundled code
    ROOT = Path(getattr(sys, "_MEIPASS"))
else:
    ROOT = Path(__file__).resolve().parent.parent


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
    """Websocket upgrades pass through; everything else is served as static files."""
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
        self.combat_modules: list = ["", "", "", ""]  # 4 combat module slots
        self.combat_module_variants: list = ["none", "none", "none", "none"]
        self.drone_modules: list = ["", ""]  # 2 drone module slots
        self.drone_module_variants: list = ["none", "none"]
        self.spectator = False  # 观战者：不占玩家名额、无 ship_id
        self.is_ai = False


class Room:
    def __init__(self) -> None:
        self.players: Dict[Any, Player] = {}
        self.spectators: Dict[Any, Player] = {}  # 观战者连接（满员开局后加入）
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


room = Room()


def _normalize_weapon(weapon: Any) -> str:
    return weapon if weapon in game.WEAPONS else "battery"


def _normalize_shield(shield: Any) -> str:
    return shield if shield in game.SHIELDS else "none"


def _normalize_module(module: Any) -> str:
    return module if module in game.COMBAT_MODULE_KEYS else ""


def _normalize_drone(module: Any) -> str:
    return module if module in game.DRONE_MODULE_KEYS else ""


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


def _all_players() -> list[Player]:
    return [*room.players.values(), *room.ai_players]


def _ai_difficulty() -> str:
    return "high" if room.cerberus_level == "off" else room.cerberus_level


def _sync_ai_players() -> None:
    """Resize persistent lobby AI records and apply the shared template."""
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


async def _send(ws, obj: Dict[str, Any]) -> None:
    await ws.send(json.dumps(obj, ensure_ascii=False))


async def broadcast(obj: Dict[str, Any]) -> None:
    dead = []
    for ws, _player in list(room.players.items()) + list(room.spectators.items()):
        try:
            await _send(ws, obj)
        except Exception:
            dead.append(ws)
    for ws in dead:
        room.players.pop(ws, None)
        room.spectators.pop(ws, None)


def lobby_payload() -> Dict[str, Any]:
    host_player = room.players.get(room.host_ws) if room.host_ws is not None else None
    return {
        "type": "lobby_state",
        "status": room.status,
        "target_count": room.target_count,
        "cerberus_level": room.cerberus_level,
        "ai_count": room.ai_count,
        "ai_template": room.ai_template,
        "ai_difficulty": _ai_difficulty(),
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
            for p in _all_players()
        ],
    }


async def broadcast_lobby() -> None:
    await broadcast(lobby_payload())


async def _send_game_start(ws, ship_id: Optional[str], spectator: bool = False) -> None:
    """给单个连接补发对局开始消息（观战者在开局后加入时使用）。"""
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


def start_game() -> None:
    _sync_ai_players()
    players = _all_players()
    room.game = game.Game(players, cerberus_level=room.cerberus_level)
    for p in players:
        p.ship_id = str(p.id)
        p.host = (p.ws == room.host_ws)
    room.ai_controllers = [
        AIController(room.game, ai.ship_id, _ai_difficulty())
        for ai in room.ai_players if ai.ship_id
    ]
    room.status = "playing"
    room.loop_task = asyncio.create_task(game_loop())


async def game_loop() -> None:
    g = room.game
    assert g is not None
    try:
        for p in room.players.values():
            await _send_game_start(p.ws, p.ship_id, spectator=False)
        # 留在对局的观战者：下一局开赛时同样收到 game_start（前端复用画面继续观看）
        for ws in list(room.spectators):
            await _send_game_start(ws, None, spectator=True)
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
            await broadcast({"type": "state", **g.snapshot()})
            if not room.players and not room.spectators:
                break  # 玩家全部退出后，观战者仍在则继续推进到对局结束
            await asyncio.sleep(game.TICK_DT)
        await broadcast({"type": "game_over", "ranking": g.ranking})
    except Exception:
        traceback.print_exc()
    finally:
        room.game = None
        # 观战连接跨局保留：选择「留在对局」的观战者可在下一局继续观看；
        # 连接断开时由 on_disconnect 清理。
        for p in room.players.values():
            p.ship_id = None
        for ai in room.ai_players:
            ai.ship_id = None
        room.ai_controllers = []
        room.status = "lobby"
        room.target_count = 5
        room.cerberus_level = "off"
        _sync_ai_players()
        await broadcast_lobby()


async def on_disconnect(ws) -> None:
    spectator = room.spectators.pop(ws, None)
    player = room.players.pop(ws, None)
    if player is None:
        if spectator is not None:
            await broadcast_lobby()
        return
    if room.host_ws == ws:
        room.host_ws = next(iter(room.players), None)
        if room.host_ws is not None:
            room.players[room.host_ws].host = True
    if room.status == "playing" and room.game is not None and player.ship_id:
        ship = room.game.ships.get(player.ship_id)
        if ship is not None and ship.alive:
            ship.alive = False
            ship.waypoints = []
            ship.target_id = None
            room.game._death_counter += 1
            ship.death_order = room.game._death_counter
    await broadcast_lobby()


async def handler(ws) -> None:
    try:
        async for raw in ws:
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            mtype = msg.get("type")
            if mtype == "join":
                if (room.status == "waiting"
                        and len(_all_players()) >= room.target_count):
                    await _send(ws, {"type": "error", "message": "房间已满"})
                    continue
                if room.status == "playing":
                    full = len(_all_players()) >= room.target_count
                    if msg.get("spectate") and full:
                        # 满员且开局：接受观战连接
                        if len(room.spectators) >= SPECTATOR_LIMIT:
                            await _send(ws, {"type": "error", "message": "观战人数已满（20）"})
                            continue
                        spec = Player(
                            room.next_pid,
                            str(msg.get("name") or f"观众{room.next_pid}")[:16],
                            "battery", ws,
                        )
                        spec.spectator = True
                        room.next_pid += 1
                        room.spectators[ws] = spec
                        await _send(ws, {"type": "welcome",
                                         "player_id": spec.id,
                                         "is_host": False,
                                         "spectator": True})
                        await _send_game_start(ws, None, spectator=True)
                        continue
                    if msg.get("spectate"):
                        await _send(ws, {"type": "error", "message": "对战中且未满员，无法观战"})
                        continue
                    await _send(ws, {"type": "error", "message": "对战中，暂时无法加入"})
                    continue
                player = Player(
                    room.next_pid,
                    str(msg.get("name") or f"玩家{room.next_pid}")[:16],
                    _normalize_weapon(msg.get("weapon")),
                    ws,
                )
                _apply_loadout(player, _normalize_loadout(msg))
                room.next_pid += 1
                room.players[ws] = player
                if room.host_ws is None:
                    room.host_ws = ws
                    player.host = True
                if room.status != "playing":
                    _sync_ai_players()
                await _send(ws, {"type": "welcome",
                                 "player_id": player.id,
                                 "is_host": player.host})
                await broadcast_lobby()
                if room.status == "waiting" and len(_all_players()) >= room.target_count:
                    start_game()
            elif mtype == "start":
                player = room.players.get(ws)
                if player is not None and player.host and room.status in ("lobby", "waiting"):
                    try:
                        room.target_count = max(2, min(8, int(msg.get("player_count", 5))))
                    except (TypeError, ValueError):
                        room.target_count = 5
                    level = str(msg.get("cerberus_level", "off"))
                    room.cerberus_level = level if level in game.CERBERUS_LEVELS else "off"
                    _sync_ai_players()
                    room.status = "waiting"
                    if len(_all_players()) >= room.target_count:
                        start_game()
                    await broadcast_lobby()
            elif mtype == "set_room_settings":
                player = room.players.get(ws)
                if player is not None and player.host and room.status != "playing":
                    try:
                        room.target_count = max(2, min(8, int(msg.get("player_count", 5))))
                    except (TypeError, ValueError):
                        room.target_count = 5
                    level = str(msg.get("cerberus_level", "off"))
                    room.cerberus_level = level if level in game.CERBERUS_LEVELS else "off"
                    _sync_ai_players()
                    if room.status == "waiting" and len(_all_players()) >= room.target_count:
                        start_game()
                    await broadcast_lobby()
            elif mtype == "set_ai_count":
                player = room.players.get(ws)
                if player is not None and player.host and room.status != "playing":
                    try:
                        requested = int(msg.get("count", 0))
                    except (TypeError, ValueError):
                        requested = 0
                    room.ai_count = max(0, min(7, requested))
                    _sync_ai_players()
                    if room.status == "waiting" and len(_all_players()) >= room.target_count:
                        start_game()
                    await broadcast_lobby()
            elif mtype == "set_ai_template":
                player = room.players.get(ws)
                if player is not None and player.host and room.status != "playing":
                    room.ai_template = _normalize_loadout(msg)
                    _sync_ai_players()
                    await broadcast_lobby()
            elif mtype == "set_weapon":
                player = room.players.get(ws)
                if player is not None and room.status != "playing":
                    player.weapon = _normalize_weapon(msg.get("weapon"))
                    player.weapon_variant = game.normalize_variant(
                        "weapon", player.weapon, msg.get("variant"))
                    await broadcast_lobby()
            elif mtype == "set_shield":
                player = room.players.get(ws)
                if player is not None and room.status != "playing":
                    player.shield = _normalize_shield(msg.get("shield"))
                    player.shield_variant = game.normalize_variant(
                        "shield", player.shield, msg.get("variant"))
                    await broadcast_lobby()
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
                            for i, m in enumerate(modules):
                                if m == module:
                                    modules[i] = ""
                                    variants[i] = "none"
                        modules[slot] = module
                        variants[slot] = game.normalize_variant(
                            "combat", module, msg.get("variant"))
                        player.combat_modules = modules
                        player.combat_module_variants = variants
                        await broadcast_lobby()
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
                            for i, d in enumerate(drones):
                                if d == module:
                                    drones[i] = ""
                                    variants[i] = "none"
                        drones[slot] = module
                        variants[slot] = game.normalize_variant(
                            "drone", module, msg.get("variant"))
                        player.drone_modules = drones
                        player.drone_module_variants = variants
                        await broadcast_lobby()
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
    async with websockets.serve(handler, "0.0.0.0", PORT,
                                process_request=process_request):
        print(f"READY http+ws://0.0.0.0:{PORT}", flush=True)
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
