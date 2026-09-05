import { Connection } from './net.js';
import { Lobby } from './lobby.js';
import { GameScreen, MapInfo } from './game.js';

declare global {
  interface Window {
    electronAPI?: {
      openTestWindow: (name: string, weapon: string) => void;
      saveLoadout?: (payload: unknown) => Promise<{ ok: boolean; path?: string } | undefined>;
    };
  }
}

interface GameStartInfo {
  map: MapInfo;
  your_ship: string | null;  // 观战者为 null
  match_duration: number;
  players: Array<{ id: number; name: string; weapon: string; color: string }>;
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

const lobby = new Lobby(document, {
  autojoin,
  defaultName: params.get('name') || '玩家1',
  defaultWeapon: params.get('weapon') || 'battery',
  defaultShield: params.get('shield') || 'none',
  onConnect: (url, name, weapon, shield, modules, drones) => {
    openConnection(url, () => {
      conn!.send({ type: 'join', name, weapon, shield, combat_modules: modules || [], drone_modules: drones || [] });
    });
  },
  onSpectate: (url, name) => {
    openConnection(url, () => {
      conn!.send({ type: 'join', name, spectate: true });
    });
  },
  onExport: (payload) => {
    const api = window.electronAPI;
    if (api?.saveLoadout) {
      api.saveLoadout(payload).then((res) => {
        lobby.setStatus(res?.ok && res.path ? `已导出到 ${res.path}` : '导出失败');
      }).catch(() => lobby.setStatus('导出失败'));
    } else {
      // 浏览器端：下载 loadout.json
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'loadout.json';
      a.click();
      URL.revokeObjectURL(url);
      lobby.setStatus('已下载 loadout.json，请放到 ai/loadout.json');
    }
  },
  onStart: (count, cerberusLevel) => conn?.send({ type: 'start', player_count: count, cerberus_level: cerberusLevel }),
  onRecordChange: (record) => conn?.send({ type: 'set_record', record }),
  onWeaponChange: (weapon) => conn?.send({ type: 'set_weapon', weapon }),
  onShieldChange: (shield) => conn?.send({ type: 'set_shield', shield }),
  onModuleChange: (slot, module) => conn?.send({ type: 'set_module', slot, module }),
  onDroneChange: (slot, module) => conn?.send({ type: 'set_drone_module', slot, module }),
  onTestWindow: (weapon) => window.electronAPI?.openTestWindow('', weapon),
});

function openConnection(url: string, onOpenSend: () => void): void {
  conn = new Connection(url);
  conn.onOpen = onOpenSend;
  conn.onClose = () => {
    lobby.setConnecting(false);
    if (!game) lobby.setStatus('连接已断开');
  };
  conn.onError = () => {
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
      // 观战者结束时可选择留在对局（继续观看下一局）或返回大厅
      const stayBtn = document.getElementById('stayBtn') as HTMLButtonElement | null;
      if (stayBtn) {
        stayBtn.style.display = spectating ? 'block' : 'none';
        stayBtn.onclick = () => { game?.hideGameOver(); };
      }
      break;
    }
    case 'error':
      // 例如「对战中，暂时无法加入」「观战人数已满」等提示
      lobby.setStatus(String(msg.message || '服务器错误'));
      conn?.close();
      break;
    default:
      break;
  }
}

function startGame(info: GameStartInfo): void {
  gameOverShown = false;
  spectating = !!info.spectator;
  lobby.hide();
  if (game) {
    // 观战者选择「留在对局」后，服务器开启下一局：复用画面继续观看
    game.reset({ map: info.map, players: info.players, matchDuration: info.match_duration });
    return;
  }
  game = new GameScreen(document, {
    map: info.map,
    myShipId: info.your_ship,  // 观战者为 null：无己方舰船视角
    spectator: !!info.spectator,
    players: info.players,
    matchDuration: info.match_duration,
    send: (o) => conn?.send(o),
  });
  game.show();
  game.start();
}
