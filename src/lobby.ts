import { WEAPON_KEYS, WEAPONS, SHIELDS, COLORS, COMBAT_MODULES, COMBAT_MODULE_KEYS, DRONE_MODULES, DRONE_MODULE_KEYS } from './constants.js';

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
  record_replay?: boolean;
  host_id: number | null;
  players: Array<{ id: number; name: string; weapon: string; shield: string; combat_modules?: string[]; drone_modules?: string[]; host: boolean }>;
  spectator_count?: number;
}

export class Lobby {
  private onConnectClick?: (url: string, name: string, weapon: string, shield: string, modules: string[], drones: string[]) => void;
  private onStart?: (count: number, cerberusLevel: string) => void;
  private onRecordChange?: (record: boolean) => void;
  private onTestWindow?: (weapon: string) => void;
  private onWeaponChange?: (weapon: string) => void;
  private onShieldChange?: (shield: string) => void;
  private onModuleChange?: (slot: number, module: string) => void;
  private onDroneChange?: (slot: number, module: string) => void;
  private onSpectate?: (url: string, name: string) => void;
  private onExport?: (payload: { weapon: string; shield: string; combat_modules: string[]; drone_modules: string[] }) => void;

  private serverAddr: HTMLInputElement;
  private playerName: HTMLInputElement;
  private weapon: HTMLSelectElement;
  private shield: HTMLSelectElement;
  private moduleSelects: HTMLSelectElement[] = [];
  private droneSelects: HTMLSelectElement[] = [];
  private connectBtn: HTMLButtonElement;
  private spectateBtn: HTMLButtonElement;
  private exportBtn: HTMLButtonElement;
  private statusEl: HTMLDivElement;
  private hostControls: HTMLDivElement;
  private targetCount: HTMLSelectElement;
  private cerberusLevel: HTMLSelectElement;
  private startBtn: HTMLButtonElement;
  private recordReplay: HTMLInputElement;
  private playerList: HTMLUListElement;
  private testWindowBtn: HTMLButtonElement;
  private myId = 0;

