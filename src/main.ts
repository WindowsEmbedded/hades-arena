import { Connection } from './net.js';
import { Lobby, LobbyLoadout, RoomListState, RoomSummary } from './lobby.js';
import { GameScreen, MapInfo } from './game.js';
import { UpdateController } from './update-ui.js';

declare global {
  interface Window {
    electronAPI?: {
      openTestWindow: (name: string, weapon: string) => void;
    };
  }
}

interface GameStartInfo {
  map: MapInfo;
  your_ship: string | null;  // 观战者为 null
  match_duration: number;
  players: Array<{ id: number; name: string; weapon: string; weapon_variant?: string; color: string }>;
  spectator?: boolean;
}

const params = new URLSearchParams(location.search);
const autojoin = params.get('autojoin') === '1';

// Mobile/browser: when the page is served from a remote host, default the
// websocket address to that same host so the phone talks to the game server.
if (location.hostname && location.hostname !== 'localhost' && location.hostname !== '127.0.0.1') {
  const addrEl = document.getElementById('serverAddr') as HTMLInputElement | null;
  if (addrEl) addrEl.value = `ws://${location.hostname}:${location.port || 8765}`;
}

let conn: Connection | null = null;
let myId = 0;
let game: GameScreen | null = null;
let gameOverShown = false;
let spectating = false;
let inRoom = false;
let roomClosed = false;

function loadoutPayload(loadout: LobbyLoadout): Record<string, unknown> {
  return {
    weapon: loadout.weapon,
    weapon_variant: loadout.weaponVariant,
    shield: loadout.shield,
    shield_variant: loadout.shieldVariant,
    combat_modules: loadout.combatModules,
    combat_module_variants: loadout.combatModuleVariants,
    drone_modules: loadout.droneModules,
    drone_module_variants: loadout.droneModuleVariants,
  };
}

const lobby = new Lobby(document, {
  autojoin,
  defaultName: params.get('name') || '玩家1',
  defaultWeapon: params.get('weapon') || 'battery',
  defaultShield: params.get('shield') || 'none',
  onConnect: (url: string, name: string, loadout: LobbyLoadout) => {
    openConnection(url, () => {
      lobby.setConnected(true);
      conn!.send({ type: 'list_rooms' });
      if (autojoin) {
        conn!.send({ type: 'quick_join', name, ...loadoutPayload(loadout) });
      }
    });
  },
  onCreateRoom: (roomName: string, loadout: LobbyLoadout) => {
    conn?.send({
      type: 'create_room',
      name: lobby.playerNameValue(),
      room_name: roomName,
      ...loadoutPayload(loadout),
    });
  },
  onJoinRoom: (roomNo: number, loadout: LobbyLoadout) => conn?.send({
    type: 'join_room',
    room_no: roomNo,
    name: lobby.playerNameValue(),
    ...loadoutPayload(loadout),
  }),
  onSearchRoom: (roomNo: number) => conn?.send({ type: 'search_room', room_no: roomNo }),
  onRefreshRooms: () => conn?.send({ type: 'list_rooms' }),
  onLeaveRoom: () => {
    inRoom = false;
    conn?.send({ type: 'leave_room' });
  },
  onStart: (count, cerberusLevel) => conn?.send({ type: 'start', player_count: count, cerberus_level: cerberusLevel }),
  onRoomSettings: (count, cerberusLevel) => conn?.send({
    type: 'set_room_settings', player_count: count, cerberus_level: cerberusLevel,
  }),
  onAiCount: (count) => conn?.send({ type: 'set_ai_count', count }),
  onAiTemplateChange: (template) => conn?.send({
    type: 'set_ai_template',
    weapon: template.weapon, weapon_variant: template.weaponVariant,
    shield: template.shield, shield_variant: template.shieldVariant,
    combat_modules: template.combatModules,
    combat_module_variants: template.combatModuleVariants,
    drone_modules: template.droneModules,
    drone_module_variants: template.droneModuleVariants,
  }),
  onWeaponChange: (weapon, variant) => {
    if (inRoom) conn?.send({ type: 'set_weapon', weapon, variant });
  },
  onShieldChange: (shield, variant) => {
    if (inRoom) conn?.send({ type: 'set_shield', shield, variant });
  },
  onModuleChange: (slot, module, variant) => {
    if (inRoom) conn?.send({ type: 'set_module', slot, module, variant });
  },
  onDroneChange: (slot, module, variant) => {
    if (inRoom) conn?.send({ type: 'set_drone_module', slot, module, variant });
  },
  onTestWindow: (weapon) => window.electronAPI?.openTestWindow('', weapon),
});

