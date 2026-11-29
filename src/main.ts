import { Connection } from './net.js';
import { Lobby, LobbyLoadout } from './lobby.js';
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

const lobby = new Lobby(document, {
  autojoin,
  defaultName: params.get('name') || '玩家1',
  defaultWeapon: params.get('weapon') || 'battery',
  defaultShield: params.get('shield') || 'none',
  onConnect: (url: string, name: string, loadout: LobbyLoadout) => {
    openConnection(url, () => {
      conn!.send({
        type: 'join', name,
        weapon: loadout.weapon, weapon_variant: loadout.weaponVariant,
        shield: loadout.shield, shield_variant: loadout.shieldVariant,
        combat_modules: loadout.combatModules,
        combat_module_variants: loadout.combatModuleVariants,
        drone_modules: loadout.droneModules,
        drone_module_variants: loadout.droneModuleVariants,
      });
    });
  },
  onSpectate: (url, name) => {
    openConnection(url, () => {
      conn!.send({ type: 'join', name, spectate: true });
    });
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
  onWeaponChange: (weapon, variant) => conn?.send({ type: 'set_weapon', weapon, variant }),
  onShieldChange: (shield, variant) => conn?.send({ type: 'set_shield', shield, variant }),
  onModuleChange: (slot, module, variant) => conn?.send({ type: 'set_module', slot, module, variant }),
  onDroneChange: (slot, module, variant) => conn?.send({ type: 'set_drone_module', slot, module, variant }),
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
