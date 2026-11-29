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


class Room:
    def __init__(self) -> None:
        self.players: Dict[Any, Player] = {}
        self.spectators: Dict[Any, Player] = {}  # 观战者连接（满员开局后加入）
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
            }
            for p in room.players.values()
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
    players = list(room.players.values())
    room.game = game.Game(players, cerberus_level=room.cerberus_level)
    for p in players:
        p.ship_id = str(p.id)
        p.host = (p.ws == room.host_ws)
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
        room.status = "lobby"
        room.target_count = 5
        room.cerberus_level = "off"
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
                if room.status == "playing":
                    full = len(room.players) >= room.target_count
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
                player.weapon_variant = game.normalize_variant(
                    "weapon", player.weapon, msg.get("weapon_variant"))
                player.shield = _normalize_shield(msg.get("shield"))
                player.shield_variant = game.normalize_variant(
                    "shield", player.shield, msg.get("shield_variant"))
                raw_modules = list(msg.get("combat_modules") or [])
                raw_module_variants = list(msg.get("combat_module_variants") or [])
                combat_pairs = [
                    (m, raw_module_variants[i] if i < len(raw_module_variants) else "none")
                    for i, m in enumerate(raw_modules) if m in game.COMBAT_MODULE_KEYS
                ][:4]
                combat_pairs += [("", "none")] * (4 - len(combat_pairs))
                player.combat_modules = [m for m, _v in combat_pairs]
                player.combat_module_variants = [
                    game.normalize_variant("combat", m, v) for m, v in combat_pairs]
                raw_drones = list(msg.get("drone_modules") or [])
                raw_drone_variants = list(msg.get("drone_module_variants") or [])
                drone_pairs = [
                    (m, raw_drone_variants[i] if i < len(raw_drone_variants) else "none")
                    for i, m in enumerate(raw_drones) if m in game.DRONE_MODULE_KEYS
                ][:2]
                drone_pairs += [("", "none")] * (2 - len(drone_pairs))
                player.drone_modules = [m for m, _v in drone_pairs]
                player.drone_module_variants = [
                    game.normalize_variant("drone", m, v) for m, v in drone_pairs]
                room.next_pid += 1
                room.players[ws] = player
                if room.host_ws is None:
                    room.host_ws = ws
                    player.host = True
                await _send(ws, {"type": "welcome",
                                 "player_id": player.id,
                                 "is_host": player.host})
                await broadcast_lobby()
                if room.status == "waiting" and len(room.players) >= room.target_count:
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
                    room.status = "waiting"
                    if len(room.players) >= room.target_count:
                        start_game()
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
