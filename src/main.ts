import { Connection } from './net.js';
import { Lobby } from './lobby.js';
import { GameScreen, MapInfo } from './game.js';

declare global {
  interface Window {
    electronAPI?: {
      openTestWindow: (name: string, weapon: string) => void;
    };
  }
}

interface GameStartInfo {
  map: MapInfo;
  your_ship: string;
  match_duration: number;
  players: Array<{ id: number; name: string; weapon: string; color: string }>;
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

const lobby = new Lobby(document, {
  autojoin,
  defaultName: params.get('name') || '玩家1',
  defaultWeapon: params.get('weapon') || 'battery',
  defaultShield: params.get('shield') || 'none',
  onConnect: (url, name, weapon, shield, modules, drones) => {
    conn = new Connection(url);
    conn.onOpen = () => {
      conn!.send({ type: 'join', name, weapon, shield, combat_modules: modules || [], drone_modules: drones || [] });
    };
    conn.onClose = () => {
      lobby.setConnecting(false);
      if (!game) lobby.setStatus('连接已断开');
    };
    conn.onError = () => {
      lobby.setStatus('无法连接服务器，请确认服务已启动');
    };
    conn.onMessage = handleMessage;
  },
  onStart: (count, cerberusLevel) => conn?.send({ type: 'start', player_count: count, cerberus_level: cerberusLevel }),
  onWeaponChange: (weapon) => conn?.send({ type: 'set_weapon', weapon }),
  onShieldChange: (shield) => conn?.send({ type: 'set_shield', shield }),
  onModuleChange: (slot, module) => conn?.send({ type: 'set_module', slot, module }),
  onDroneChange: (slot, module) => conn?.send({ type: 'set_drone_module', slot, module }),
  onTestWindow: (weapon) => window.electronAPI?.openTestWindow('', weapon),
});

function handleMessage(raw: unknown): void {
  const msg = raw as Record<string, unknown>;
  switch (msg.type) {
    case 'welcome':
      myId = Number(msg.player_id);
      lobby.setMyId(myId);
      break;
    case 'lobby_state':
      if (gameOverShown) break;
      if (game && msg.status === 'lobby') {
        game.hide();
        game = null;
        lobby.show();
      }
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
      break;
    }
    default:
      break;
  }
}

function startGame(info: GameStartInfo): void {
  gameOverShown = false;
  lobby.hide();
  game = new GameScreen(document, {
    map: info.map,
    myShipId: info.your_ship,
    players: info.players,
    matchDuration: info.match_duration,
    send: (o) => conn?.send(o),
  });
  game.show();
  game.start();
}
