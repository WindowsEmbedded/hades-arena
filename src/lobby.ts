import {
  WEAPON_KEYS, WEAPONS, SHIELDS, COLORS, COMBAT_MODULES, COMBAT_MODULE_KEYS,
  DRONE_MODULES, DRONE_MODULE_KEYS, MODULE_ICONS, DRONE_MODULE_ICONS,
  LoadoutOption, WeaponKey,
} from './constants.js';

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
  players: Array<{ id: number; name: string; weapon: string; shield: string; combat_modules?: string[]; drone_modules?: string[]; host: boolean }>;
  spectator_count?: number;
}

type SlotKind = 'weapon' | 'shield' | 'combat' | 'drone';

interface SlotDef {
  kind: SlotKind;
  index: number;
  label: string;
}

export class Lobby {
  private onConnectClick?: (url: string, name: string, weapon: string, shield: string, modules: string[], drones: string[]) => void;
  private onStart?: (count: number, cerberusLevel: string) => void;
  private onTestWindow?: (weapon: string) => void;
  private onWeaponChange?: (weapon: string) => void;
  private onShieldChange?: (shield: string) => void;
  private onModuleChange?: (slot: number, module: string) => void;
  private onDroneChange?: (slot: number, module: string) => void;
  private onSpectate?: (url: string, name: string) => void;

  private readonly doc: Document;
  private serverAddr: HTMLInputElement;
  private playerName: HTMLInputElement;
  private slotBar: HTMLDivElement;
  private slotTitle: HTMLDivElement;
  private moduleStripWrap: HTMLDivElement;
  private moduleStrip: HTMLDivElement;
  private connectBtn: HTMLButtonElement;
  private spectateBtn: HTMLButtonElement;
  private statusEl: HTMLDivElement;
  private hostControls: HTMLDivElement;
  private targetCount: HTMLSelectElement;
  private cerberusLevel: HTMLSelectElement;
  private startBtn: HTMLButtonElement;
  private playerList: HTMLUListElement;
  private testWindowBtn: HTMLButtonElement;
  private myId = 0;

  private slots: SlotDef[] = [
    { kind: 'weapon', index: 0, label: '武器' },
    { kind: 'shield', index: 0, label: '护盾' },
    { kind: 'combat', index: 0, label: '战斗1' },
    { kind: 'combat', index: 1, label: '战斗2' },
    { kind: 'combat', index: 2, label: '战斗3' },
    { kind: 'combat', index: 3, label: '战斗4' },
    { kind: 'drone', index: 0, label: '无人机1' },
    { kind: 'drone', index: 1, label: '无人机2' },
  ];
  private activeSlot = 0;
  private weaponKey = 'battery';
  private shieldKey = 'none';
  private combatKeys = ['', '', '', ''];
  private droneKeys = ['', ''];

