import {
  WEAPON_KEYS, WEAPONS, SHIELDS, COLORS, COMBAT_MODULES, COMBAT_MODULE_KEYS,
  DRONE_MODULES, DRONE_MODULE_KEYS, MODULE_ICONS, DRONE_MODULE_ICONS,
  LoadoutOption, ModuleVariant, MODULE_VARIANTS, moduleDisplayName,
  variantSwatchColor, WeaponKey,
} from './constants.js';

function $<T extends HTMLElement>(doc: Document, id: string): T {
  const el = doc.getElementById(id);
  if (!el) throw new Error(`missing element #${id}`);
  return el as T;
}

export interface RoomSummary {
  room_no: number;
  name: string;
  status: string;
  player_count: number;
  human_count: number;
  target_count: number;
  spectator_count: number;
  host_name: string;
}

export interface RoomListState {
  max_rooms: number;
  rooms: RoomSummary[];
}

interface LobbyState {
  type: string;
  room_no?: number;
  room_name?: string;
  status: string;
  target_count: number;
  cerberus_level?: string;
  ai_count?: number;
  ai_difficulty?: string;
  ai_template?: {
    weapon?: string;
    weapon_variant?: ModuleVariant;
    shield?: string;
    shield_variant?: ModuleVariant;
    combat_modules?: string[];
    combat_module_variants?: ModuleVariant[];
    drone_modules?: string[];
    drone_module_variants?: ModuleVariant[];
  };
  host_id: number | null;
  players: Array<{
    id: number; name: string; weapon: string; weapon_variant?: ModuleVariant;
    shield: string; shield_variant?: ModuleVariant;
    combat_modules?: string[]; combat_module_variants?: ModuleVariant[];
    drone_modules?: string[]; drone_module_variants?: ModuleVariant[];
    host: boolean;
    is_ai?: boolean;
  }>;
  spectator_count?: number;
}

export interface LobbyLoadout {
  weapon: string;
  weaponVariant: ModuleVariant;
  shield: string;
  shieldVariant: ModuleVariant;
  combatModules: string[];
  combatModuleVariants: ModuleVariant[];
  droneModules: string[];
  droneModuleVariants: ModuleVariant[];
}

type SlotKind = 'weapon' | 'shield' | 'combat' | 'drone';

interface SlotDef {
  kind: SlotKind;
  index: number;
  label: string;
}

export class Lobby {
  private onConnectClick?: (url: string, name: string, loadout: LobbyLoadout) => void;
  private onStart?: (count: number, cerberusLevel: string) => void;
  private onRoomSettings?: (count: number, cerberusLevel: string) => void;
  private onAiCount?: (count: number) => void;
  private onAiTemplateChange?: (template: LobbyLoadout) => void;
  private onTestWindow?: (weapon: string, variant: ModuleVariant) => void;
  private onWeaponChange?: (weapon: string, variant: ModuleVariant) => void;
  private onShieldChange?: (shield: string, variant: ModuleVariant) => void;
  private onModuleChange?: (slot: number, module: string, variant: ModuleVariant) => void;
  private onDroneChange?: (slot: number, module: string, variant: ModuleVariant) => void;
  private onCreateRoom?: (name: string, loadout: LobbyLoadout) => void;
  private onJoinRoom?: (roomNo: number, loadout: LobbyLoadout) => void;
  private onSearchRoom?: (roomNo: number) => void;
  private onRefreshRooms?: () => void;
  private onLeaveRoom?: () => void;