const updater = new UpdateController(document);
updater.init();

function openConnection(url: string, onOpenSend: () => void): void {
  conn?.close();
  conn = new Connection(url);
  conn.onOpen = onOpenSend;
  conn.onClose = (event) => {
    lobby.setConnecting(false);
    lobby.setConnected(false);
    if (!game) {
      lobby.setStatus(event.reason ? `连接已断开：${event.reason}` : '连接已断开');
    }
  };
  conn.onError = () => {
    lobby.setConnecting(false);
    lobby.setStatus('无法连接服务器，请确认服务已启动');
  };
  conn.onMessage = handleMessage;
}

function handleMessage(raw: unknown): void {
  const msg = raw as Record<string, unknown>;
  switch (msg.type) {
    case 'welcome':
      myId = Number(msg.player_id);
      lobby.setMyId(myId);
      inRoom = true;
      if (msg.room_no) {
        lobby.enterRoom(Number(msg.room_no), String(msg.room_name || `房间 ${msg.room_no}`));
      }
      break;
    case 'room_list':
      lobby.renderRoomList(msg as unknown as RoomListState);
      if (!inRoom && !gameOverShown && msg.rooms) {
        lobby.setStatus('请选择房间，或输入房间号搜索');
      }
      break;
    case 'room_search_result':
      lobby.showSearchResult((msg as { room: RoomSummary }).room);
      break;
    case 'lobby_state':
      if (gameOverShown) break;
      inRoom = true;
      lobby.render(msg as never);
      break;
    case 'game_start':
      startGame(msg as unknown as GameStartInfo);
      break;
    case 'state':
      if (game) game.updateState(msg as never);
      break;
    case 'game_over': {
      const ranking = (msg.ranking as Array<{
        rank: number; name: string; weapon: string; alive: boolean;
      }>);
      game?.showGameOver(ranking);
      gameOverShown = true;
      const stayBtn = document.getElementById('stayBtn') as HTMLButtonElement | null;
      if (stayBtn) stayBtn.style.display = 'none';
      break;
    }
    case 'room_closed': {
      inRoom = false;
      roomClosed = true;
      const reason = String(msg.reason || '');
      const message = reason === 'match_finished' ? '对局结束，房间已关闭'
        : reason === 'idle_timeout' ? '房间长时间未开局，已自动关闭'
          : '房间已关闭';
      if (!gameOverShown) {
        game?.hide();
        game = null;
        lobby.showRoomBrowser(message);
        lobby.show();
      }
      conn?.send({ type: 'list_rooms' });
      break;
    }
    case 'error':
      lobby.showError(String(msg.message || '服务器错误'), String(msg.code || ''));
      break;
    default:
      break;
  }
}

function startGame(info: GameStartInfo): void {
  gameOverShown = false;
  roomClosed = false;
  spectating = !!info.spectator;
  lobby.hide();
  if (game) game.hide();
  game = new GameScreen(document, {
    map: info.map,
    myShipId: info.your_ship,  // 观战者为 null：无己方舰船视角
    spectator: !!info.spectator,
    players: info.players,
    matchDuration: info.match_duration,
    send: (o) => conn?.send(o),
    onReturnToRooms: returnToRoomList,
  });
  game.show();
  game.start();
}

function returnToRoomList(): void {
  // Normally the room has already closed. If this is called while the room is
  // still active (for example from a stale overlay), explicitly detach first
  // so the server and client cannot disagree about room membership.
  const leaveCurrentRoom = inRoom && !roomClosed;
  game?.hide();
  game = null;
  gameOverShown = false;
  spectating = false;
  inRoom = false;
  const message = roomClosed ? '对局结束，请选择或创建新房间' : '已返回房间列表';
  roomClosed = false;
  lobby.showRoomBrowser(message);
  lobby.show();
  if (leaveCurrentRoom) conn?.send({ type: 'leave_room' });
  conn?.send({ type: 'list_rooms' });
}