  constructor(doc: Document, opts: {
    autojoin: boolean;
    defaultName: string;
    defaultWeapon: string;
    defaultShield: string;
    onConnect?: (url: string, name: string, weapon: string, shield: string, modules: string[], drones: string[]) => void;
    onStart?: (count: number, cerberusLevel: string) => void;
    onRecordChange?: (record: boolean) => void;
    onTestWindow?: (weapon: string) => void;
    onWeaponChange?: (weapon: string) => void;
    onShieldChange?: (shield: string) => void;
    onModuleChange?: (slot: number, module: string) => void;
    onDroneChange?: (slot: number, module: string) => void;
    onSpectate?: (url: string, name: string) => void;
    onExport?: (payload: { weapon: string; shield: string; combat_modules: string[]; drone_modules: string[] }) => void;
  }) {
    this.serverAddr = $(doc, 'serverAddr');
    this.playerName = $(doc, 'playerName');
    this.weapon = $(doc, 'weapon');
    this.shield = $(doc, 'shield');
    this.moduleSelects = [1, 2, 3, 4].map((n) => $(doc, `module${n}`));
    this.droneSelects = [1, 2].map((n) => $(doc, `drone${n}`));
    this.connectBtn = $(doc, 'connectBtn');
    this.spectateBtn = $(doc, 'spectateBtn');
    this.exportBtn = $(doc, 'exportBtn');
    this.statusEl = $(doc, 'status');
    this.hostControls = $(doc, 'hostControls');
    this.targetCount = $(doc, 'targetCount');
    this.cerberusLevel = $(doc, 'cerberusLevel');
    this.startBtn = $(doc, 'startBtn');
    this.recordReplay = $(doc, 'recordReplay');
    this.playerList = $(doc, 'playerList');
    this.testWindowBtn = $(doc, 'testWindowBtn');
    this.onConnectClick = opts.onConnect;
    this.onStart = opts.onStart;
    this.onRecordChange = opts.onRecordChange;
    this.onTestWindow = opts.onTestWindow;
    this.onWeaponChange = opts.onWeaponChange;
    this.onShieldChange = opts.onShieldChange;
    this.onModuleChange = opts.onModuleChange;
    this.onDroneChange = opts.onDroneChange;
    this.onSpectate = opts.onSpectate;
    this.onExport = opts.onExport;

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
    for (const [i, sel] of this.moduleSelects.entries()) {
      sel.replaceChildren();
      const empty = doc.createElement('option');
      empty.value = '';
      empty.textContent = '无';
      sel.appendChild(empty);
      for (const key of COMBAT_MODULE_KEYS) {
        const opt = doc.createElement('option');
        opt.value = key;
        opt.textContent = COMBAT_MODULES[key].label;
        sel.appendChild(opt);
      }
      sel.addEventListener('change', () => {
        this.updateModuleOptions();
        this.onModuleChange?.(i, sel.value);
      });
    }
    for (const [i, sel] of this.droneSelects.entries()) {
      sel.replaceChildren();
      const empty = doc.createElement('option');
      empty.value = '';
      empty.textContent = '无';
      sel.appendChild(empty);
      for (const key of DRONE_MODULE_KEYS) {
        const opt = doc.createElement('option');
        opt.value = key;
        opt.textContent = DRONE_MODULES[key].label;
        sel.appendChild(opt);
      }
      sel.addEventListener('change', () => {
        this.updateDroneOptions();
        this.onDroneChange?.(i, sel.value);
      });
    }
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
      this.onConnectClick?.(url, name, weapon, shield, this.moduleSelects.map((sel) => sel.value), this.droneSelects.map((sel) => sel.value));
    });

    this.exportBtn.addEventListener('click', () => {
      this.onExport?.({
        weapon: this.weapon.value,
        shield: this.shield.value,
        combat_modules: this.moduleSelects.map((sel) => sel.value),
        drone_modules: this.droneSelects.map((sel) => sel.value),
      });
    });

    this.spectateBtn.addEventListener('click', () => {
      const url = this.serverAddr.value.trim() || 'ws://localhost:8765';
      const name = this.playerName.value.trim() || '玩家';
      this.spectateBtn.disabled = true;
      this.statusEl.textContent = '观战连接中…';
      this.onSpectate?.(url, name);
    });

    this.startBtn.addEventListener('click', () => {
      this.onStart?.(Number(this.targetCount.value), this.cerberusLevel.value);
    });
    this.recordReplay.addEventListener('change', () => {
      this.onRecordChange?.(this.recordReplay.checked);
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
    this.updateModuleOptions();

    if (opts.autojoin) {
      this.connectBtn.disabled = true;
      this.statusEl.textContent = '自动连接中…';
      this.onConnectClick?.(this.serverAddr.value.trim(), this.playerName.value.trim(), this.weapon.value, this.shield.value, this.moduleSelects.map((sel) => sel.value), this.droneSelects.map((sel) => sel.value));
    }
  }

  setMyId(id: number): void {
    this.myId = id;
  }

  private updateModuleOptions(): void {
    const chosen = this.moduleSelects.map((s) => s.value).filter(Boolean);
    for (const sel of this.moduleSelects) {
      for (const opt of [...sel.options]) {
        if (opt.value === '') continue;
        opt.disabled = chosen.includes(opt.value) && sel.value !== opt.value;
      }
    }
  }

  private updateDroneOptions(): void {
    const chosen = this.droneSelects.map((s) => s.value).filter(Boolean);
    for (const sel of this.droneSelects) {
      for (const opt of [...sel.options]) {
        if (opt.value === '') continue;
        opt.disabled = chosen.includes(opt.value) && sel.value !== opt.value;
      }
    }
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
    this.recordReplay.checked = !!state.record_replay;
    const me = state.players.find((p) => p.id === this.myId);
    if (me && me.combat_modules) {
      for (const [i, sel] of this.moduleSelects.entries()) {
        sel.value = me.combat_modules[i] || '';
      }
      this.updateModuleOptions();
    }
    if (me && me.drone_modules) {
      for (const [i, sel] of this.droneSelects.entries()) {
        sel.value = me.drone_modules[i] || '';
      }
      this.updateDroneOptions();
    }

    if (state.status === 'playing') {
      const watching = state.spectator_count || 0;
      this.statusEl.textContent = watching > 0 ? `对战中…（观战中 ${watching}）` : '对战中…';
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
    this.spectateBtn.disabled = connecting;
  }

  hide(): void {
    document.getElementById('lobby')!.style.display = 'none';
  }

  show(): void {
    document.getElementById('lobby')!.style.display = 'flex';
  }
}