  private readonly doc: Document;
  private serverAddr: HTMLInputElement;
  private playerName: HTMLInputElement;
  private slotBar: HTMLDivElement;
  private slotTitle: HTMLDivElement;
  private moduleStripWrap: HTMLDivElement;
  private moduleStrip: HTMLDivElement;
  private connectBtn: HTMLButtonElement;
  private statusEl: HTMLDivElement;
  private roomBrowser: HTMLDivElement;
  private roomView: HTMLDivElement;
  private roomList: HTMLDivElement;
  private roomsCounter: HTMLDivElement;
  private roomNameInput: HTMLInputElement;
  private roomNoSearch: HTMLInputElement;
  private createRoomBtn: HTMLButtonElement;
  private searchRoomBtn: HTMLButtonElement;
  private refreshRoomsBtn: HTMLButtonElement;
  private roomViewTitle: HTMLDivElement;
  private leaveRoomBtn: HTMLButtonElement;
  private roomSearchModal: HTMLDivElement;
  private roomSearchSummary: HTMLDivElement;
  private roomSearchConfirm: HTMLButtonElement;
  private roomSearchCancel: HTMLButtonElement;
  private hostControls: HTMLDivElement;
  private targetCount: HTMLSelectElement;
  private cerberusLevel: HTMLSelectElement;
  private aiCount: HTMLSelectElement;
  private aiTemplateBtn: HTMLButtonElement;
  private aiInfo: HTMLDivElement;
  private startBtn: HTMLButtonElement;
  private playerList: HTMLUListElement;
  private testWindowBtn: HTMLButtonElement;
  private myId = 0;
  private connected = false;
  private currentRoomNo = 0;
  private maxRooms = 0;
  private roomCount = 0;
  private searchedRoom: RoomSummary | null = null;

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
  private weaponVariant: ModuleVariant = 'none';
  private shieldKey = 'none';
  private shieldVariant: ModuleVariant = 'none';
  private combatKeys = ['', '', '', ''];
  private combatVariants: ModuleVariant[] = ['none', 'none', 'none', 'none'];
  private droneKeys = ['', ''];
  private droneVariants: ModuleVariant[] = ['none', 'none'];
  private editingAI = false;
  private aiWeaponKey = 'battery';
  private aiWeaponVariant: ModuleVariant = 'none';
  private aiShieldKey = 'none';
  private aiShieldVariant: ModuleVariant = 'none';
  private aiCombatKeys = ['', '', '', ''];
  private aiCombatVariants: ModuleVariant[] = ['none', 'none', 'none', 'none'];
  private aiDroneKeys = ['', ''];
  private aiDroneVariants: ModuleVariant[] = ['none', 'none'];