  constructor(doc: Document, opts: {
    autojoin: boolean;
    defaultName: string;
    defaultWeapon: string;
    defaultShield: string;
    onConnect?: (url: string, name: string, weapon: string, shield: string, modules: string[], drones: string[]) => void;
    onStart?: (count: number, cerberusLevel: string) => void;
    onTestWindow?: (weapon: string) => void;
    onWeaponChange?: (weapon: string) => void;
    onShieldChange?: (shield: string) => void;
    onModuleChange?: (slot: number, module: string) => void;
    onDroneChange?: (slot: number, module: string) => void;
    onSpectate?: (url: string, name: string) => void;
  }) {
    this.doc = doc;
    this.serverAddr = $(doc, 'serverAddr');
    this.playerName = $(doc, 'playerName');
    this.slotBar = $(doc, 'slotBar');
    this.slotTitle = $(doc, 'slotTitle');
    this.moduleStripWrap = $(doc, 'moduleStripWrap');
    this.moduleStrip = $(doc, 'moduleStrip');
    this.connectBtn = $(doc, 'connectBtn');
    this.spectateBtn = $(doc, 'spectateBtn');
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
    this.onModuleChange = opts.onModuleChange;
    this.onDroneChange = opts.onDroneChange;
    this.onSpectate = opts.onSpectate;

    if (opts.defaultWeapon && (WEAPON_KEYS as string[]).includes(opts.defaultWeapon)
        && !WEAPONS[opts.defaultWeapon as WeaponKey]?.hidden) {
      this.weaponKey = opts.defaultWeapon;
    }
    if (opts.defaultShield && SHIELDS[opts.defaultShield]) {
      this.shieldKey = opts.defaultShield;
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
      this.connectBtn.disabled = true;
      this.statusEl.textContent = '连接中…';
      this.onConnectClick?.(url, name, this.weaponKey, this.shieldKey,
                             this.combatKeys.slice(), this.droneKeys.slice());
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

    this.testWindowBtn.addEventListener('click', () => {
      this.onTestWindow?.(this.weaponKey);
    });

    this.renderAll();

    if (opts.autojoin) {
      this.connectBtn.disabled = true;
      this.statusEl.textContent = '自动连接中…';
      this.onConnectClick?.(this.serverAddr.value.trim(), this.playerName.value.trim(),
                             this.weaponKey, this.shieldKey,
                             this.combatKeys.slice(), this.droneKeys.slice());
    }
  }

  setMyId(id: number): void {
    this.myId = id;
  }

  private valueForSlot(def: SlotDef): string {
    if (def.kind === 'weapon') return this.weaponKey;
    if (def.kind === 'shield') return this.shieldKey;
    if (def.kind === 'combat') return this.combatKeys[def.index] || '';
    return this.droneKeys[def.index] || '';
  }

  private setValueForSlot(def: SlotDef, key: string): void {
    if (def.kind === 'weapon') {
      this.weaponKey = key;
    } else if (def.kind === 'shield') {
      this.shieldKey = key;
    } else if (def.kind === 'combat') {
      this.combatKeys[def.index] = key;
    } else {
      this.droneKeys[def.index] = key;
    }
  }

  private moduleLabel(def: SlotDef, key: string): string {
    if (def.kind === 'weapon') return WEAPONS[key as WeaponKey]?.label ?? key;
    if (def.kind === 'shield') return SHIELDS[key]?.label ?? key;
    if (def.kind === 'combat') return key ? (COMBAT_MODULES[key]?.label ?? key) : '无';
    return key ? (DRONE_MODULES[key]?.label ?? key) : '无';
  }

  private moduleIcon(def: SlotDef, key: string): string {
    if (!key || key === 'none') return '';
    if (def.kind === 'drone') return DRONE_MODULE_ICONS[key] ?? '';
    return MODULE_ICONS[key] ?? '';
  }

  private optionsForSlot(def: SlotDef): LoadoutOption[] {
    if (def.kind === 'weapon') {
      return WEAPON_KEYS
        .filter((key) => !WEAPONS[key].hidden)
        .map((key) => ({
          key,
          label: WEAPONS[key].label,
          icon: MODULE_ICONS[key] ?? '',
          variant: 'base' as const,
        }));
    }
    if (def.kind === 'shield') {
      return Object.keys(SHIELDS).map((key) => ({
        key,
        label: SHIELDS[key]?.label ?? key,
        icon: key === 'none' ? '' : (MODULE_ICONS[key] ?? ''),
        variant: 'base' as const,
      }));
    }
    if (def.kind === 'combat') {
      return [
        { key: '', label: '无', icon: '', variant: 'base' as const },
        ...COMBAT_MODULE_KEYS.map((key) => ({
          key,
          label: COMBAT_MODULES[key].label,
          icon: MODULE_ICONS[key] ?? '',
          variant: 'base' as const,
        })),
      ];
    }
    return [
      { key: '', label: '无', icon: '', variant: 'base' as const },
      ...DRONE_MODULE_KEYS.map((key) => ({
        key,
        label: DRONE_MODULES[key].label,
        icon: DRONE_MODULE_ICONS[key] ?? '',
        variant: 'base' as const,
      })),
    ];
  }

  private usedByOtherSlot(def: SlotDef, key: string): boolean {
    if (!key || (def.kind !== 'combat' && def.kind !== 'drone')) return false;
    const values = def.kind === 'combat' ? this.combatKeys : this.droneKeys;
    return values.some((v, i) => i !== def.index && v === key);
  }

  private chooseActiveOption(key: string): void {
    const def = this.slots[this.activeSlot];
    const old = this.valueForSlot(def);
    this.setValueForSlot(def, key);
    if (old !== key) {
      if (def.kind === 'weapon') this.onWeaponChange?.(key);
      else if (def.kind === 'shield') this.onShieldChange?.(key);
      else if (def.kind === 'combat') this.onModuleChange?.(def.index, key);
      else this.onDroneChange?.(def.index, key);
    }
    this.renderAll();
  }

  private renderSlotBar(): void {
    this.slotBar.replaceChildren();
    for (const [i, def] of this.slots.entries()) {
      const value = this.valueForSlot(def);
      const btn = this.doc.createElement('button');
      btn.type = 'button';
      btn.className = 'slotBtn' + (i === this.activeSlot ? ' active' : '');
      btn.title = `${def.label}：${this.moduleLabel(def, value)}`;
      btn.setAttribute('aria-label', btn.title);
      btn.setAttribute('aria-pressed', String(i === this.activeSlot));

      const icon = this.doc.createElement('span');
      icon.className = 'slotIcon';
      const src = this.moduleIcon(def, value);
      if (src) {
        const img = this.doc.createElement('img');
        img.src = src;
        img.alt = '';
        img.draggable = false;
        icon.appendChild(img);
      } else {
        const empty = this.doc.createElement('span');
        empty.className = 'slotEmpty';
        empty.textContent = value && value !== 'none' ? '+' : (def.kind === 'shield' ? '∅' : '+');
        icon.appendChild(empty);
      }
      const name = this.doc.createElement('span');
      name.className = 'slotName';
      name.textContent = def.label;
      btn.appendChild(icon);
      btn.appendChild(name);
      btn.addEventListener('click', () => {
        this.activeSlot = i;
        this.moduleStripWrap.scrollLeft = 0;
        this.renderAll();
      });
      this.slotBar.appendChild(btn);
    }
  }

  private renderModuleStrip(): void {
    const def = this.slots[this.activeSlot];
    const current = this.valueForSlot(def);
    this.slotTitle.textContent = `${def.label} · ${this.moduleLabel(def, current)}`;
    this.moduleStrip.replaceChildren();

    for (const option of this.optionsForSlot(def)) {
      const selected = option.key === current;
      const disabled = this.usedByOtherSlot(def, option.key) && !selected;
      const tile = this.doc.createElement('button');
      tile.type = 'button';
      tile.className = 'loadoutTile' + (selected ? ' selected' : '')
        + (disabled ? ' disabled' : '');
      tile.disabled = disabled;
      tile.title = option.label;
      tile.setAttribute('aria-label', `${def.label}：${option.label}`);
      tile.setAttribute('aria-pressed', String(selected));

      const icon = this.doc.createElement('span');
      icon.className = 'tileIcon';
      if (option.icon) {
        const img = this.doc.createElement('img');
        img.src = option.icon;
        img.alt = option.label;
        img.draggable = false;
        img.loading = 'lazy';
        icon.appendChild(img);
      } else {
        const glyph = this.doc.createElement('span');
        glyph.className = 'noneGlyph';
        glyph.textContent = '∅';
        icon.appendChild(glyph);
      }
      const name = this.doc.createElement('span');
      name.className = 'tileName' + (selected ? ' show' : '');
      name.textContent = option.label;

      tile.appendChild(icon);
      tile.appendChild(name);
      tile.addEventListener('click', () => this.chooseActiveOption(option.key));
      this.moduleStrip.appendChild(tile);
    }
  }

  private renderAll(): void {
    this.renderSlotBar();
    this.renderModuleStrip();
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

    const me = state.players.find((p) => p.id === this.myId);
    if (me) {
      if (me.weapon && WEAPONS[me.weapon as WeaponKey]) this.weaponKey = me.weapon;
      if (me.shield && SHIELDS[me.shield]) this.shieldKey = me.shield;
      this.combatKeys = [0, 1, 2, 3].map((i) => {
        const key = me.combat_modules?.[i] || '';
        return key && COMBAT_MODULES[key] ? key : '';
      });
      this.droneKeys = [0, 1].map((i) => {
        const key = me.drone_modules?.[i] || '';
        return key && DRONE_MODULES[key] ? key : '';
      });
      this.renderAll();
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
