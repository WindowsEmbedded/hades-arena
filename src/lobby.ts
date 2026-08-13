import { WEAPON_KEYS, WEAPONS, SHIELDS, COLORS } from './constants.js';

function $<T extends HTMLElement>(doc: Document, id: string): T {
  const el = doc.getElementById(id);
  if (!el) throw new Error(`missing element #${id}`);
  return el as T;
}

interface LobbyState {
  type: string;
  status: string;
  target_count: number;
  cerberus_level?: string;
  host_id: number | null;
  players: Array<{ id: number; name: string; weapon: string; shield: string; host: boolean }>;
}

export class Lobby {
  private onConnectClick?: (url: string, name: string, weapon: string, shield: string) => void;
  private onStart?: (count: number, cerberusLevel: string) => void;
  private onTestWindow?: (weapon: string) => void;
  private onWeaponChange?: (weapon: string) => void;
  private onShieldChange?: (shield: string) => void;

  private serverAddr: HTMLInputElement;
  private playerName: HTMLInputElement;
  private weapon: HTMLSelectElement;
  private shield: HTMLSelectElement;
  private connectBtn: HTMLButtonElement;
  private statusEl: HTMLDivElement;
  private hostControls: HTMLDivElement;
  private targetCount: HTMLSelectElement;
  private cerberusLevel: HTMLSelectElement;
  private startBtn: HTMLButtonElement;
  private playerList: HTMLUListElement;
  private testWindowBtn: HTMLButtonElement;
  private myId = 0;

  constructor(doc: Document, opts: {
    autojoin: boolean;
    defaultName: string;
    defaultWeapon: string;
    defaultShield: string;
    onConnect?: (url: string, name: string, weapon: string, shield: string) => void;
    onStart?: (count: number, cerberusLevel: string) => void;
    onTestWindow?: (weapon: string) => void;
    onWeaponChange?: (weapon: string) => void;
    onShieldChange?: (shield: string) => void;
  }) {
    this.serverAddr = $(doc, 'serverAddr');
    this.playerName = $(doc, 'playerName');
    this.weapon = $(doc, 'weapon');
    this.shield = $(doc, 'shield');
    this.connectBtn = $(doc, 'connectBtn');
    this.statusEl = $(doc, 'status');
    this.hostControls = $(doc, 'hostControls');
    this.targetCount = $(doc, 'targetCount');
    this.cerberusLevel = $(doc, 'cerberusLevel');
    this.startBtn = $(doc, 'startBtn');
    this.playerList = $(doc, 'playerList');
    this.testWindowBtn = $(doc, 'testWindowBtn');
    this.onConnectClick = opts.onConnect;
    this.onStart = opts.onStart;
    this.onTestWindow = opts.onTestWindow;
    this.onWeaponChange = opts.onWeaponChange;
    this.onShieldChange = opts.onShieldChange;

    this.weapon.replaceChildren();
    for (const key of WEAPON_KEYS) {
      if (WEAPONS[key].hidden) continue;
      const opt = doc.createElement('option');
      opt.value = key;
      opt.textContent = `${WEAPONS[key].label}（15 级）`;
      this.weapon.appendChild(opt);
    }
    if (opts.defaultWeapon && (WEAPON_KEYS as string[]).includes(opts.defaultWeapon)) {
      this.weapon.value = opts.defaultWeapon;
    }
    this.shield.replaceChildren();
    for (const val of Object.keys(SHIELDS)) {
      const opt = doc.createElement('option');
      opt.value = val;
      opt.textContent = SHIELDS[val]?.label ?? val;
      this.shield.appendChild(opt);
    }
    if (opts.defaultShield) this.shield.value = opts.defaultShield;
    if (opts.defaultName) this.playerName.value = opts.defaultName;

    this.targetCount.replaceChildren();
    for (let n = 2; n <= 8; n++) {
      const opt = doc.createElement('option');
      opt.value = String(n);
      opt.textContent = `${n} 人`;
      if (n === 5) opt.selected = true;
      this.targetCount.appendChild(opt);
    }
    this.cerberusLevel.replaceChildren();
    for (const [val, label] of [
      ['off', '关'], ['very_low', '很低'], ['low', '低'], ['mid', '中'], ['high', '高'],
    ]) {
      const opt = doc.createElement('option');
      opt.value = val;
      opt.textContent = label;
      this.cerberusLevel.appendChild(opt);
    }

    this.connectBtn.addEventListener('click', () => {
      const url = this.serverAddr.value.trim() || 'ws://localhost:8765';
      const name = this.playerName.value.trim() || '玩家';
      const weapon = this.weapon.value;
      const shield = this.shield.value;
      this.connectBtn.disabled = true;
      this.statusEl.textContent = '连接中…';
      this.onConnectClick?.(url, name, weapon, shield);
    });

    this.startBtn.addEventListener('click', () => {
      this.onStart?.(Number(this.targetCount.value), this.cerberusLevel.value);
    });

    this.testWindowBtn.addEventListener('click', () => {
      this.onTestWindow?.(this.weapon.value);
    });

    this.weapon.addEventListener('change', () => {
      this.onWeaponChange?.(this.weapon.value);
    });
    this.shield.addEventListener('change', () => {
      this.onShieldChange?.(this.shield.value);
    });

    if (opts.autojoin) {
      this.connectBtn.disabled = true;
      this.statusEl.textContent = '自动连接中…';
      this.onConnectClick?.(this.serverAddr.value.trim(), this.playerName.value.trim(), this.weapon.value, this.shield.value);
    }
  }

  setMyId(id: number): void {
    this.myId = id;
  }

  render(state: LobbyState): void {
    this.playerList.replaceChildren();
    for (const p of state.players) {
      const li = document.createElement('li');
      const dot = document.createElement('span');
      dot.className = 'dot';
      dot.style.background = COLORS[(p.id - 1) % COLORS.length];
      li.appendChild(dot);
      li.appendChild(document.createTextNode(p.name));
      if (p.weapon) {
        const tag = document.createElement('span');
        tag.className = 'tag' + (p.host ? ' host' : '');
        const shieldLabel = p.shield && p.shield !== 'none' ? ` · ${SHIELDS[p.shield]?.label ?? p.shield}` : '';
        tag.textContent = (WEAPONS[p.weapon as keyof typeof WEAPONS]?.label ?? p.weapon) + shieldLabel + (p.host ? ' · 房主' : '');
        li.appendChild(tag);
      }
      this.playerList.appendChild(li);
    }

    const isHost = state.players.some((p) => p.id === this.myId && p.host);
    this.hostControls.style.display = state.status === 'playing' ? 'none'
      : isHost ? 'block' : 'none';
    this.targetCount.value = String(state.target_count);

    if (state.status === 'playing') {
      this.statusEl.textContent = '对战中…';
    } else if (state.status === 'waiting') {
      this.statusEl.textContent = `等待玩家加入（${state.players.length}/${state.target_count}）…`;
    } else {
      this.statusEl.textContent = this.myId
        ? `已加入（${state.players.length} 人），等待房主开始`
        : '';
    }
  }

  setStatus(text: string): void {
    this.statusEl.textContent = text;
  }

  setConnecting(connecting: boolean): void {
    this.connectBtn.disabled = connecting;
  }

  hide(): void {
    document.getElementById('lobby')!.style.display = 'none';
  }

  show(): void {
    document.getElementById('lobby')!.style.display = 'flex';
  }
}