  constructor(doc: Document, opts: {
    autojoin: boolean;
    defaultName: string;
    defaultWeapon: string;
    defaultShield: string;
    onConnect?: (url: string, name: string, loadout: LobbyLoadout) => void;
    onStart?: (count: number, cerberusLevel: string) => void;
    onRoomSettings?: (count: number, cerberusLevel: string) => void;
    onAiCount?: (count: number) => void;
    onAiTemplateChange?: (template: LobbyLoadout) => void;
    onTestWindow?: (weapon: string, variant: ModuleVariant) => void;
    onWeaponChange?: (weapon: string, variant: ModuleVariant) => void;
    onShieldChange?: (shield: string, variant: ModuleVariant) => void;
    onModuleChange?: (slot: number, module: string, variant: ModuleVariant) => void;
    onDroneChange?: (slot: number, module: string, variant: ModuleVariant) => void;
    onCreateRoom?: (name: string, loadout: LobbyLoadout) => void;
    onJoinRoom?: (roomNo: number, loadout: LobbyLoadout) => void;
    onSearchRoom?: (roomNo: number) => void;
    onRefreshRooms?: () => void;
    onLeaveRoom?: () => void;
  }) {
    this.doc = doc;
    this.serverAddr = $(doc, 'serverAddr');
    this.playerName = $(doc, 'playerName');
    this.slotBar = $(doc, 'slotBar');
    this.slotTitle = $(doc, 'slotTitle');
    this.moduleStripWrap = $(doc, 'moduleStripWrap');
    this.moduleStrip = $(doc, 'moduleStrip');
    this.connectBtn = $(doc, 'connectBtn');
    this.statusEl = $(doc, 'status');
    this.roomBrowser = $(doc, 'roomBrowser');
    this.roomView = $(doc, 'roomView');
    this.roomList = $(doc, 'roomList');
    this.roomsCounter = $(doc, 'roomsCounter');
    this.roomNameInput = $(doc, 'roomNameInput');
    this.roomNoSearch = $(doc, 'roomNoSearch');
    this.createRoomBtn = $(doc, 'createRoomBtn');
    this.searchRoomBtn = $(doc, 'searchRoomBtn');
    this.refreshRoomsBtn = $(doc, 'refreshRoomsBtn');
    this.roomViewTitle = $(doc, 'roomViewTitle');
    this.leaveRoomBtn = $(doc, 'leaveRoomBtn');
    this.roomSearchModal = $(doc, 'roomSearchModal');
    this.roomSearchSummary = $(doc, 'roomSearchSummary');
    this.roomSearchConfirm = $(doc, 'roomSearchConfirm');
    this.roomSearchCancel = $(doc, 'roomSearchCancel');
    this.hostControls = $(doc, 'hostControls');
    this.targetCount = $(doc, 'targetCount');
    this.cerberusLevel = $(doc, 'cerberusLevel');
    this.aiCount = $(doc, 'aiCount');
    this.aiTemplateBtn = $(doc, 'aiTemplateBtn');
    this.aiInfo = $(doc, 'aiInfo');
    this.startBtn = $(doc, 'startBtn');
    this.playerList = $(doc, 'playerList');
    this.testWindowBtn = $(doc, 'testWindowBtn');
    this.onConnectClick = opts.onConnect;
    this.onStart = opts.onStart;
    this.onRoomSettings = opts.onRoomSettings;
    this.onAiCount = opts.onAiCount;
    this.onAiTemplateChange = opts.onAiTemplateChange;
    this.onTestWindow = opts.onTestWindow;
    this.onWeaponChange = opts.onWeaponChange;
    this.onShieldChange = opts.onShieldChange;
    this.onModuleChange = opts.onModuleChange;
    this.onDroneChange = opts.onDroneChange;
    this.onCreateRoom = opts.onCreateRoom;
    this.onJoinRoom = opts.onJoinRoom;
    this.onSearchRoom = opts.onSearchRoom;
    this.onRefreshRooms = opts.onRefreshRooms;
    this.onLeaveRoom = opts.onLeaveRoom;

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
      this.roomBrowser.hidden = true;
      this.roomView.hidden = true;
      this.onConnectClick?.(url, name, this.loadout());
    });

    this.createRoomBtn.addEventListener('click', () => {
      this.onCreateRoom?.(this.roomNameInput.value.trim(), this.loadout());
    });
    this.refreshRoomsBtn.addEventListener('click', () => this.onRefreshRooms?.());
    this.roomNoSearch.addEventListener('input', () => {
      this.roomNoSearch.value = this.roomNoSearch.value.replace(/\D/g, '').slice(0, 6);
    });
    this.searchRoomBtn.addEventListener('click', () => this.searchRoom());
    this.roomNoSearch.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') this.searchRoom();
    });
    this.roomSearchCancel.addEventListener('click', () => this.closeSearch());
    this.roomSearchConfirm.addEventListener('click', () => {
      const room = this.searchedRoom;
      if (!room) return;
      this.closeSearch();
      this.onJoinRoom?.(room.room_no, this.loadout());
    });
    this.roomSearchModal.addEventListener('click', (ev) => {
      if (ev.target === this.roomSearchModal) this.closeSearch();
    });
    this.leaveRoomBtn.addEventListener('click', () => {
      this.statusEl.textContent = '正在离开房间…';
      this.onLeaveRoom?.();
      this.showRoomBrowser();
    });

    this.startBtn.addEventListener('click', () => {
      this.onStart?.(Number(this.targetCount.value), this.cerberusLevel.value);
    });
    this.targetCount.addEventListener('change', () => {
      this.onRoomSettings?.(Number(this.targetCount.value), this.cerberusLevel.value);
    });
    this.cerberusLevel.addEventListener('change', () => {
      this.onRoomSettings?.(Number(this.targetCount.value), this.cerberusLevel.value);
    });
    this.aiCount.addEventListener('change', () => {
      this.onAiCount?.(Number(this.aiCount.value));
    });
    this.aiTemplateBtn.addEventListener('click', () => {
      this.editingAI = !this.editingAI;
      this.renderAll();
      this.updateLoadoutMode();
    });

    this.testWindowBtn.addEventListener('click', () => {
      this.onTestWindow?.(this.weaponKey, this.weaponVariant);
    });

    this.renderAll();

    if (opts.autojoin) {
      this.connectBtn.disabled = true;
      this.statusEl.textContent = '自动连接中…';
      this.roomBrowser.hidden = true;
      this.roomView.hidden = true;
      this.onConnectClick?.(this.serverAddr.value.trim(), this.playerName.value.trim(),
                             this.loadout());
    }
  }

  setMyId(id: number): void {
    this.myId = id;
  }

  playerNameValue(): string {
    return this.playerName.value.trim() || '玩家';
  }

  setConnected(connected: boolean): void {
    this.connected = connected;
    this.connectBtn.disabled = connected;
    this.connectBtn.textContent = connected ? '已连接' : '连接服务器';
    if (!connected) {
      this.currentRoomNo = 0;
      this.roomBrowser.hidden = true;
      this.roomView.hidden = true;
      this.closeSearch();
      return;
    }
    this.showRoomBrowser();
  }

  enterRoom(roomNo: number, roomName: string): void {
    this.currentRoomNo = roomNo;
    this.roomBrowser.hidden = true;
    this.roomView.hidden = false;
    this.roomViewTitle.textContent = `${roomName} · #${roomNo}`;
    this.closeSearch();
  }

  showRoomBrowser(message = ''): void {
    this.currentRoomNo = 0;
    this.roomBrowser.hidden = !this.connected;
    this.roomView.hidden = true;
    this.roomViewTitle.textContent = '';
    this.playerList.replaceChildren();
    this.editingAI = false;
    this.closeSearch();
    if (message) this.statusEl.textContent = message;
  }

  renderRoomList(state: RoomListState): void {
    this.maxRooms = state.max_rooms;
    this.roomCount = state.rooms.length;
    this.roomsCounter.textContent = `房间 ${this.roomCount}/${this.maxRooms}`;
    this.createRoomBtn.disabled = this.roomCount >= this.maxRooms;
    this.createRoomBtn.title = this.createRoomBtn.disabled ? '服务器房间数已达上限' : '';
    if (!this.roomSearchModal.hidden && this.searchedRoom) {
      const updated = state.rooms.find((room) => room.room_no === this.searchedRoom?.room_no);
      if (updated) this.showSearchResult(updated);
      else {
        this.closeSearch();
        this.statusEl.textContent = '该房间已关闭';
      }
    }
    this.roomList.replaceChildren();
    if (!state.rooms.length) {
      const empty = this.doc.createElement('div');
      empty.className = 'sub';
      empty.textContent = '暂无房间，请创建一个房间';
      this.roomList.appendChild(empty);
      return;
    }
    for (const room of state.rooms) {
      const card = this.doc.createElement('div');
      card.className = 'roomCard';
      const main = this.doc.createElement('div');
      main.className = 'roomCardMain';
      const title = this.doc.createElement('div');
      title.className = 'roomCardTitle';
      title.textContent = `${room.name} · #${room.room_no}`;
      const meta = this.doc.createElement('div');
      meta.className = 'roomCardMeta';
      const status = room.status === 'playing' ? '对战中' : room.status === 'waiting' ? '等待开始' : '准备中';
      const host = room.host_name ? ` · 房主 ${room.host_name}` : '';
      meta.textContent = `${status} · ${room.player_count}/${room.target_count} 人 · 观战 ${room.spectator_count}${host}`;
      main.appendChild(title);
      main.appendChild(meta);
      const action = this.doc.createElement('button');
      action.type = 'button';
      if (room.status === 'playing') {
        action.textContent = '观战';
      } else if (room.player_count >= room.target_count) {
        action.textContent = '已满';
        action.disabled = true;
      } else {
        action.textContent = '加入';
      }
      if (!action.disabled) {
        action.addEventListener('click', () => this.onJoinRoom?.(room.room_no, this.loadout()));
      }
      card.appendChild(main);
      card.appendChild(action);
      this.roomList.appendChild(card);
    }
  }

  showSearchResult(room: RoomSummary): void {
    this.searchedRoom = room;
    const status = room.status === 'playing' ? '对战中（将观战）'
      : room.status === 'waiting' ? '等待开始' : '准备中';
    this.roomSearchSummary.textContent =
      `${room.name} · #${room.room_no}\n`
      + `状态：${status}\n`
      + `玩家：${room.player_count}/${room.target_count} · 观战：${room.spectator_count}\n`
      + `房主：${room.host_name || '无'}`;
    const full = room.status !== 'playing' && room.player_count >= room.target_count;
    this.roomSearchConfirm.textContent = room.status === 'playing' ? '确认观战' : '确认加入';
    this.roomSearchConfirm.disabled = full;
    this.roomSearchModal.hidden = false;
  }

  closeSearch(): void {
    this.searchedRoom = null;
    this.roomSearchModal.hidden = true;
    this.searchRoomBtn.disabled = false;
  }

  private searchRoom(): void {
    const value = this.roomNoSearch.value.trim();
    if (!/^\d{6}$/.test(value)) {
      this.statusEl.textContent = '请输入 6 位数字房间号';
      return;
    }
    this.searchRoomBtn.disabled = true;
    this.statusEl.textContent = '搜索房间中…';
    this.onSearchRoom?.(Number(value));
  }

  showError(message: string, code = ''): void {
    this.statusEl.textContent = message;
    if (code === 'room_not_found') {
      this.closeSearch();
      this.onRefreshRooms?.();
    }
  }

  private loadout(): LobbyLoadout {
    return {
      weapon: this.weaponKey,
      weaponVariant: this.weaponVariant,
      shield: this.shieldKey,
      shieldVariant: this.shieldVariant,
      combatModules: this.combatKeys.slice(),
      combatModuleVariants: this.combatVariants.slice(),
      droneModules: this.droneKeys.slice(),
      droneModuleVariants: this.droneVariants.slice(),
    };
  }

  private aiLoadout(): LobbyLoadout {
    return {
      weapon: this.aiWeaponKey,
      weaponVariant: this.aiWeaponVariant,
      shield: this.aiShieldKey,
      shieldVariant: this.aiShieldVariant,
      combatModules: this.aiCombatKeys.slice(),
      combatModuleVariants: this.aiCombatVariants.slice(),
      droneModules: this.aiDroneKeys.slice(),
      droneModuleVariants: this.aiDroneVariants.slice(),
    };
  }

  private normalizeVariant(base: string, variant: ModuleVariant | undefined): ModuleVariant {
    if (!base || !variant) return 'none';
    return (MODULE_VARIANTS[base] || []).includes(variant as 'light' | 'dark')
      ? variant : 'none';
  }

  private valueForSlot(def: SlotDef): string {
    if (def.kind === 'weapon') return this.editingAI ? this.aiWeaponKey : this.weaponKey;
    if (def.kind === 'shield') return this.editingAI ? this.aiShieldKey : this.shieldKey;
    if (def.kind === 'combat') {
      return (this.editingAI ? this.aiCombatKeys : this.combatKeys)[def.index] || '';
    }
    return (this.editingAI ? this.aiDroneKeys : this.droneKeys)[def.index] || '';
  }

  private variantForSlot(def: SlotDef): ModuleVariant {
    if (def.kind === 'weapon') return this.editingAI ? this.aiWeaponVariant : this.weaponVariant;
    if (def.kind === 'shield') return this.editingAI ? this.aiShieldVariant : this.shieldVariant;
    if (def.kind === 'combat') {
      return (this.editingAI ? this.aiCombatVariants : this.combatVariants)[def.index] || 'none';
    }
    return (this.editingAI ? this.aiDroneVariants : this.droneVariants)[def.index] || 'none';
  }

  private setValueForSlot(def: SlotDef, key: string, variant: ModuleVariant): void {
    const normalized = this.normalizeVariant(key, variant);
    if (def.kind === 'weapon') {
      if (this.editingAI) {
        this.aiWeaponKey = key;
        this.aiWeaponVariant = normalized;
      } else {
        this.weaponKey = key;
        this.weaponVariant = normalized;
      }
    } else if (def.kind === 'shield') {
      if (this.editingAI) {
        this.aiShieldKey = key;
        this.aiShieldVariant = normalized;
      } else {
        this.shieldKey = key;
        this.shieldVariant = normalized;
      }
    } else if (def.kind === 'combat') {
      if (this.editingAI) {
        this.aiCombatKeys[def.index] = key;
        this.aiCombatVariants[def.index] = normalized;
      } else {
        this.combatKeys[def.index] = key;
        this.combatVariants[def.index] = normalized;
      }
    } else {
      if (this.editingAI) {
        this.aiDroneKeys[def.index] = key;
        this.aiDroneVariants[def.index] = normalized;
      } else {
        this.droneKeys[def.index] = key;
        this.droneVariants[def.index] = normalized;
      }
    }
  }

  private moduleLabel(def: SlotDef, key: string): string {
    let label = key;
    if (def.kind === 'weapon') label = WEAPONS[key as WeaponKey]?.label ?? key;
    else if (def.kind === 'shield') label = SHIELDS[key]?.label ?? key;
    else if (def.kind === 'combat') label = key ? (COMBAT_MODULES[key]?.label ?? key) : '无';
    else label = key ? (DRONE_MODULES[key]?.label ?? key) : '无';
    return key ? moduleDisplayName(label, this.variantForSlot(def)) : label;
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
          variant: 'none' as const,
        }));
    }
    if (def.kind === 'shield') {
      return Object.keys(SHIELDS).map((key) => ({
        key,
        label: SHIELDS[key]?.label ?? key,
        icon: key === 'none' ? '' : (MODULE_ICONS[key] ?? ''),
        variant: 'none' as const,
      }));
    }
    if (def.kind === 'combat') {
      return [
        { key: '', label: '无', icon: '', variant: 'none' as const },
        ...COMBAT_MODULE_KEYS.map((key) => ({
          key,
          label: COMBAT_MODULES[key].label,
          icon: MODULE_ICONS[key] ?? '',
          variant: 'none' as const,
        })),
      ];
    }
    return [
      { key: '', label: '无', icon: '', variant: 'none' as const },
      ...DRONE_MODULE_KEYS.map((key) => ({
        key,
        label: DRONE_MODULES[key].label,
        icon: DRONE_MODULE_ICONS[key] ?? '',
        variant: 'none' as const,
      })),
    ];
  }

  private usedByOtherSlot(def: SlotDef, key: string): boolean {
    if (!key || (def.kind !== 'combat' && def.kind !== 'drone')) return false;
    // Player and AI templates have independent loadouts. Duplicate detection
    // must inspect the loadout currently being edited, otherwise a module
    // selected by the player incorrectly disables the same AI template slot.
    const values = this.editingAI
      ? (def.kind === 'combat' ? this.aiCombatKeys : this.aiDroneKeys)
      : (def.kind === 'combat' ? this.combatKeys : this.droneKeys);
    return values.some((v, i) => i !== def.index && v === key);
  }

  private chooseOption(baseKey: string, variant: ModuleVariant): void {
    const def = this.slots[this.activeSlot];
    const oldBase = this.valueForSlot(def);
    const oldVariant = this.variantForSlot(def);
    this.setValueForSlot(def, baseKey, variant);
    const newVariant = this.variantForSlot(def);
    if (oldBase !== baseKey || oldVariant !== newVariant) {
      if (this.editingAI) {
        this.onAiTemplateChange?.(this.aiLoadout());
      } else if (def.kind === 'weapon') this.onWeaponChange?.(baseKey, newVariant);
      else if (def.kind === 'shield') this.onShieldChange?.(baseKey, newVariant);
      else if (def.kind === 'combat') this.onModuleChange?.(def.index, baseKey, newVariant);
      else this.onDroneChange?.(def.index, baseKey, newVariant);
    }
    this.renderAll();
  }

  private chooseVariant(baseKey: string, variant: 'light' | 'dark'): void {
    const def = this.slots[this.activeSlot];
    const current = this.valueForSlot(def) === baseKey ? this.variantForSlot(def) : 'none';
    this.chooseOption(baseKey, current === variant ? 'none' : variant);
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
    const currentVariant = this.variantForSlot(def);
    this.slotTitle.textContent = `${this.editingAI ? 'AI 模板 · ' : ''}${def.label} · ${this.moduleLabel(def, current)}`;
    this.moduleStrip.replaceChildren();

    for (const option of this.optionsForSlot(def)) {
      const selected = option.key === current;
      const disabled = this.usedByOtherSlot(def, option.key) && !selected;
      const tile = this.doc.createElement('div');
      tile.className = 'loadoutTile' + (selected ? ' selected' : '')
        + (disabled ? ' disabled' : '');
      tile.tabIndex = disabled ? -1 : 0;
      tile.setAttribute('role', 'button');
      tile.setAttribute('aria-disabled', String(disabled));
      tile.title = option.label;
      tile.setAttribute('aria-label', `${def.label}：${option.label}`);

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

      const variants = MODULE_VARIANTS[option.key] || [];
      if (variants.length) {
        const row = this.doc.createElement('span');
        row.className = 'variantRow';
        for (const variant of variants) {
          const square = this.doc.createElement('button');
          square.type = 'button';
          square.className = 'variantSquare ' + variant
            + (selected && currentVariant === variant ? ' selected' : '');
          square.title = variant === 'light' ? '光物质变种' : '暗物质变种';
          square.setAttribute('aria-label', square.title);
          square.setAttribute('aria-pressed', String(selected && currentVariant === variant));
          square.style.background = variantSwatchColor(variant, false);
          square.addEventListener('click', (ev) => {
            ev.stopPropagation();
            this.chooseVariant(option.key, variant);
          });
          row.appendChild(square);
        }
        tile.appendChild(row);
      } else {
        const spacer = this.doc.createElement('span');
        spacer.className = 'variantRow empty';
        tile.appendChild(spacer);
      }

      const name = this.doc.createElement('span');
      name.className = 'tileName';
      name.textContent = moduleDisplayName(option.label, selected ? currentVariant : 'none');

      tile.appendChild(icon);
      tile.appendChild(name);
      // variantRow must sit between icon and name; move it after icon.
      const row = tile.querySelector('.variantRow');
      if (row) tile.insertBefore(row, name);
      if (!disabled) {
        tile.addEventListener('click', () => this.chooseOption(option.key, 'none'));
        tile.addEventListener('keydown', (ev) => {
          if (ev.key === 'Enter' || ev.key === ' ') {
            ev.preventDefault();
            this.chooseOption(option.key, 'none');
          }
        });
      }
      this.moduleStrip.appendChild(tile);
    }
  }

  private renderAll(): void {
    this.renderSlotBar();
    this.renderModuleStrip();
    this.updateLoadoutMode();
  }

  private updateLoadoutMode(): void {
    this.aiTemplateBtn.textContent = this.editingAI ? '返回我的模组' : '编辑 AI 共享模组';
    this.aiTemplateBtn.classList.toggle('active', this.editingAI);
  }

  private renderAiControls(state: LobbyState, isHost: boolean): void {
    const humanCount = state.players.filter((p) => !p.is_ai).length;
    const maxAi = Math.max(0, state.target_count - humanCount);
    this.aiCount.replaceChildren();
    for (let n = 0; n <= maxAi; n++) {
      const opt = document.createElement('option');
      opt.value = String(n);
      opt.textContent = String(n);
      this.aiCount.appendChild(opt);
    }
    this.aiCount.value = String(Math.min(maxAi, state.ai_count ?? 0));
    this.aiCount.disabled = !isHost;
    const labels: Record<string, string> = {
      very_low: '很低', low: '低', mid: '中', high: '高',
    };
    const difficulty = state.ai_difficulty || (state.cerberus_level === 'off' ? 'high' : state.cerberus_level) || 'high';
    this.aiInfo.textContent = `AI 难度：${labels[difficulty] || difficulty}（随冥犬设置变化）`;
  }

  render(state: LobbyState): void {
    if (state.room_no) {
      this.enterRoom(state.room_no, state.room_name || `房间 ${state.room_no}`);
    }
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
        const weaponLabel = moduleDisplayName(
          WEAPONS[p.weapon as WeaponKey]?.label ?? p.weapon,
          p.weapon_variant ?? 'none');
        const shieldLabel = p.shield && p.shield !== 'none'
          ? ` · ${moduleDisplayName(SHIELDS[p.shield]?.label ?? p.shield,
                                    p.shield_variant ?? 'none')}` : '';
        tag.textContent = weaponLabel + shieldLabel + (p.host ? ' · 房主' : '');
        li.appendChild(tag);
      }
      this.playerList.appendChild(li);
    }

    const isHost = state.players.some((p) => p.id === this.myId && p.host);
    this.hostControls.style.display = state.status === 'playing' ? 'none'
      : isHost ? 'block' : 'none';
    this.targetCount.value = String(state.target_count);
    this.renderAiControls(state, isHost);

    const aiTemplate = state.ai_template;
    if (aiTemplate) {
      this.aiWeaponKey = aiTemplate.weapon || 'battery';
      this.aiWeaponVariant = this.normalizeVariant(this.aiWeaponKey, aiTemplate.weapon_variant);
      this.aiShieldKey = aiTemplate.shield || 'none';
      this.aiShieldVariant = this.normalizeVariant(this.aiShieldKey, aiTemplate.shield_variant);
      this.aiCombatKeys = [0, 1, 2, 3].map((i) => aiTemplate.combat_modules?.[i] || '');
      this.aiCombatVariants = this.aiCombatKeys.map((key, i) =>
        this.normalizeVariant(key, aiTemplate.combat_module_variants?.[i]));
      this.aiDroneKeys = [0, 1].map((i) => aiTemplate.drone_modules?.[i] || '');
      this.aiDroneVariants = this.aiDroneKeys.map((key, i) =>
        this.normalizeVariant(key, aiTemplate.drone_module_variants?.[i]));
    }
    if (!isHost) this.editingAI = false;

    const me = state.players.find((p) => p.id === this.myId);
    if (me) {
      if (me.weapon && WEAPONS[me.weapon as WeaponKey]) this.weaponKey = me.weapon;
      this.weaponVariant = this.normalizeVariant(this.weaponKey, me.weapon_variant);
      if (me.shield && SHIELDS[me.shield]) this.shieldKey = me.shield;
      this.shieldVariant = this.normalizeVariant(this.shieldKey, me.shield_variant);
      this.combatKeys = [0, 1, 2, 3].map((i) => {
        const key = me.combat_modules?.[i] || '';
        return key && COMBAT_MODULES[key] ? key : '';
      });
      this.combatVariants = this.combatKeys.map((key, i) =>
        this.normalizeVariant(key, me.combat_module_variants?.[i]));
      this.droneKeys = [0, 1].map((i) => {
        const key = me.drone_modules?.[i] || '';
        return key && DRONE_MODULES[key] ? key : '';
      });
      this.droneVariants = this.droneKeys.map((key, i) =>
        this.normalizeVariant(key, me.drone_module_variants?.[i]));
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
    this.searchRoomBtn.disabled = connecting;
    this.refreshRoomsBtn.disabled = connecting;
  }

  hide(): void {
    document.getElementById('lobby')!.style.display = 'none';
  }

  show(): void {
    document.getElementById('lobby')!.style.display = 'flex';
  }
}
