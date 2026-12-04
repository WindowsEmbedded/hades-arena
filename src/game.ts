import { SHIP, WEAPONS, SHIELDS, MODULE_ICONS, CERBERUS_TYPES, CERBERUS_COLOR, COMBAT_MODULES, DRONE_MODULES, DRONE_MODULE_ICONS, VARIANT_EFFECTS, WeaponKey, ModuleVariant, moduleDisplayName, variantSwatchColor } from './constants.js';

function tintImage(img: HTMLImageElement, color: string): HTMLCanvasElement {
  const c = document.createElement('canvas');
  c.width = img.width;
  c.height = img.height;
  const ctx = c.getContext('2d')!;
  ctx.drawImage(img, 0, 0);
  const data = ctx.getImageData(0, 0, c.width, c.height);
  const tr = parseInt(color.slice(1, 3), 16);
  const tg = parseInt(color.slice(3, 5), 16);
  const tb = parseInt(color.slice(5, 7), 16);
  const d = data.data;
  for (let i = 0; i < d.length; i += 4) {
    const a = d[i + 3];
    if (a === 0) continue;
    // luminance 0..1: dark pixels stay dark, white pixels become the tint color
    const k = (0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2]) / 255;
    d[i] = Math.round(tr * k);
    d[i + 1] = Math.round(tg * k);
    d[i + 2] = Math.round(tb * k);
  }
  ctx.putImageData(data, 0, 0);
  return c;
}

function rampDps(t: number, ramp: Array<[number, number]>): number {
  let dps = ramp.length ? ramp[0][1] : 0;
  for (const [at, d] of ramp) {
    if (t >= at) dps = d;
  }
  return dps;
}

function dominantColor(img: HTMLImageElement): string {
  const c = document.createElement('canvas');
  c.width = img.width;
  c.height = img.height;
  const ctx = c.getContext('2d')!;
  ctx.drawImage(img, 0, 0);
  const d = ctx.getImageData(0, 0, c.width, c.height).data;
  const counts = new Map<string, number>();
  for (let i = 0; i < d.length; i += 4) {
    if (d[i + 3] < 40) continue;
    const key = `${d[i] >> 3},${d[i + 1] >> 3},${d[i + 2] >> 3}`;
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  let best = '31,31,31';
  let bestN = 0;
  for (const [k, n] of counts) {
    if (n > bestN) { bestN = n; best = k; }
  }
  const [r, g, b] = best.split(',').map(Number);
  return `rgb(${r * 8 + 4},${g * 8 + 4},${b * 8 + 4})`;
}

function darkenColor(rgb: string, frac: number): string {
  const m = rgb.match(/\d+/g);
  if (!m || m.length < 3) return rgb;
  const mix = (v: number) => Math.round(v * (1 - frac));
  return `rgb(${mix(Number(m[0]))},${mix(Number(m[1]))},${mix(Number(m[2]))})`;
}

function grayMixColor(rgb: string, frac: number): string {
  // mix toward neutral gray (128) to desaturate and subdue without going bright
  const m = rgb.match(/\d+/g);
  if (!m || m.length < 3) return rgb;
  const mix = (v: number) => Math.round(v + (128 - v) * frac);
  return `rgb(${mix(Number(m[0]))},${mix(Number(m[1]))},${mix(Number(m[2]))})`;
}

// small constant correction for the sprite nose direction (degrees), tunable
const SPRITE_TILT_RAD = 0;

// fixed on-screen sprite size regardless of zoom (image is 128x256)
const SPRITE_W_PX = 28;
const SPRITE_H_PX = 56;

interface ShipSnap {
  id: string;
  player_id: number;
  name: string;
  color: string;
  x: number;
  y: number;
  heading: number;
  hp: number;
  max_hp: number;
  weapon: string;
  weapon_variant?: ModuleVariant;
  alive: boolean;
  target_id: string | null;
  targets: string[];
  waypoints: Array<[number, number]>;
  pending_dest: [number, number] | null;
  laser_ramp: number;
  weapon_effect_phase?: string;
  weapon_effect_ticks?: number;
  weapon_effect_cd?: number;
  dual_ramps: number[];
  damage_mult: number;
  fire_ticks: number;
  shield: string;
  shield_variant?: ModuleVariant;
  shield_phase: string;
  shield_timer: number;
  shield_hp: number;
  shield_regen_ticks: number;
  shield_disabled_ticks?: number;
  shield_bypass_pct?: number;
  shield_bypass_ticks?: number;
  omega_dark_aura_ticks?: number;
  chain_mode: string;
  chain_links: number;
  chain_linked_to: string | null;
  cerberus_type?: string | null;
  cerberus_sector?: [number, number] | null;
  combat_modules?: string[];
  combat_module_variants?: ModuleVariant[];
  emp_ticks?: number;
  emp_cd?: number;
  fortify_ticks?: number;
  fortify_cd?: number;
  teleport_phase?: string;
  teleport_ticks?: number;
  teleport_cd?: number;
  teleport_target?: [number, number] | null;
  amplifier_ticks?: number;
  amplifier_cd?: number;
  destiny_phase?: string;
  destiny_ticks?: number;
  destiny_cd?: number;
  barrier_ticks?: number;
  barrier_cd?: number;
  vengeance_phase?: string;
  vengeance_ticks?: number;
  vengeance_cd?: number;
  bond_phase?: string;
  bond_target_id?: string | null;
  bond_ticks?: number;
  bond_cd?: number;
  rocket_phase?: string;
  rocket_module?: string;
  delta_cd?: number;
  omega_cd?: number;
  suspend_ticks?: number;
  suspend_cd?: number;
  bomb_cd?: number;
  drone_type?: string | null;
  drone_owner?: string | null;
  drone_modules?: string[];
  drone_module_variants?: ModuleVariant[];
  drone_cds?: Record<string, number>;
  drone_lifetime?: number;
  drone_setup?: number;
  leap_phase?: string;
  leap_ticks?: number;
  leap_cd?: number;
  leap_target?: [number, number] | null;
}

interface ShotEvent {
  kind: string;
  from: string;
  to: string | null;
  weapon: string;
  to_x?: number;
  to_y?: number;
  x?: number;
  y?: number;
  range?: number;
}

interface MissileSnap {
  id: number;
  from: string;
  x: number;
  y: number;
  dest_x: number;
  dest_y: number;
  weapon: string;
  variant?: ModuleVariant;
  area_heal_total?: number;
  speed?: number;
  damage?: number;
  delta_leg?: number;
  additional_waypoint?: [number, number] | null;
  can_set_delta_waypoint?: boolean;
  hp: number;
  max_hp: number;
  emp_ticks?: number;
  is_bomb?: boolean;
  bomb_trigger_ticks?: number;
  target_id?: string | null;
  shield_disable_ticks?: number;
}

interface Explosion {
  x: number;
  y: number;
  t0: number;
  weapon: string;
}

interface PulseFx {
  x: number;
  y: number;
  range: number;
  color: string;
  t0: number;
}

interface CircleInfo {
  x: number;
  y: number;
  radius: number;
  next_radius: number;
  next_shrink_at: number;
  interval: number;
}

interface Snapshot {
  tick: number;
  t: number;
  remaining: number;
  time_left: number;
  ships: ShipSnap[];
  events: ShotEvent[];
  missiles: MissileSnap[];
  circle: CircleInfo;
  hidden_belt_ids: number[];
}

export interface MapInfo {
  edge: number;
  rings: number;
  sectors: Array<{ q: number; r: number; x: number; y: number }>;
  belts: Array<{ id: number; x: number; y: number }>;
  min_x: number;
  max_x: number;
  min_y: number;
  max_y: number;
}

interface PlayerInfo {
  id: number;
  name: string;
  weapon: string;
  color: string;
}

interface RenderShip {
  id: string;
  color: string;
  weapon: string;
  weaponVariant: ModuleVariant;
  name: string;
  cx: number;
  cy: number;
  tx: number;
  ty: number;
  heading: number;
  targetHeading: number;
  hp: number;
  maxHp: number;
  alive: boolean;
  waypoints: Array<[number, number]>;
  pendingDest: [number, number] | null;
  playerId: number;
  targetId: string | null;
  targets: string[];
  laserRamp: number;
  weaponEffectPhase: string;
  weaponEffectTicks: number;
  weaponEffectCd: number;
  dualRamps: number[];
  damageMult: number;
  fireTicks: number;
  shieldType: string;
  shieldVariant: ModuleVariant;
  shieldPhase: string;
  shieldTimer: number;
  shieldHp: number;
  shieldRegenTicks: number;
  shieldDisabledTicks: number;
  shieldBypassPct: number;
  shieldBypassTicks: number;
  omegaDarkAuraTicks: number;
  chainMode: string;
  chainLinks: number;
  chainLinkedTo: string | null;
  cerberusType: string | null;
  cerberusSector: [number, number] | null;
  combatModules: string[];
  combatModuleVariants: ModuleVariant[];
  empTicks: number;
  empCd: number;
  fortifyTicks: number;
  fortifyCd: number;
  teleportPhase: string;
  teleportTicks: number;
  teleportCd: number;
  teleportTarget: [number, number] | null;
  amplifierTicks: number;
  amplifierCd: number;
  destinyPhase: string;
  destinyTicks: number;
  destinyCd: number;
  barrierTicks: number;
  barrierCd: number;
  vengeancePhase: string;
  vengeanceTicks: number;
  vengeanceCd: number;
  bondPhase: string;
  bondTargetId: string | null;
  bondTicks: number;
  bondCd: number;
  rocketPhase: string;
  rocketModule: string;
  deltaCd: number;
  omegaCd: number;
  suspendTicks: number;
  suspendCd: number;
  bombCd: number;
  droneType: string | null;
  droneOwner: string | null;
  droneModules: string[];
  droneModuleVariants: ModuleVariant[];
  droneCds: Record<string, number>;
  droneLifetime: number;
  droneSetup: number;
  leapPhase: string;
  leapTicks: number;
  leapCd: number;
  leapTarget: [number, number] | null;
}

interface Beam {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  color: string;
  t0: number;
  dur: number;
  weapon: string;
  offsetPx?: number;
}

interface RankingRow {
  rank: number;
  name: string;
  weapon: string;
  weapon_variant?: ModuleVariant;
  alive: boolean;
}

export class GameScreen {
  private canvas: HTMLCanvasElement;
  private ctx: CanvasRenderingContext2D;
  private map: MapInfo;
  private myShipId: string | null;  // 观战者为 null（无己方舰船）
  private spectator = false;
  private send: (o: unknown) => void;
  private totalPlayers: number;
  private timeLeft = 0;
  private remaining = 0;

  private ships = new Map<string, RenderShip>();
  private beams: Beam[] = [];

  private transform = { scale: 1, ox: 0, oy: 0 };
  private altHeld = false;
  private rangeToggle = false;
  private fitScale = 1;
  private pointers = new Map<number, { x: number; y: number }>();
  private pinchStart: { dist: number; sx: number; sy: number; wx: number; wy: number; scale: number } | null = null;
  private camTargetScale = 1;
  private camAnchor: { sx: number; sy: number; wx: number; wy: number } | null = null;
  private dragging = false;
  private panning = false;
  private panStart: { x: number; y: number; ox: number; oy: number } | null = null;
  private lastCursor: { x: number; y: number } | null = null;
  private dragBelt: { x: number; y: number } | null = null;
  private selectMode: 'off' | 'picking' | 'confirming' = 'off';
  private deltaWaypointPicking = false;
  private teleportPicking = false;
  private hoveredModule: string | null = null;
  private moduleStatusEls: Record<string, HTMLSpanElement> = {};
  private moduleSquares: Record<string, HTMLDivElement> = {};
  private detailMode = false;
  private pickedBelt: { x: number; y: number } | null = null;
  private circle: CircleInfo | null = null;
  private hiddenBelts = new Set<number>();
  private serverT = 0;
  private missiles: MissileSnap[] = [];
  private explosions: Explosion[] = [];
  private pulses: PulseFx[] = [];

  private raf = 0;
  private lastT = 0;
  private running = false;
  private overlayEl: HTMLDivElement;
  private rankingEl: HTMLDivElement;
  private hudRight: HTMLDivElement;
  private moduleIconsEl: HTMLDivElement;
  private hpSeg: HTMLDivElement;
  private hpTextBlack: HTMLSpanElement;
  private hpTextWhite: HTMLSpanElement;
  private shieldSeg: HTMLDivElement;
  private shieldStatusEl: HTMLSpanElement | null = null;
  private shieldSquareEl: HTMLDivElement | null = null;
  private weaponStatusEl: HTMLSpanElement | null = null;
  private weaponSquareEl: HTMLDivElement | null = null;
  private weaponDpsEl: HTMLSpanElement | null = null;
  private vengeanceIndicator: HTMLCanvasElement | null = null;
  private chainIconImgEl: HTMLImageElement | null = null;
  private iconsKey = '';
  private inspected: { kind: 'ship'; id: string } | { kind: 'missile'; id: number } | null = null;
  private pressPos: { x: number; y: number } | null = null;
  private shipTitleEl: HTMLDivElement;
  private hudPanelEl: HTMLDivElement;
  private detailPanelEl: HTMLDivElement;
  private selHintEl: HTMLDivElement;
  private confirmRowEl: HTMLDivElement;
  private sailBtnEl: HTMLButtonElement;
  private yesBtnEl: HTMLButtonElement;
  private noBtnEl: HTMLButtonElement;
  private shipStatusEl: HTMLDivElement;
  private detailBtnEl: HTMLButtonElement;
  private rangeBtnEl: HTMLButtonElement;
  private tpBarEl: HTMLDivElement;
  private tpFillEl: HTMLDivElement;
  private tpSecEl: HTMLSpanElement;
  private hintEl: HTMLDivElement;
  private spriteBlue: HTMLCanvasElement | null = null;
  private spriteRed: HTMLCanvasElement | null = null;
  private dartBlue: HTMLCanvasElement | null = null;
  private dartRed: HTMLCanvasElement | null = null;
  private rocketBlue: HTMLCanvasElement | null = null;
  private rocketRed: HTMLCanvasElement | null = null;
  private dartCerb: HTMLCanvasElement | null = null;
  private rocketCerb: HTMLCanvasElement | null = null;
  private deltaBlue: HTMLCanvasElement | null = null;
  private deltaRed: HTMLCanvasElement | null = null;
  private omegaBlue: HTMLCanvasElement | null = null;
  private omegaRed: HTMLCanvasElement | null = null;
  private bombBlue: HTMLCanvasElement | null = null;
  private bombRed: HTMLCanvasElement | null = null;
  private bondPicking = false;
  private rocketAiming: string | null = null;
  private dronePicking: string | null = null;
  private shieldSprite: HTMLCanvasElement | null = null;
  private blastRing: HTMLCanvasElement | null = null;
  private blastBase: HTMLCanvasElement | null = null;
  private cerberusSprites: Record<string, HTMLCanvasElement | null> = {};
  private droneSprites: Record<string, HTMLCanvasElement | null> = {};
  private allyBaseBlue: HTMLCanvasElement | null = null;
  private allyBaseRed: HTMLCanvasElement | null = null;
  private allyRingBlue: HTMLCanvasElement | null = null;
  private allyRingRed: HTMLCanvasElement | null = null;
  private onReturnToRooms: () => void;
  private readonly listenerController = new AbortController();
  private listenersDisposed = false;

  constructor(doc: Document, opts: {
    map: MapInfo;
    myShipId: string | null;  // 观战者为 null
    spectator?: boolean;
    players: PlayerInfo[];
    matchDuration: number;
    send: (o: unknown) => void;
    onReturnToRooms: () => void;
  }) {
    this.canvas = doc.getElementById('cv') as HTMLCanvasElement;
    this.ctx = this.canvas.getContext('2d')!;
    this.map = opts.map;
    this.myShipId = opts.myShipId;
    this.spectator = !!opts.spectator;
    this.send = opts.send;
    this.onReturnToRooms = opts.onReturnToRooms;
    this.totalPlayers = opts.players.length;
    this.timeLeft = opts.matchDuration;
    this.remaining = opts.players.length;
    this.overlayEl = doc.getElementById('overlay') as HTMLDivElement;
    this.rankingEl = doc.getElementById('ranking') as HTMLDivElement;
    this.hudRight = doc.getElementById('hudRight') as HTMLDivElement;
    this.moduleIconsEl = doc.getElementById('moduleIcons') as HTMLDivElement;
    this.hpSeg = doc.getElementById('hpSeg') as HTMLDivElement;
    this.hpTextBlack = doc.getElementById('hpTextBlack') as HTMLSpanElement;
    this.hpTextWhite = doc.getElementById('hpTextWhite') as HTMLSpanElement;
    this.shieldSeg = doc.getElementById('shieldSeg') as HTMLDivElement;
    this.selHintEl = doc.getElementById('selHint') as HTMLDivElement;
    this.confirmRowEl = doc.getElementById('confirmRow') as HTMLDivElement;
    this.sailBtnEl = doc.getElementById('sailBtn') as HTMLButtonElement;
    this.yesBtnEl = doc.getElementById('yesBtn') as HTMLButtonElement;
    this.noBtnEl = doc.getElementById('noBtn') as HTMLButtonElement;
    this.shipStatusEl = doc.getElementById('shipStatus') as HTMLDivElement;
    this.detailBtnEl = doc.getElementById('btnDetails') as HTMLButtonElement;
    this.rangeBtnEl = doc.getElementById('btnRanges') as HTMLButtonElement;
    this.tpBarEl = doc.getElementById('tpBar') as HTMLDivElement;
    this.tpFillEl = doc.getElementById('tpFill') as HTMLDivElement;
    this.tpSecEl = doc.getElementById('tpSec') as HTMLSpanElement;
    this.shipTitleEl = doc.getElementById('shipTitle') as HTMLDivElement;
    this.hudPanelEl = doc.getElementById('hudPanel') as HTMLDivElement;
    this.detailPanelEl = doc.getElementById('detailPanel') as HTMLDivElement;
    this.hintEl = doc.getElementById('hint') as HTMLDivElement;

    // Overlay and ranking elements are shared by every GameScreen instance.
    // Clear a previous match's result before this new match becomes visible.
    this.overlayEl.hidden = true;
    this.rankingEl.replaceChildren();
    this.moduleIconsEl.replaceChildren();
    this.selHintEl.style.display = 'none';
    this.confirmRowEl.style.display = 'none';
    this.detailPanelEl.hidden = true;
    this.hudRight.replaceChildren();
    const backBtn = doc.getElementById('backBtn') as HTMLButtonElement | null;
    if (backBtn) backBtn.onclick = null;

    this.inspected = opts.myShipId ? { kind: 'ship', id: opts.myShipId } : null;
    const listenerOptions = { signal: this.listenerController.signal };

    this.sailBtnEl.addEventListener('click', () => {
      if (this.selectMode === 'off' && !this.deltaWaypointPicking) this.handleF2();
    }, listenerOptions);
    this.yesBtnEl.addEventListener('click', () => this.confirmPicked(), listenerOptions);
    this.noBtnEl.addEventListener('click', () => this.handleF3OrEsc(), listenerOptions);
    this.detailBtnEl.addEventListener('click', () => this.toggleDetail(), listenerOptions);
    this.rangeBtnEl.addEventListener('click', () => this.toggleRanges(), listenerOptions);

    window.addEventListener('resize', this.resize, listenerOptions);
    window.addEventListener('keydown', (e) => {
      if (e.ctrlKey && e.key.toLowerCase() === 's') {
        e.preventDefault();
        this.send({ type: 'activate_shield' });
        return;
      }
      if (e.key === 'F1') {
        e.preventDefault();
        this.toggleDetail();
        return;
      }
      if (e.key === 'F2') {
        e.preventDefault();
        this.handleF2();
      } else if (e.key === 'F3' || e.key === 'Escape') {
        e.preventDefault();
        this.handleF3OrEsc();
      }
    }, listenerOptions);
    this.bindInput();
    this.resize();

    const img = new Image();
    img.src = 'img/Battleship_lv7.png';
    img.onload = () => {
      this.spriteBlue = tintImage(img, '#80D8FB');
      this.spriteRed = tintImage(img, '#FF608E');
    };
    const dartImg = new Image();
    dartImg.src = 'img/DartRocket.png';
    dartImg.onload = () => {
      this.dartBlue = tintImage(dartImg, '#80D8FB');
      this.dartRed = tintImage(dartImg, '#FF608E');
      this.dartCerb = tintImage(dartImg, CERBERUS_COLOR);
    };
    const rocketImg = new Image();
    rocketImg.src = 'img/BomberRocket.png';
    rocketImg.onload = () => {
      this.rocketBlue = tintImage(rocketImg, '#80D8FB');
      this.rocketRed = tintImage(rocketImg, '#FF608E');
      this.rocketCerb = tintImage(rocketImg, CERBERUS_COLOR);
    };
    const shieldImg = new Image();
    shieldImg.src = 'img/ShipShield.png';
    shieldImg.onload = () => {
      this.shieldSprite = tintImage(shieldImg, '#80D8FB');
      this.blastBase = tintImage(shieldImg, '#f97316');
      this.allyBaseBlue = tintImage(shieldImg, '#80D8FB');
      this.allyBaseRed = tintImage(shieldImg, '#FF608E');
    };
    const blastImg = new Image();
    blastImg.src = 'img/AreaShieldRing.png';
    blastImg.onload = () => {
      this.blastRing = tintImage(blastImg, '#f97316');
      this.allyRingBlue = tintImage(blastImg, '#80D8FB');
      this.allyRingRed = tintImage(blastImg, '#FF608E');
    };
    const loadCerb = (key: string, fallback: string) => {
      const img = new Image();
      img.onload = () => { this.cerberusSprites[key] = tintImage(img, CERBERUS_COLOR); };
      img.onerror = () => {
        const fb = new Image();
        fb.onload = () => { this.cerberusSprites[key] = tintImage(fb, CERBERUS_COLOR); };
        fb.src = fallback;
      };
      img.src = CERBERUS_TYPES[key]?.sprite || '';
    };
    const proj = (name: string, blue: string, red: string, fb: string) => {
      const img = new Image();
      img.onload = () => {
        (this as any)[blue] = tintImage(img, '#80D8FB');
        (this as any)[red] = tintImage(img, '#FF608E');
      };
      img.onerror = () => {
        const fbImg = new Image();
        fbImg.onload = () => {
          (this as any)[blue] = tintImage(fbImg, '#80D8FB');
          (this as any)[red] = tintImage(fbImg, '#FF608E');
        };
        fbImg.src = fb;
      };
      img.src = name;
    };
    proj('img/DeltaRocket_DrkNeb.png', 'deltaBlue', 'deltaRed', 'img/BomberRocket.png');
    proj('img/OmegaRocket_DrkNeb.png', 'omegaBlue', 'omegaRed', 'img/BomberRocket.png');
    proj('img/RemoteBomb_DrkNeb.png', 'bombBlue', 'bombRed', 'img/BomberRocket.png');
    const viImg = new Image();
    viImg.src = 'img/vengeanceIndicator.png';
    viImg.onload = () => { this.vengeanceIndicator = tintImage(viImg, '#FF3B4E'); };
    loadCerb('sentinel', 'img/Fighter_DrkNeb_Cerberus2.png');
    loadCerb('guardian', 'img/Fighter_DrkNeb_Cerberus2.png');
    loadCerb('colossus', 'img/Fighter_DrkNeb_Cerberus2.png');
    const loadDrone = (key: string, src: string, fb: string) => {
      const img = new Image();
      img.onload = () => {
        this.droneSprites[`${key}-blue`] = tintImage(img, '#80D8FB');
        this.droneSprites[`${key}-red`] = tintImage(img, '#FF608E');
        this.droneSprites[`${key}-cerb`] = tintImage(img, CERBERUS_COLOR);
      };
      img.onerror = () => {
        const fbi = new Image();
        fbi.onload = () => {
          this.droneSprites[`${key}-blue`] = tintImage(fbi, '#80D8FB');
          this.droneSprites[`${key}-red`] = tintImage(fbi, '#FF608E');
          this.droneSprites[`${key}-cerb`] = tintImage(fbi, CERBERUS_COLOR);
        };
        fbi.src = fb;
      };
      img.src = src;
    };
    loadDrone('alpha', 'img/AlphaDrone_lv3.png', 'img/Battleship_lv7.png');
    loadDrone('repair', 'img/RepairDrone_DrkNeb_lv5.png', 'img/AlphaDrone_lv3.png');
    loadDrone('decoy', 'img/DecoyDrone_DrkNeb_lv5.png', 'img/AlphaDrone_lv3.png');
    loadDrone('turret', 'img/Mod_TurretLaser_Icon.png', 'img/AlphaDrone_lv3.png');
    loadDrone('cerb', 'img/cerberus/Guardian.png', 'img/Fighter_DrkNeb_Cerberus2.png');
    loadCerb('interceptor', 'img/Fighter_DrkNeb_Cerberus2.png');
    loadCerb('bomber', 'img/Fighter_DrkNeb_Cerberus2.png');
    loadCerb('phoenix', 'img/Fighter_DrkNeb_Cerberus2.png');
    loadCerb('storm', 'img/Fighter_DrkNeb_Cerberus2.png');
  }

  // ---------- lifecycle ----------

  start(): void {
    this.running = true;
    this.lastT = performance.now();
    this.raf = requestAnimationFrame(this.frame);
  }

  show(): void {
    this.overlayEl.hidden = true;
    document.getElementById('game')!.style.display = 'block';
  }

  stop(): void {
    this.running = false;
    cancelAnimationFrame(this.raf);
  }

  hide(): void {
    this.stop();
    if (!this.listenersDisposed) {
      this.listenersDisposed = true;
      this.listenerController.abort();
    }
    this.pointers.clear();
    this.pinchStart = null;
    this.panStart = null;
    this.dragging = false;
    this.panning = false;
    this.pressPos = null;
    this.overlayEl.hidden = true;
    document.getElementById('game')!.style.display = 'none';
  }

  // ---------- sizing / transform ----------

  private resize = (): void => {
    const dpr = window.devicePixelRatio || 1;
    this.canvas.width = Math.floor(window.innerWidth * dpr);
    this.canvas.height = Math.floor(window.innerHeight * dpr);
    const w = this.map.max_x - this.map.min_x;
    const h = this.map.max_y - this.map.min_y;
    const scale = Math.min(window.innerWidth / w, window.innerHeight / h) * 0.94;
    this.fitScale = scale;
    this.camAnchor = null;
    this.camTargetScale = scale;
    this.transform.scale = scale;
    this.transform.ox = (window.innerWidth - w * scale) / 2;
    this.transform.oy = (window.innerHeight - h * scale) / 2;
  };

  /** 己方舰船（观战者无己方舰船，返回 undefined）。 */
  private myShip(): RenderShip | undefined {
    return this.myShipId ? this.ships.get(this.myShipId) : undefined;
  }

  private toScreenX(x: number): number {
    return (x - this.map.min_x) * this.transform.scale + this.transform.ox;
  }

  private toScreenY(y: number): number {
    // world y is up; screen y is down, so flip
    return (this.map.max_y - y) * this.transform.scale + this.transform.oy;
  }

  private screenToWorld(sx: number, sy: number): [number, number] {
    return [
      (sx - this.transform.ox) / this.transform.scale + this.map.min_x,
      this.map.max_y - (sy - this.transform.oy) / this.transform.scale,
    ];
  }

  private toWorld(clientX: number, clientY: number): [number, number] {
    const rect = this.canvas.getBoundingClientRect();
    return this.screenToWorld(clientX - rect.left, clientY - rect.top);
  }

  // ---------- input ----------

  private applyZoom(factor: number, sx: number, sy: number): void {
    const minS = this.fitScale * 0.4;
    const maxS = this.fitScale * 24;
    const ns = Math.max(minS, Math.min(maxS, this.transform.scale * factor));
    const [wx, wy] = this.screenToWorld(sx, sy);
    this.camTargetScale = ns;
    this.camAnchor = { sx, sy, wx, wy };
  }

  private smoothCamera(dt: number): void {
    if (!this.camAnchor) return;
    const cur = this.transform.scale;
    const target = this.camTargetScale;
    if (Math.abs(cur - target) < 1e-6) {
      this.transform.scale = target;
      this.camAnchor = null;
      return;
    }
    const k = 1 - Math.exp(-dt * 14);
    this.transform.scale = cur + (target - cur) * k;
    const { sx, sy, wx, wy } = this.camAnchor;
    this.transform.ox = sx - (wx - this.map.min_x) * this.transform.scale;
    this.transform.oy = sy - (this.map.max_y - wy) * this.transform.scale; // flipped screen y
  }

  private bindInput(): void {
    const listenerOptions = { signal: this.listenerController.signal };
    this.canvas.addEventListener('wheel', (e) => {
      e.preventDefault();
      let dy = e.deltaY;
      if (e.deltaMode === 1) dy *= 33; // lines -> pixels
      const factor = Math.max(0.7, Math.min(1.4, Math.exp(-dy * 0.0012)));
      const rect = this.canvas.getBoundingClientRect();
      this.applyZoom(factor, e.clientX - rect.left, e.clientY - rect.top);
    }, { passive: false, signal: this.listenerController.signal });

    window.addEventListener('keydown', (e) => {
      if (e.key === 'Alt') this.altHeld = true;
    }, listenerOptions);
    window.addEventListener('keyup', (e) => {
      if (e.key === 'Alt') this.altHeld = false;
    }, listenerOptions);
    window.addEventListener('blur', () => { this.altHeld = false; }, listenerOptions);

    this.canvas.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return;
      this.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (this.pointers.size >= 2) {
        // second finger: pinch-to-zoom gesture, don't pan/drag/select
        this.panning = false;
        this.dragging = false;
        this.pressPos = null;
        const pts = [...this.pointers.values()];
        const dist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
        const sx = (pts[0].x + pts[1].x) / 2;
        const sy = (pts[0].y + pts[1].y) / 2;
        const [wx, wy] = this.toWorld(sx, sy);
        this.pinchStart = { dist, sx, sy, wx, wy, scale: this.transform.scale };
        return;
      }
      this.pressPos = { x: e.clientX, y: e.clientY };
      const [wx, wy] = this.toWorld(e.clientX, e.clientY);
      const me = this.myShip();
      if (this.bondPicking) {
        let picked: RenderShip | null = null;
        for (const rs of this.ships.values()) {
          if (!rs.alive || rs.playerId === me?.playerId) continue;
          const d = Math.hypot((wx - rs.cx) * this.transform.scale, (wy - rs.cy) * this.transform.scale);
          if (d <= SPRITE_W_PX / 2 + 8) { picked = rs; break; }
        }
        if (picked && me) {
          const dist = Math.hypot(picked.cx - me.cx, picked.cy - me.cy);
          if (dist <= (COMBAT_MODULES.bond.range || 280)) {
            if (this.isTeleportClassPrepping(picked)) {
              this.selHintEl.textContent = '目标正在传送前摇，无法捆绑（ESC 取消）';
              return;
            }
            this.send({ type: 'set_bond_target', target_id: picked.id });
            this.bondPicking = false;
            this.updateSelHint();
            return;
          }
        }
        return;
      }
      if (this.rocketAiming) {
        const cfg = COMBAT_MODULES[this.rocketAiming];
        if (cfg && me && me.alive) {
          const range = cfg.range || Infinity;
          if (Math.hypot(wx - me.cx, wy - me.cy) <= range) {
            this.send({ type: 'set_rocket_target', x: wx, y: wy });
            this.rocketAiming = null;
            this.updateSelHint();
            return;
          }
        }
        return;
      }
      if (this.deltaWaypointPicking) {
        const missile = this.deltaWaypointMissile();
        if (missile && me && me.alive) {
          this.send({ type: 'set_delta_waypoint', missile_id: missile.id, x: wx, y: wy });
          this.deltaWaypointPicking = false;
          this.updateSelHint();
        }
        return;
      }
      if (this.teleportPicking) {
        const belt = this.nearestBelt(wx, wy);
        if (belt && me && me.alive) {
          const dist = Math.hypot(belt.x - me.cx, belt.y - me.cy);
          if (dist <= (COMBAT_MODULES.teleport.range || 1400)) {
            this.send({ type: 'set_teleport_target', x: belt.x, y: belt.y });
            this.teleportPicking = false;
            this.updateSelHint();
            return;
          }
        }
        return;
      }
      if (this.dronePicking && me && me.alive) {
        const cfg = DRONE_MODULES[this.dronePicking];
        if (cfg && Math.hypot(wx - me.cx, wy - me.cy) <= cfg.range) {
          this.send({ type: 'activate_drone', module: this.dronePicking, x: wx, y: wy });
          this.dronePicking = null;
          this.updateSelHint();
          return;
        }
        return;
      }
      if (this.selectMode === 'picking') {
        const belt = this.nearestBelt(wx, wy);
        if (belt && me && me.alive) {
          if (me.waypoints.length === 0) {
            this.pickedBelt = belt;
            this.selectMode = 'confirming';
            this.send({ type: 'pending', waypoint: [belt.x, belt.y] });
          } else {
            // sailing: append immediately, no confirmation
            this.sendCmd([...me.waypoints, [belt.x, belt.y]]);
            this.selectMode = 'off';
          }
          this.updateSelHint();
          return;
        }
        // no asteroid under the cursor: fall through to pan
      }
      if (me && me.alive) {
        const d = Math.hypot((wx - me.cx) * this.transform.scale, (wy - me.cy) * this.transform.scale);
        if (d <= SPRITE_W_PX / 2 + 8) {
          this.dragging = true;
          this.dragBelt = null;
          try { this.canvas.setPointerCapture(e.pointerId); } catch { /* synthetic events */ }
          return;
        }
      }
      // left-drag on empty space pans the view
      this.camAnchor = null;
      this.panning = true;
      this.panStart = { x: e.clientX, y: e.clientY, ox: this.transform.ox, oy: this.transform.oy };
      try { this.canvas.setPointerCapture(e.pointerId); } catch { /* synthetic events */ }
    }, listenerOptions);
    this.canvas.addEventListener('pointermove', (e) => {
      const p = this.pointers.get(e.pointerId);
      if (p) { p.x = e.clientX; p.y = e.clientY; }
      if (this.pinchStart && this.pointers.size >= 2) {
        const start = this.pinchStart;
        const pts = [...this.pointers.values()];
        const dist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
        const mx = (pts[0].x + pts[1].x) / 2;
        const my = (pts[0].y + pts[1].y) / 2;
        const rect = this.canvas.getBoundingClientRect();
        // boosted sensitivity (5x) so small finger moves zoom further
        const factor = Math.pow(dist / start.dist, 5);
        const minS = this.fitScale * 0.4;
        const maxS = this.fitScale * 24;
        const ns = Math.max(minS, Math.min(maxS, start.scale * factor));
        this.camTargetScale = ns;
        // keep the world anchor captured at gesture start under the current
        // midpoint: zoom pivots on it while the view pans with the fingers
        this.camAnchor = { sx: mx - rect.left, sy: my - rect.top, wx: start.wx, wy: start.wy };
        return;
      }
      if (this.panning && this.panStart) {
        this.transform.ox = this.panStart.ox + (e.clientX - this.panStart.x);
        this.transform.oy = this.panStart.oy + (e.clientY - this.panStart.y);
        return;
      }
      if (!this.dragging) {
        this.lastCursor = { x: e.clientX, y: e.clientY };
        return;
      }
      const [wx, wy] = this.toWorld(e.clientX, e.clientY);
      this.dragBelt = this.nearestBelt(wx, wy);
    }, listenerOptions);
    const endDrag = (e: PointerEvent): void => {
      this.pointers.delete(e.pointerId);
      if (this.pointers.size < 2) this.pinchStart = null;
      const moved = this.pressPos
        ? Math.hypot(e.clientX - this.pressPos.x, e.clientY - this.pressPos.y) >= 6
        : true;
      this.pressPos = null;
      if (this.panning) {
        this.panning = false;
        this.panStart = null;
        if (!moved) this.selectTargetAt(e.clientX, e.clientY);
        return;
      }
      if (!this.dragging) return;
      this.dragging = false;
      const belt = this.dragBelt;
      this.dragBelt = null;
      if (!moved) {
        this.selectTargetAt(e.clientX, e.clientY);
        return;
      }
      if (!belt) return;
      const me = this.myShip();
      if (!me || !me.alive) return;
      if (me.waypoints.length === 0) {
        // destination: show the confirmation prompt and share the route
        this.pickedBelt = belt;
        this.selectMode = 'confirming';
        this.updateSelHint();
        this.send({ type: 'pending', waypoint: [belt.x, belt.y] });
      } else {
        // sailing: append immediately, no confirmation
        this.sendCmd([...me.waypoints, [belt.x, belt.y]]);
      }
    };
    this.canvas.addEventListener('pointerup', endDrag, listenerOptions);
    this.canvas.addEventListener('pointercancel', endDrag, listenerOptions);
    this.canvas.addEventListener('dblclick', () => {
      this.resize(); // reset view to fit whole map
    }, listenerOptions);
    this.canvas.addEventListener('contextmenu', (e) => e.preventDefault(), listenerOptions);
  }

  private nearestBelt(wx: number, wy: number): { x: number; y: number } | null {
    let best: { x: number; y: number } | null = null;
    let bestD = Infinity;
    for (const b of this.map.belts) {
      if (this.hiddenBelts.has(b.id)) continue;
      const d = (b.x - wx) ** 2 + (b.y - wy) ** 2;
      if (d < bestD) {
        bestD = d;
        best = { x: b.x, y: b.y };
      }
    }
    return best;
  }

  private toggleDetail(): void {
    if (!this.inspected) return; // does nothing without a selected target
    this.detailMode = !this.detailMode;
    this.detailPanelEl.hidden = !this.detailMode;
    if (this.detailMode) this.updateDetailPanel();
  }

  private toggleRanges(): void {
    this.rangeToggle = !this.rangeToggle;
    this.rangeBtnEl.classList.toggle('active', this.rangeToggle);
  }

  private deltaWaypointMissile(): MissileSnap | null {
    if (!this.myShipId) return null;
    return this.missiles.find((ms) => (
      ms.from === this.myShipId
      && ms.weapon === 'delta_rocket'
      && !!ms.can_set_delta_waypoint
    )) || null;
  }

  private handleF2(): void {
    const me = this.myShip();
    if (!me || !me.alive) return;
    if (this.selectMode === 'off' && !this.bondPicking && !this.rocketAiming
        && !this.teleportPicking && !this.dronePicking && this.deltaWaypointMissile()) {
      this.deltaWaypointPicking = true;
      this.updateSelHint();
      return;
    }
    if (this.selectMode === 'confirming' && this.pickedBelt) {
      this.confirmPicked();
      return;
    }
    // enter pick mode: click an asteroid, then F2 again to confirm
    this.selectMode = 'picking';
    this.pickedBelt = null;
    this.updateSelHint();
  }

  private confirmPicked(): void {
    const me = this.myShip();
    if (!me || !me.alive || this.selectMode !== 'confirming' || !this.pickedBelt) return;
    this.sendCmd([[this.pickedBelt.x, this.pickedBelt.y]]);
    this.send({ type: 'pending', waypoint: null });
    this.selectMode = 'off';
    this.pickedBelt = null;
    this.updateSelHint();
  }

  private sectorOf(x: number, y: number): string | null {
    let best: string | null = null;
    let bestD = Infinity;
    for (const sec of this.map.sectors) {
      const d = (sec.x - x) ** 2 + (sec.y - y) ** 2;
      if (d < bestD) { bestD = d; best = `${sec.q},${sec.r}`; }
    }
    return best;
  }

  private solitudeActive(ship: RenderShip): boolean {
    if (!ship.combatModules.includes('solitude')) return false;
    const sec = this.sectorOf(ship.cx, ship.cy);
    if (!sec) return false;
    let foes = 0;
    for (const o of this.ships.values()) {
      if (!o.alive || o.playerId === ship.playerId) continue;
      if (this.sectorOf(o.cx, o.cy) === sec) foes++;
    }
    return foes === 1;
  }

  private moduleStatusText(ship: RenderShip, key: string): string {
    if (key === 'emp') return ship.empCd > 0 ? `CD ${ship.empCd.toFixed(1)}s` : '可用';
    if (key === 'fortify') {
      if (ship.fortifyTicks > 0) return `激活 ${ship.fortifyTicks.toFixed(1)}s`;
      return ship.fortifyCd > 0 ? `CD ${ship.fortifyCd.toFixed(1)}s` : '可用';
    }
    if (key === 'teleport') {
      if (ship.teleportPhase === 'picking') return '选点中';
      if (ship.teleportPhase === 'prep') return `准备 ${ship.teleportTicks.toFixed(1)}s`;
      if (ship.teleportPhase === 'cooldown') return `CD ${ship.teleportCd.toFixed(1)}s`;
      return '可用';
    }
    if (key === 'solitude') return this.solitudeActive(ship) ? '生效' : '未生效';
    if (key === 'amplifier') {
      if (ship.amplifierTicks > 0) return `激活 ${ship.amplifierTicks.toFixed(1)}s`;
      return ship.amplifierCd > 0 ? `CD ${ship.amplifierCd.toFixed(1)}s` : '可用';
    }
    if (key === 'destiny') {
      if (ship.destinyPhase === 'prep') return `准备 ${ship.destinyTicks.toFixed(1)}s`;
      if (ship.destinyPhase === 'cooldown') return `CD ${ship.destinyCd.toFixed(1)}s`;
      return '可用';
    }
    if (key === 'barrier') {
      if (ship.barrierTicks > 0) return `激活 ${ship.barrierTicks.toFixed(1)}s`;
      return ship.barrierCd > 0 ? `CD ${ship.barrierCd.toFixed(1)}s` : '可用';
    }
    if (key === 'vengeance') {
      if (ship.vengeancePhase === 'prep') return `充能 ${ship.vengeanceTicks.toFixed(1)}s`;
      if (ship.vengeancePhase === 'cooldown') return `CD ${ship.vengeanceCd.toFixed(1)}s`;
      return '待命';
    }
    if (key === 'bond') {
      if (ship.bondPhase === 'active') return `链接 ${ship.bondTicks.toFixed(1)}s`;
      if (ship.bondPhase === 'picking') return '选敌中';
      if (ship.bondPhase === 'cooldown') return `CD ${ship.bondCd.toFixed(1)}s`;
      return '可用';
    }
    if (key === 'delta_rocket' || key === 'omega_rocket') {
      if (key === 'delta_rocket' && ship.id === this.myShipId
          && this.deltaWaypointMissile()) return '可追加航点';
      if (ship.rocketPhase === 'aiming' && ship.rocketModule === key) return '瞄准中';
      const cd = key === 'delta_rocket' ? ship.deltaCd : ship.omegaCd;
      return cd > 0 ? `CD ${cd.toFixed(1)}s` : '可用';
    }
    if (key === 'suspend') {
      if (ship.suspendTicks > 0) return `激活 ${ship.suspendTicks.toFixed(1)}s`;
      return ship.suspendCd > 0 ? `CD ${ship.suspendCd.toFixed(1)}s` : '可用';
    }
    if (key === 'remote_bomb') {
      return ship.bombCd > 0 ? `CD ${ship.bombCd.toFixed(1)}s` : '可用';
    }
    if (key === 'leap') {
      if (ship.leapPhase === 'prep') return `准备 ${ship.leapTicks.toFixed(1)}s`;
      if (ship.leapPhase === 'cooldown') return `CD ${ship.leapCd.toFixed(1)}s`;
      return '可用';
    }
    return '';
  }

  private droneStatusText(ship: RenderShip, key: string): string {
    const cd = ship.droneCds[key] || 0;
    return cd > 0 ? `CD ${cd.toFixed(1)}s` : '可用';
  }

  private handleTeleportClick(): void {
    const me = this.myShip();
    if (!me || !me.alive || me.teleportPhase !== 'ready') return;
    this.send({ type: 'activate_module', module: 'teleport' });
    this.teleportPicking = true;
    this.updateSelHint();
  }

  private handleBondClick(): void {
    const me = this.myShip();
    if (!me || !me.alive) return;
    if (me.bondPhase === 'picking') {
      this.bondPicking = true;
      this.updateSelHint();
      return;
    }
    if (me.bondPhase !== 'ready') return;
    this.send({ type: 'activate_module', module: 'bond' });
    this.bondPicking = true;
    this.updateSelHint();
  }

  private isTeleportClassPrepping(ship: RenderShip): boolean {
    // Leap is intentionally excluded: it only breaks a bond on landing.
    return ship.teleportPhase === 'prep' || ship.destinyPhase === 'prep';
  }

  private handleRocketClick(module: string): void {
    const me = this.myShip();
    if (!me || !me.alive || this.rocketAiming) return;
    const cd = module === 'delta_rocket' ? me.deltaCd : me.omegaCd;
    if (cd > 0) return;
    this.send({ type: 'activate_module', module });
    this.rocketAiming = module;
    this.updateSelHint();
  }

  private setHpText(txt: string, ratio: number): void {
    const pct = Math.max(0, Math.min(1, ratio)) * 100;
    this.hpTextBlack.textContent = txt;
    this.hpTextWhite.textContent = txt;
    this.hpTextBlack.style.clipPath = `inset(0 ${(100 - pct).toFixed(2)}% 0 0)`;
    this.hpTextWhite.style.clipPath = `inset(0 0 0 ${pct.toFixed(2)}%)`;
  }

  private shipStatusText(me: RenderShip): string {
    if (!me.alive) return '已阵亡';
    if (me.droneType) {
      if (me.waypoints.length > 0) return `移动中 · 剩余 ${this.travelTimeLeft(me).toFixed(1)}s`;
      if (me.droneType === 'laser_turret' && me.droneSetup > 0) return `部署中 ${me.droneSetup.toFixed(1)}s`;
      return `剩余寿命 ${me.droneLifetime.toFixed(1)}s`;
    }
    const hasVisibleBelt = (x: number, y: number): boolean => {
      for (const b of this.map.belts) {
        if (this.hiddenBelts.has(b.id)) continue;
        const dx = b.x - x;
        const dy = b.y - y;
        if (dx * dx + dy * dy < 1) return true;
      }
      return false;
    };
    if (me.waypoints.length > 0) {
      const last = me.waypoints[me.waypoints.length - 1];
      const base = hasVisibleBelt(last[0], last[1]) ? '移动至小行星带' : '移动至真空区';
      return `${base} · 剩余 ${this.travelTimeLeft(me).toFixed(1)}s`;
    }
    const near = this.nearestBelt(me.cx, me.cy);
    if (near) {
      const dx = near.x - me.cx;
      const dy = near.y - me.cy;
      if (dx * dx + dy * dy <= 50 * 50) return '泊靠在小行星带';
    }
    return '';  // parked/idle in void: show nothing
  }

  private travelTimeLeft(me: RenderShip): number {
    const spd = me.droneType ? (DRONE_MODULES[me.droneType]?.speed || SHIP.speed) : SHIP.speed;
    let remain = Math.hypot(me.waypoints[0][0] - me.cx, me.waypoints[0][1] - me.cy) / spd;
    for (let i = 1; i < me.waypoints.length; i++) {
      remain += Math.hypot(me.waypoints[i][0] - me.waypoints[i - 1][0], me.waypoints[i][1] - me.waypoints[i - 1][1]) / spd;
    }
    return remain;
  }

  private handleF3OrEsc(): void {
    if (this.deltaWaypointPicking) {
      this.deltaWaypointPicking = false;
      this.updateSelHint();
      return;
    }
    if (this.bondPicking) {
      this.bondPicking = false;
      this.send({ type: 'cancel_bond' });
      this.updateSelHint();
      return;
    }
    if (this.rocketAiming) {
      this.rocketAiming = null;
      this.send({ type: 'cancel_rocket' });
      this.updateSelHint();
      return;
    }
    if (this.teleportPicking) {
      this.teleportPicking = false;
      this.send({ type: 'cancel_teleport' });
      this.updateSelHint();
      return;
    }
    if (this.dronePicking) {
      this.dronePicking = null;
      this.updateSelHint();
      return;
    }
    const meEsc = this.myShip();
    if (meEsc && meEsc.alive && meEsc.teleportPhase === 'prep') {
      this.send({ type: 'cancel_teleport' });
      return;
    }
    if (meEsc && meEsc.alive && meEsc.destinyPhase === 'prep') {
      this.send({ type: 'cancel_destiny' });
      return;
    }
    if (meEsc && meEsc.alive && meEsc.leapPhase === 'prep') {
      this.send({ type: 'cancel_leap' });
      return;
    }
    if (this.selectMode !== 'off') {
      this.selectMode = 'off';
      this.pickedBelt = null;
      this.updateSelHint();
      this.send({ type: 'pending', waypoint: null });
      return;
    }
    this.removeLastAppend();
  }

  private removeLastAppend(): void {
    const me = this.myShip();
    if (!me || me.waypoints.length <= 1) return;
    // remove the last appended waypoint (destination stays locked)
    this.sendCmd(me.waypoints.slice(0, -1));
  }

  private selectTargetAt(clientX: number, clientY: number): void {
    if (this.selectMode !== 'off') return;
    const [wx, wy] = this.toWorld(clientX, clientY);
    const scale = this.transform.scale;
    for (const rs of this.ships.values()) {
      if (!rs.alive) continue;
      const dx = (wx - rs.cx) * scale;
      const dy = (wy - rs.cy) * scale;
      if (Math.hypot(dx, dy) <= SPRITE_W_PX / 2 + 8) {
        this.inspected = { kind: 'ship', id: rs.id };
        this.updateHud();
        return;
      }
    }
    for (const ms of this.missiles) {
      const dx = (wx - ms.x) * scale;
      const dy = (wy - ms.y) * scale;
      if (Math.hypot(dx, dy) <= 16) {
        this.inspected = { kind: 'missile', id: ms.id };
        this.updateHud();
        return;
      }
    }
    // clicked empty space: no selection, bottom HUD hidden and F1 disabled
    this.inspected = null;
    this.detailMode = false;
    this.detailPanelEl.hidden = true;
    this.updateHud();
  }

  private resolveShown(): { kind: 'ship'; ship: RenderShip } | { kind: 'missile'; ms: MissileSnap } | null {
    const inspected = this.inspected;
    if (!inspected) return null;
    if (inspected.kind === 'ship') {
      const ship = this.ships.get(inspected.id);
      if (!ship || !ship.alive) {
        this.inspected = null;
        return null;
      }
      return { kind: 'ship', ship };
    }
    const ms = this.missiles.find((m) => m.id === inspected.id);
    if (!ms) {
      this.inspected = null;
      return null;
    }
    return { kind: 'missile', ms };
  }

  private updateSelHint(): void {
    if (this.deltaWaypointPicking) {
      this.selHintEl.textContent = '请单击选择德尔塔火箭第二航点（ESC/F3 取消）';
      this.selHintEl.style.display = 'block';
      this.confirmRowEl.style.display = 'none';
      this.hintEl.style.display = 'none';
      return;
    }
    if (this.bondPicking) {
      this.selHintEl.textContent = '请单击选择捆绑目标敌舰（ESC 取消）';
      this.selHintEl.style.display = 'block';
      this.confirmRowEl.style.display = 'none';
      this.hintEl.style.display = 'none';
      return;
    }
    if (this.rocketAiming) {
      this.selHintEl.textContent = '请单击选择火箭落点（ESC 取消）';
      this.selHintEl.style.display = 'block';
      this.confirmRowEl.style.display = 'none';
      this.hintEl.style.display = 'none';
      return;
    }
    if (this.teleportPicking) {
      this.selHintEl.textContent = '请单击选择传送目标小行星带（ESC 取消）';
      this.selHintEl.style.display = 'block';
      this.confirmRowEl.style.display = 'none';
      this.hintEl.style.display = 'none';
      return;
    }
    if (this.dronePicking) {
      const cfg = DRONE_MODULES[this.dronePicking];
      this.selHintEl.textContent = `请单击选择${cfg?.label || '无人机'}落点（ESC 取消）`;
      this.selHintEl.style.display = 'block';
      this.confirmRowEl.style.display = 'none';
      this.hintEl.style.display = 'none';
      return;
    }
    if (this.selectMode === 'picking') {
      this.selHintEl.textContent = '请单击选择小行星（ESC/F3 取消）';
      this.selHintEl.style.display = 'block';
    } else if (this.selectMode === 'confirming') {
      this.selHintEl.textContent = '再次按 F2 确认 · ESC/F3 取消';
      this.selHintEl.style.display = 'block';
    } else {
      this.selHintEl.style.display = 'none';
    }
    this.confirmRowEl.style.display = this.selectMode === 'confirming' ? 'flex' : 'none';
    this.hintEl.style.display = this.selectMode === 'off' ? 'block' : 'none';
  }

  private sendCmd(waypoints: Array<[number, number]>): void {
    if (!this.myShipId) return;  // 观战者无己方舰船，不能移动
    this.send({ type: 'cmd', ship_id: this.myShipId, waypoints });
  }

  // ---------- state ----------

  updateState(snap: Snapshot): void {
    this.timeLeft = snap.time_left;
    this.remaining = snap.remaining;
    this.serverT = snap.t;
    if (snap.circle) this.circle = snap.circle;
    this.hiddenBelts = new Set(snap.hidden_belt_ids || []);
    this.missiles = snap.missiles || [];
    if (this.deltaWaypointPicking && !this.deltaWaypointMissile()) {
      this.deltaWaypointPicking = false;
      this.updateSelHint();
    }
    const snapById = new Map<string, ShipSnap>(snap.ships.map((s) => [s.id, s]));
    for (const s of snap.ships) {
      let rs = this.ships.get(s.id);
      if (!rs) {
        rs = {
          id: s.id, color: s.color, weapon: s.weapon,
          weaponVariant: (s.weapon_variant || 'none') as ModuleVariant,
          name: s.name,
          cx: s.x, cy: s.y, tx: s.x, ty: s.y,
          heading: s.heading, targetHeading: s.heading,
          hp: s.hp, maxHp: s.max_hp, alive: s.alive, waypoints: [],
          pendingDest: s.pending_dest,
          playerId: s.player_id, targetId: s.target_id,
          targets: s.targets || [],
          laserRamp: s.laser_ramp || 0,
          weaponEffectPhase: s.weapon_effect_phase || 'ready',
          weaponEffectTicks: s.weapon_effect_ticks || 0,
          weaponEffectCd: s.weapon_effect_cd || 0,
          dualRamps: s.dual_ramps || [0, 0],
          damageMult: s.damage_mult || 1,
          fireTicks: s.fire_ticks || 0,
          shieldType: s.shield || 'none',
          shieldVariant: (s.shield_variant || 'none') as ModuleVariant,
          shieldPhase: s.shield_phase || 'ready',
          shieldTimer: s.shield_timer || 0,
          shieldHp: s.shield_hp || 0,
          shieldRegenTicks: s.shield_regen_ticks || 0,
          shieldDisabledTicks: s.shield_disabled_ticks || 0,
          shieldBypassPct: s.shield_bypass_pct || 0,
          shieldBypassTicks: s.shield_bypass_ticks || 0,
          omegaDarkAuraTicks: s.omega_dark_aura_ticks || 0,
          chainMode: s.chain_mode || 'attack',
          chainLinks: s.chain_links || 0,
          chainLinkedTo: s.chain_linked_to || null,
          cerberusType: s.cerberus_type || null,
          cerberusSector: s.cerberus_sector ? [s.cerberus_sector[0], s.cerberus_sector[1]] : null,
          combatModules: s.combat_modules || [],
          combatModuleVariants: (s.combat_module_variants || []) as ModuleVariant[],
          empTicks: s.emp_ticks || 0,
          empCd: s.emp_cd || 0,
          fortifyTicks: s.fortify_ticks || 0,
          fortifyCd: s.fortify_cd || 0,
          teleportPhase: s.teleport_phase || 'ready',
          teleportTicks: s.teleport_ticks || 0,
          teleportCd: s.teleport_cd || 0,
          teleportTarget: s.teleport_target ? [s.teleport_target[0], s.teleport_target[1]] : null,
          amplifierTicks: s.amplifier_ticks || 0,
          amplifierCd: s.amplifier_cd || 0,
          destinyPhase: s.destiny_phase || 'ready',
          destinyTicks: s.destiny_ticks || 0,
          destinyCd: s.destiny_cd || 0,
          barrierTicks: s.barrier_ticks || 0,
          barrierCd: s.barrier_cd || 0,
          vengeancePhase: s.vengeance_phase || 'idle',
          vengeanceTicks: s.vengeance_ticks || 0,
          vengeanceCd: s.vengeance_cd || 0,
          bondPhase: s.bond_phase || 'ready',
          bondTargetId: s.bond_target_id || null,
          bondTicks: s.bond_ticks || 0,
          bondCd: s.bond_cd || 0,
          rocketPhase: s.rocket_phase || 'ready',
          rocketModule: s.rocket_module || '',
          deltaCd: s.delta_cd || 0,
          omegaCd: s.omega_cd || 0,
          suspendTicks: s.suspend_ticks || 0,
          suspendCd: s.suspend_cd || 0,
          bombCd: s.bomb_cd || 0,
          droneType: s.drone_type || null,
          droneOwner: s.drone_owner || null,
          droneModules: s.drone_modules || [],
          droneModuleVariants: (s.drone_module_variants || []) as ModuleVariant[],
          droneCds: s.drone_cds || {},
          droneLifetime: s.drone_lifetime || 0,
          droneSetup: s.drone_setup || 0,
          leapPhase: s.leap_phase || 'ready',
          leapTicks: s.leap_ticks || 0,
          leapCd: s.leap_cd || 0,
          leapTarget: s.leap_target ? [s.leap_target[0], s.leap_target[1]] : null,
        };
        this.ships.set(s.id, rs);
      }
      rs.tx = s.x;
      rs.ty = s.y;
      rs.targetHeading = s.heading;
      rs.hp = s.hp;
      rs.maxHp = s.max_hp;
      rs.alive = s.alive;
      rs.waypoints = s.waypoints;
      rs.pendingDest = s.pending_dest;
      rs.playerId = s.player_id;
      rs.targetId = s.target_id;
      rs.targets = s.targets || [];
      rs.weaponVariant = (s.weapon_variant || 'none') as ModuleVariant;
      rs.laserRamp = s.laser_ramp || 0;
      rs.weaponEffectPhase = s.weapon_effect_phase || 'ready';
      rs.weaponEffectTicks = s.weapon_effect_ticks || 0;
      rs.weaponEffectCd = s.weapon_effect_cd || 0;
      rs.dualRamps = s.dual_ramps || [0, 0];
      rs.damageMult = s.damage_mult || 1;
      rs.fireTicks = s.fire_ticks || 0;
      rs.shieldType = s.shield || 'none';
      rs.shieldVariant = (s.shield_variant || 'none') as ModuleVariant;
      rs.shieldPhase = s.shield_phase || 'ready';
      rs.shieldTimer = s.shield_timer || 0;
      rs.shieldHp = s.shield_hp || 0;
      rs.shieldRegenTicks = s.shield_regen_ticks || 0;
      rs.shieldDisabledTicks = s.shield_disabled_ticks || 0;
      rs.shieldBypassPct = s.shield_bypass_pct || 0;
      rs.shieldBypassTicks = s.shield_bypass_ticks || 0;
      rs.omegaDarkAuraTicks = s.omega_dark_aura_ticks || 0;
      rs.chainMode = s.chain_mode || 'attack';
      rs.chainLinks = s.chain_links || 0;
      rs.chainLinkedTo = s.chain_linked_to || null;
      rs.cerberusType = s.cerberus_type || null;
      rs.cerberusSector = s.cerberus_sector ? [s.cerberus_sector[0], s.cerberus_sector[1]] : null;
      rs.combatModules = s.combat_modules || [];
      rs.combatModuleVariants = (s.combat_module_variants || []) as ModuleVariant[];
      rs.empTicks = s.emp_ticks || 0;
      rs.empCd = s.emp_cd || 0;
      rs.fortifyTicks = s.fortify_ticks || 0;
      rs.fortifyCd = s.fortify_cd || 0;
      rs.teleportPhase = s.teleport_phase || 'ready';
      rs.teleportTicks = s.teleport_ticks || 0;
      rs.teleportCd = s.teleport_cd || 0;
      rs.teleportTarget = s.teleport_target ? [s.teleport_target[0], s.teleport_target[1]] : null;
      rs.amplifierTicks = s.amplifier_ticks || 0;
      rs.amplifierCd = s.amplifier_cd || 0;
      rs.destinyPhase = s.destiny_phase || 'ready';
      rs.destinyTicks = s.destiny_ticks || 0;
      rs.destinyCd = s.destiny_cd || 0;
      rs.barrierTicks = s.barrier_ticks || 0;
      rs.barrierCd = s.barrier_cd || 0;
      rs.vengeancePhase = s.vengeance_phase || 'idle';
      rs.vengeanceTicks = s.vengeance_ticks || 0;
      rs.vengeanceCd = s.vengeance_cd || 0;
      rs.bondPhase = s.bond_phase || 'ready';
      rs.bondTargetId = s.bond_target_id || null;
      rs.bondTicks = s.bond_ticks || 0;
      rs.bondCd = s.bond_cd || 0;
      rs.rocketPhase = s.rocket_phase || 'ready';
      rs.rocketModule = s.rocket_module || '';
      rs.deltaCd = s.delta_cd || 0;
      rs.omegaCd = s.omega_cd || 0;
      rs.suspendTicks = s.suspend_ticks || 0;
      rs.suspendCd = s.suspend_cd || 0;
      rs.bombCd = s.bomb_cd || 0;
      rs.droneType = s.drone_type || null;
      rs.droneOwner = s.drone_owner || null;
      rs.droneModules = s.drone_modules || [];
      rs.droneModuleVariants = (s.drone_module_variants || []) as ModuleVariant[];
      rs.droneCds = s.drone_cds || {};
      rs.droneLifetime = s.drone_lifetime || 0;
      rs.droneSetup = s.drone_setup || 0;
      rs.leapPhase = s.leap_phase || 'ready';
      rs.leapTicks = s.leap_ticks || 0;
      rs.leapCd = s.leap_cd || 0;
      rs.leapTarget = s.leap_target ? [s.leap_target[0], s.leap_target[1]] : null;
    }
    for (const id of [...this.ships.keys()]) {
      if (!snapById.has(id)) this.ships.delete(id);
    }

    const now = performance.now();
    for (const ev of snap.events) {
      if (ev.kind === 'shot') {
        const a = this.ships.get(ev.from);
        if (!a) continue;
        let tx = 0, ty = 0;
        const b = ev.to ? this.ships.get(ev.to) : undefined;
        if (b) {
          tx = b.cx; ty = b.cy;
        } else if (ev.to_x !== undefined && ev.to_y !== undefined) {
          tx = ev.to_x; ty = ev.to_y;
        } else {
          continue;
        }
        const dur = (ev.weapon === 'laser' || ev.weapon === 'chain_ray') ? 0.35 : 0.25;
        const teamColor = ev.from === this.myShipId ? '#80D8FB' : '#FF608E';
        const visuals: Array<{ color: string; offsetPx: number }> = [
          { color: teamColor, offsetPx: 0 },
        ];
        if (ev.weapon === 'laser' && a.weaponEffectPhase === 'active') {
          if (a.weaponVariant === 'dark') {
            visuals.push(
              { color: teamColor, offsetPx: -3 },
              { color: teamColor, offsetPx: 3 },
            );
          } else if (a.weaponVariant === 'light') {
            visuals.push({ color: '#3B82F6', offsetPx: 3 });
          }
        }
        for (const visual of visuals) {
          this.beams.push({
            x1: a.cx, y1: a.cy, x2: tx, y2: ty,
            color: visual.color,
            t0: now, dur, weapon: ev.weapon,
            offsetPx: visual.offsetPx,
          });
        }
      } else if (ev.kind === 'missile_hit' || ev.kind === 'missile_destroyed') {
        this.explosions.push({ x: ev.x || 0, y: ev.y || 0, t0: now, weapon: ev.weapon || '' });
      } else if (ev.kind === 'pulse') {
        this.pulses.push({
          x: ev.x || 0, y: ev.y || 0, range: ev.range || 120,
          color: ev.from === this.myShipId ? '#80D8FB' : '#FF608E',
          t0: now,
        });
      } else if (ev.kind === 'emp') {
        this.pulses.push({ x: ev.x || 0, y: ev.y || 0, range: ev.range || 120, color: 'rgba(128,216,251,0.9)', t0: now });
      } else if (ev.kind === 'teleport') {
        this.explosions.push({ x: ev.x || 0, y: ev.y || 0, t0: now, weapon: 'teleport' });
      } else if (ev.kind === 'destiny') {
        this.pulses.push({ x: ev.x || 0, y: ev.y || 0, range: ev.range || 100, color: 'rgba(255,90,120,0.95)', t0: now });
      } else if (ev.kind === 'vengeance') {
        this.pulses.push({ x: ev.x || 0, y: ev.y || 0, range: ev.range || 300, color: 'rgba(255,140,40,0.95)', t0: now });
      } else if (ev.kind === 'amplifier') {
        this.pulses.push({ x: ev.x || 0, y: ev.y || 0, range: ev.range || 130, color: 'rgba(190,120,255,0.9)', t0: now });
      } else if (ev.kind === 'leap_prep') {
        this.pulses.push({ x: ev.x || 0, y: ev.y || 0, range: COMBAT_MODULES.leap.range || 200, color: 'rgba(128,216,251,0.5)', t0: now });
      } else if (ev.kind === 'leap') {
        this.explosions.push({ x: ev.x || 0, y: ev.y || 0, t0: now, weapon: 'leap' });
      } else if (ev.kind === 'drone_teleport') {
        this.pulses.push({ x: ev.x || 0, y: ev.y || 0, range: 60, color: 'rgba(128,216,251,0.7)', t0: now });
      } else if (ev.kind === 'drone_destroyed' || ev.kind === 'drone_expired') {
        this.explosions.push({ x: ev.x || 0, y: ev.y || 0, t0: now, weapon: 'drone' });
      } else if (ev.kind === 'shield_disabled') {
        this.pulses.push({
          x: ev.x || 0, y: ev.y || 0, range: 36,
          color: 'rgba(110,120,145,0.9)', t0: now,
        });
      }
    }
    if (this.beams.length > 120) this.beams.splice(0, this.beams.length - 120);
    this.updateHud();
  }

  private variantForModule(ship: RenderShip, key: string): ModuleVariant {
    if (key === ship.weapon) return ship.weaponVariant;
    if (key === ship.shieldType) return ship.shieldVariant;
    const ci = ship.combatModules.indexOf(key);
    if (ci >= 0) return ship.combatModuleVariants[ci] || 'none';
    const di = (ship.droneModules || []).indexOf(key);
    if (di >= 0) return ship.droneModuleVariants[di] || 'none';
    return 'none';
  }

  private laserActivation(ship: RenderShip): { duration: number; cooldown: number; damageMultiplier?: number; healRatePct?: number } | undefined {
    if (ship.weapon !== 'laser' || ship.weaponVariant === 'none') return undefined;
    return VARIANT_EFFECTS[`laser:${ship.weaponVariant}`]?.activation;
  }

  private weaponEffectStatus(ship: RenderShip): string {
    const activation = this.laserActivation(ship);
    if (!activation) return '';
    if (ship.weaponEffectPhase === 'active') return `激活 ${ship.weaponEffectTicks.toFixed(1)}s`;
    if (ship.weaponEffectPhase === 'cooldown') return `CD ${ship.weaponEffectCd.toFixed(1)}s`;
    if (ship.weaponVariant === 'dark') return '可用·伤害3倍';
    return `可用·吸血${activation.healRatePct || 0}%`;
  }

  private buildModuleIcons(ship: RenderShip | null): void {
    const container = this.moduleIconsEl;
    container.replaceChildren();
    this.shieldStatusEl = null;
    this.shieldSquareEl = null;
    this.weaponStatusEl = null;
    this.weaponSquareEl = null;
    this.chainIconImgEl = null;
    this.weaponDpsEl = null;
    this.moduleStatusEls = {};
    this.moduleSquares = {};
    if (!ship) {
      this.moduleIconsEl.style.display = 'none';
      return;
    }
    this.moduleIconsEl.style.display = 'flex';
    const own = ship.id === this.myShipId;
    const keys: string[] = ship.droneType && !ship.weapon ? [] : [ship.weapon];
    if (ship.shieldType && ship.shieldType !== 'none') keys.push(ship.shieldType);
    for (const m of ship.combatModules || []) keys.push(m);
    for (const m of ship.droneModules || []) keys.push(m);
    for (const key of keys) {
      const wrap = document.createElement('div');
      wrap.className = 'modIcon';
      const iconRow = document.createElement('div');
      iconRow.className = 'iconRow';
      const variant = this.variantForModule(ship, key);
      if (variant !== 'none') {
        const swatch = document.createElement('span');
        swatch.className = 'variantSwatch ' + variant;
        swatch.title = variant === 'light' ? '光物质变种' : '暗物质变种';
        swatch.style.background = variantSwatchColor(variant, true);
        iconRow.appendChild(swatch);
      }
      const sq = document.createElement('div');
      sq.className = 'sq';
      const img = document.createElement('img');
      img.src = (ship.droneModules || []).includes(key)
        ? (DRONE_MODULE_ICONS[key] || '')
        : (MODULE_ICONS[key] || '');
      img.alt = key;
      sq.appendChild(img);
      iconRow.appendChild(sq);
      wrap.appendChild(iconRow);
      const st = document.createElement('span');
      st.className = 'st';
      wrap.appendChild(st);
      if (ship.shieldType !== 'none' && key === ship.shieldType) {
        if (own && ship.shieldType !== 'regen' && ship.shieldType !== 'motion') {
          sq.classList.add('clickable');
          sq.addEventListener('click', () => this.send({ type: 'activate_shield' }));
        }
        this.shieldStatusEl = st;
        this.shieldSquareEl = sq;
      } else if (key in COMBAT_MODULES) {
        this.moduleStatusEls[key] = st;
        this.moduleSquares[key] = sq;
        sq.addEventListener('mouseenter', () => { this.hoveredModule = key; });
        sq.addEventListener('mouseleave', () => { if (this.hoveredModule === key) this.hoveredModule = null; });
        if (own && key !== 'solitude' && key !== 'vengeance') {
          sq.classList.add('clickable');
          sq.addEventListener('click', () => {
            if (key === 'teleport') this.handleTeleportClick();
            else if (key === 'bond') this.handleBondClick();
            else if (key === 'delta_rocket' || key === 'omega_rocket') this.handleRocketClick(key);
            else this.send({ type: 'activate_module', module: key });
          });
        }
      } else if ((ship.droneModules || []).includes(key)) {
        this.moduleStatusEls[key] = st;
        this.moduleSquares[key] = sq;
        sq.addEventListener('mouseenter', () => { this.hoveredModule = key; });
        sq.addEventListener('mouseleave', () => { if (this.hoveredModule === key) this.hoveredModule = null; });
        if (own) {
          sq.classList.add('clickable');
          sq.addEventListener('click', () => {
            if (this.dronePicking === key) {
              this.dronePicking = null;
              this.updateSelHint();
              return;
            }
            this.dronePicking = key;
            this.updateSelHint();
          });
        }
      } else if (key === ship.weapon) {
        this.weaponStatusEl = st;
        this.weaponSquareEl = sq;
        const dpsSpan = document.createElement('span');
        dpsSpan.className = 'dps';
        wrap.insertBefore(dpsSpan, iconRow);  // real-time DPS above the weapon icon
        this.weaponDpsEl = dpsSpan;
        if (ship.weapon === 'chain_ray') {
          this.chainIconImgEl = img;
          const alt = ship.chainMode === 'support'
            ? (ship.chainLinkedTo ? 'chain_ray_linked' : 'chain_ray_unlinked')
            : '';
          if (alt) img.src = MODULE_ICONS[alt] || img.src;
          if (own) {
            sq.classList.add('clickable');
            sq.addEventListener('click', () => this.send({ type: 'toggle_chain_mode' }));
          }
        } else if (own && this.laserActivation(ship)) {
          sq.addEventListener('click', () => {
            if (ship.weaponEffectPhase === 'ready') {
              this.send({ type: 'activate_weapon' });
            }
          });
        }
      }
      const isShield = key in SHIELDS && key !== 'none';
      container.appendChild(wrap);
      img.onload = () => {
        const base = dominantColor(img);
        sq.style.background = isShield ? grayMixColor(base, 0.5) : darkenColor(base, 0.75);
      };
    }
  }

  private shieldStatusText(ship: RenderShip, own: boolean): { ratio: number; text: string; dim: number } {
    if (ship.shieldDisabledTicks > 0) {
      return { ratio: 0, text: `护盾失效 ${ship.shieldDisabledTicks.toFixed(1)}s`, dim: 0.35 };
    }
    let shieldRatio = 0;
    let shieldStatus = '';
    let dim = 1;
    if (ship.shieldType === 'alpha') {
      if (ship.shieldPhase === 'active') {
        shieldRatio = 1;
        shieldStatus = own ? `无敌 ${ship.shieldTimer.toFixed(1)}s` : '无敌';
      } else if (ship.shieldPhase === 'cooling') {
        shieldStatus = `冷却 ${ship.shieldTimer.toFixed(1)}s`;
        dim = 0.4;
      } else {
        shieldStatus = own ? '可用（点击激活）' : '可用';
      }
    } else if (ship.shieldType === 'regen') {
      const strength = SHIELDS.regen.strength || 11000;
      shieldRatio = Math.max(0, Math.min(1, ship.shieldHp / strength));
      if (ship.shieldHp >= strength) {
        shieldStatus = '';
      } else if ((ship.shieldRegenTicks || 0) > 0) {
        shieldStatus = `恢复 ${ship.shieldRegenTicks.toFixed(1)}s`;
      } else {
        shieldStatus = '恢复中';
      }
    } else if (ship.shieldType === 'impulse') {
      const strength = SHIELDS.impulse.strength || 6390;
      if (ship.shieldPhase === 'impulse' || ship.shieldPhase === 'active') {
        shieldRatio = Math.max(0, Math.min(1, ship.shieldHp / strength));
        shieldStatus = ship.shieldPhase === 'impulse'
          ? `脉冲 ${ship.shieldTimer.toFixed(1)}s`
          : `激活 ${ship.shieldTimer.toFixed(1)}s`;
      } else if (ship.shieldPhase === 'cooling') {
        shieldStatus = `冷却 ${ship.shieldTimer.toFixed(1)}s`;
        dim = 0.4;
      } else {
        shieldStatus = own ? '可用（点击激活）' : '可用';
      }
    } else if (ship.shieldType === 'omega') {
      const strength = SHIELDS.omega.strength || 11000;
      if (ship.shieldPhase === 'active') {
        shieldRatio = Math.max(0, Math.min(1, ship.shieldHp / strength));
        shieldStatus = own ? `激活 ${ship.shieldTimer.toFixed(1)}s` : '激活';
      } else if (ship.shieldPhase === 'cooling') {
        shieldStatus = `冷却 ${ship.shieldTimer.toFixed(1)}s`;
        dim = 0.4;
      } else {
        shieldStatus = own ? '可用（点击激活）' : '可用';
      }
    } else if (ship.shieldType === 'blast') {
      const strength = SHIELDS.blast.strength || 20000;
      if (ship.shieldPhase === 'active') {
        shieldRatio = Math.max(0, Math.min(1, ship.shieldHp / strength));
        shieldStatus = own ? `激活 ${ship.shieldTimer.toFixed(1)}s` : '激活';
      } else if (ship.shieldPhase === 'cooling') {
        shieldStatus = `冷却 ${ship.shieldTimer.toFixed(1)}s`;
        dim = 0.4;
      } else {
        shieldStatus = own ? '可用（点击激活）' : '可用';
      }
    } else if (ship.shieldType === 'ally') {
      const strength = SHIELDS.ally.strength || 20000;
      if (ship.shieldPhase === 'active') {
        shieldRatio = Math.max(0, Math.min(1, ship.shieldHp / strength));
        shieldStatus = own ? `激活 ${ship.shieldTimer.toFixed(1)}s` : '激活';
      } else if (ship.shieldPhase === 'cooling') {
        shieldStatus = `冷却 ${ship.shieldTimer.toFixed(1)}s`;
        dim = 0.4;
      } else {
        shieldStatus = own ? '可用（点击激活）' : '可用';
      }
    } else if (ship.shieldType === 'motion') {
      const pct = SHIELDS.motion.motionPct || 15;
      if (ship.shieldPhase === 'active') {
        shieldRatio = 1;
        shieldStatus = `移动中 · 吸收 ${pct}%`;
      } else {
        shieldStatus = '静止失效';
      }
    }
    const variants: string[] = [];
    if (ship.shieldType === 'omega' && ship.shieldVariant === 'dark'
        && ship.omegaDarkAuraTicks > 0) {
      variants.push(`压制 ${ship.omegaDarkAuraTicks.toFixed(1)}s`);
    }
    if (ship.shieldBypassPct > 0 && ship.shieldBypassTicks > 0) {
      variants.push(`穿透 ${ship.shieldBypassPct.toFixed(0)}% ${ship.shieldBypassTicks.toFixed(1)}s`);
    }
    if (variants.length > 0) {
      shieldStatus = shieldStatus ? `${shieldStatus} · ${variants.join(' · ')}` : variants.join(' · ');
    }
    return { ratio: shieldRatio, text: shieldStatus, dim };
  }

  private updateHud(): void {
    const shown = this.resolveShown();
    // top-right: shrink countdown + match time (always visible)
    const mm = Math.floor(this.timeLeft / 60);
    const ss = Math.max(0, Math.ceil(this.timeLeft % 60));
    let countdown = '';
    if (this.circle) {
      const left = Math.max(0, this.circle.next_shrink_at - this.serverT);
      const txt = left <= 5 ? left.toFixed(1) : String(Math.ceil(left));
      countdown = `缩圈 ${txt}s`;
    }
    this.hudRight.innerHTML = `${countdown}<br><span style="opacity:.6;font-size:12px">${String(mm).padStart(2, '0')}:${String(ss).padStart(2, '0')}</span>`;
    // no selection: hide the bottom HUD and disable F1 details
    if (!shown) {
      this.hudPanelEl.style.display = 'none';
      this.moduleIconsEl.style.display = 'none';
      this.sailBtnEl.style.visibility = 'hidden';
      this.confirmRowEl.style.display = 'none';
      this.tpBarEl.style.display = 'none';
      this.detailMode = false;
      this.detailPanelEl.hidden = true;
      return;
    }
    this.hudPanelEl.style.display = 'flex';
    this.moduleIconsEl.style.display = shown.kind === 'ship' ? 'flex' : 'none';
    // title + status of the shown target
    if (shown.kind === 'missile') {
      const ms = shown.ms;
      this.shipTitleEl.textContent = `导弹 · ${WEAPONS[ms.weapon as WeaponKey]?.label || ms.weapon}`;
      const leg = ms.weapon === 'delta_rocket'
        ? `第${(ms.delta_leg || 0) + 1}航段 · ` : '';
      this.shipStatusEl.textContent = (ms.emp_ticks || 0) > 0
        ? `已瘫痪 ${((ms.emp_ticks || 0) * 0.05).toFixed(1)}s`
        : `${leg}${(ms.speed || 0).toFixed(1)} AU/s`;
      this.tpBarEl.style.display = 'none';
    } else {
      const ship = shown.ship;
      this.shipTitleEl.textContent = ship.droneType
        ? `无人机 · ${DRONE_MODULES[ship.droneType]?.label || ship.droneType}`
        : (ship.id !== this.myShipId ? `敌舰 ${ship.name}` : '战斗舰');
      const shownPrep = ship.teleportPhase === 'prep' || ship.leapPhase === 'prep';
      this.shipStatusEl.textContent = ship.empTicks > 0
        ? `已瘫痪 ${(ship.empTicks * 0.05).toFixed(1)}s`
        : ship.teleportPhase === 'prep'
          ? '正在激活瞬间传送'
          : ship.leapPhase === 'prep'
            ? '正在激活信仰之跃'
            : this.shipStatusText(ship);
      if (shownPrep) {
        const left = Math.max(0, ship.teleportPhase === 'prep' ? ship.teleportTicks : ship.leapTicks);
        const total = ship.teleportPhase === 'prep'
          ? (COMBAT_MODULES.teleport.prep || 5)
          : (COMBAT_MODULES.leap.prep || 10);
        this.tpFillEl.style.width = `${Math.max(0, Math.min(100, left / total * 100)).toFixed(1)}%`;
        this.tpSecEl.textContent = `${left.toFixed(1)}秒`;
        this.tpBarEl.style.display = 'block';
      } else {
        this.tpBarEl.style.display = 'none';
      }
    }
    if (this.detailMode) this.updateDetailPanel();
    // sail/confirm only apply to the own ship
    const showingOwnShip = !this.spectator && shown.kind === 'ship' && shown.ship.id === this.myShipId;
    this.sailBtnEl.style.visibility = showingOwnShip || this.deltaWaypointMissile()
      ? 'visible' : 'hidden';
    this.confirmRowEl.style.display = this.selectMode === 'confirming' && showingOwnShip ? 'flex' : 'none';
    // module icons follow the shown target (hidden for missiles)
    const iconShip = shown.kind === 'ship' ? shown.ship : null;
    const iconsKey = iconShip
      ? `ship:${iconShip.id}:${iconShip.weapon}:${iconShip.weaponVariant}`
        + `|${iconShip.shieldType}:${iconShip.shieldVariant}`
        + `|${(iconShip.combatModules || []).join(',')}`
        + `:${(iconShip.combatModuleVariants || []).join(',')}`
        + `|${(iconShip.droneModules || []).join(',')}`
        + `:${(iconShip.droneModuleVariants || []).join(',')}`
      : 'none';
    if (this.iconsKey !== iconsKey) {
      this.iconsKey = iconsKey;
      this.buildModuleIcons(iconShip);
    }
    if (shown.kind === 'missile') {
      const ms = shown.ms;
      const ratio = ms.max_hp > 0 ? Math.max(0, Math.min(1, ms.hp / ms.max_hp)) : 0;
      this.hpSeg.style.width = `${(ratio * 100).toFixed(1)}%`;
      this.setHpText(`${Math.ceil(ms.hp)}/${ms.max_hp}`, ms.max_hp > 0 ? ms.hp / ms.max_hp : 0);
      this.shieldSeg.style.width = '0%';
      if (this.weaponStatusEl) this.weaponStatusEl.textContent = '';
      if (this.shieldStatusEl) this.shieldStatusEl.textContent = '';
      if (this.shieldSquareEl) this.shieldSquareEl.style.opacity = '1';
      if (this.weaponDpsEl) this.weaponDpsEl.textContent = '';
      return;
    }
    const ship = shown.ship;
    const hpRatio = Math.max(0, Math.min(1, ship.hp / ship.maxHp));
    this.hpSeg.style.width = `${(hpRatio * 100).toFixed(1)}%`;
    this.setHpText(`${Math.ceil(ship.hp)}/${ship.maxHp}`, ship.maxHp > 0 ? ship.hp / ship.maxHp : 0);
    const shield = this.shieldStatusText(ship, ship.id === this.myShipId);
    this.shieldSeg.style.width = `${(shield.ratio * 100).toFixed(1)}%`;
    if (this.weaponStatusEl) {
      const w = WEAPONS[ship.weapon as WeaponKey];
      if (ship.weapon === 'pulse' || ship.weapon === 'dart_launcher' || ship.weapon === 'rocket_launcher') {
        const cd = ship.fireTicks * 0.05;
        this.weaponStatusEl.textContent = cd > 0 ? `CD ${cd.toFixed(1)}s` : '可用';
      } else if (ship.weapon === 'laser' || ship.weapon === 'dual_laser' || ship.weapon === 'colossus_laser' || ship.weapon === 'phoenix_dual_laser') {
        const ramp = w.ramp || [];
        const rampTime = (ship.weapon === 'dual_laser' || ship.weapon === 'phoenix_dual_laser')
          ? Math.max(0, ...ship.dualRamps)
          : ship.laserRamp;
        const stage = ramp.filter(([at]) => rampTime >= at).length;
        const lines = [`升档 ${stage}/${ramp.length}`];
        const effect = this.weaponEffectStatus(ship);
        if (effect) lines.push(effect);
        this.weaponStatusEl.textContent = lines.join('\n');
      } else if (ship.weapon === 'chain_ray') {
        if (this.chainIconImgEl) {
          const alt = ship.chainMode === 'support'
            ? (ship.chainLinkedTo ? 'chain_ray_linked' : 'chain_ray_unlinked')
            : '';
          this.chainIconImgEl.src = alt
            ? (MODULE_ICONS[alt] || this.chainIconImgEl.src)
            : MODULE_ICONS.chain_ray;
        }
        if (ship.chainMode === 'support') {
          this.weaponStatusEl.textContent = ship.chainLinkedTo ? '支援·已链接' : '支援·未链接';
        } else {
          this.weaponStatusEl.textContent = ship.chainLinks > 0 ? `攻击·${ship.chainLinks}链` : '攻击';
        }
      } else {
        this.weaponStatusEl.textContent = '';
      }
    }
    if (this.shieldStatusEl) this.shieldStatusEl.textContent = shield.text;
    if (this.shieldSquareEl) this.shieldSquareEl.style.opacity = String(shield.dim);
    if (this.weaponSquareEl) {
      const canActivate = !this.spectator && ship.id === this.myShipId
        && !!this.laserActivation(ship) && ship.weaponEffectPhase === 'ready';
      this.weaponSquareEl.classList.toggle('clickable', canActivate);
      this.weaponSquareEl.classList.toggle('active', ship.weaponEffectPhase === 'active');
    }
    if (this.weaponDpsEl) this.weaponDpsEl.textContent = `DPS ${Math.round(this.shipDps(ship))}`;
    for (const key of ship.combatModules || []) {
      const el = this.moduleStatusEls[key];
      if (el) el.textContent = this.moduleStatusText(ship, key);
    }
    for (const key of ship.droneModules || []) {
      const el = this.moduleStatusEls[key];
      if (el) el.textContent = this.droneStatusText(ship, key);
    }
  }

  showGameOver(ranking: RankingRow[]): void {
    this.rankingEl.replaceChildren();
    for (const row of ranking) {
      const div = document.createElement('div');
      div.className = 'rrow';
      const rankSpan = document.createElement('span');
      rankSpan.className = 'rank';
      rankSpan.textContent = `${row.rank} 名`;
      const nameSpan = document.createElement('span');
      nameSpan.textContent = row.name;
      const stSpan = document.createElement('span');
      stSpan.className = 'st';
      stSpan.textContent = row.alive ? '存活' : '被摧毁';
      div.appendChild(rankSpan);
      div.appendChild(nameSpan);
      div.appendChild(stSpan);
      this.rankingEl.appendChild(div);
    }
    this.overlayEl.hidden = false;
    const back = document.getElementById('backBtn') as HTMLButtonElement;
    back.onclick = () => this.onReturnToRooms();
  }

  /** 观战者选择「留在对局」：关闭结束面板，停留在游戏画面。 */
  hideGameOver(): void {
    this.overlayEl.hidden = true;
  }

  /** 观战者留在对局且服务器开启下一局时，复用本画面继续观看。 */
  reset(info: { map: MapInfo; matchDuration: number; players: PlayerInfo[] }): void {
    this.map = info.map;
    this.totalPlayers = info.players.length;
    this.remaining = info.players.length;
    this.timeLeft = info.matchDuration;
    this.ships.clear();
    this.missiles = [];
    this.beams = [];
    this.explosions = [];
    this.pulses = [];
    this.circle = null;
    this.hiddenBelts = new Set();
    this.inspected = this.myShipId ? { kind: 'ship', id: this.myShipId } : null;
    this.selectMode = 'off';
    this.deltaWaypointPicking = false;
    this.teleportPicking = false;
    this.bondPicking = false;
    this.rocketAiming = null;
    this.dronePicking = null;
    this.iconsKey = '';
    this.resize();
    this.updateHud();
  }

  // ---------- render loop ----------

  private frame = (tms: number): void => {
    const dt = Math.min(0.05, (tms - this.lastT) / 1000 || 0.016);
    this.lastT = tms;
    this.smoothCamera(dt);
    this.smooth(dt);
    this.render();
    this.raf = requestAnimationFrame(this.frame);
  };

  private smooth(dt: number): void {
    const f = 1 - Math.exp(-dt * 10);
    for (const rs of this.ships.values()) {
      rs.cx += (rs.tx - rs.cx) * f;
      rs.cy += (rs.ty - rs.cy) * f;
      rs.heading = rs.targetHeading;
    }
  }

  private render(): void {
    const dpr = window.devicePixelRatio || 1;
    const ctx = this.ctx;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = '#0b1020';
    ctx.fillRect(0, 0, window.innerWidth, window.innerHeight);

    this.drawMap();
    this.drawCircle();
    this.drawBelts();
    this.drawBomberArea();
    this.drawStormOrbits();
    this.drawShieldAuras();
    this.drawRanges();
    this.drawModuleAuras();
    this.drawWaypoints();
    this.drawPendingRoutes();
    this.drawTeleportRoutes();
    this.drawBeams();
    this.drawShips();
    this.drawSelectedTarget();
    this.drawChainLinks();
    this.drawShipWarnings();
    this.drawMissiles();
    this.drawExplosions();
    this.drawPulses();
  }

  private drawMap(): void {
    const ctx = this.ctx;
    ctx.lineWidth = 1;
    for (const sec of this.map.sectors) {
      ctx.beginPath();
      for (let i = 0; i < 6; i++) {
        const a = (Math.PI / 180) * (0 + i * 60);
        const x = this.toScreenX(sec.x + this.map.edge * Math.cos(a));
        const y = this.toScreenY(sec.y + this.map.edge * Math.sin(a));
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.closePath();
      const isCenter = sec.q === 0 && sec.r === 0;
      ctx.strokeStyle = isCenter ? '#33466e' : '#1d2a45';
      ctx.stroke();
    }
  }

  private drawBomberArea(): void {
    const ctx = this.ctx;
    const bombers: RenderShip[] = [];
    if (this.altHeld) {
      for (const rs of this.ships.values()) {
        if (rs.alive && rs.cerberusType === 'bomber' && rs.cerberusSector) bombers.push(rs);
      }
    } else {
      const insp = this.inspected;
      if (insp && insp.kind === 'ship') {
        const rs = this.ships.get(insp.id);
        if (rs && rs.alive && rs.cerberusType === 'bomber' && rs.cerberusSector) bombers.push(rs);
      }
    }
    for (const rs of bombers) {
      const [hq, hr] = rs.cerberusSector as [number, number];
      const area = new Set<string>([`${hq},${hr}`]);
      const dirs: Array<[number, number]> = [[1, 0], [-1, 0], [0, 1], [0, -1], [1, -1], [-1, 1]];
      for (const [dq, dr] of dirs) area.add(`${hq + dq},${hr + dr}`);
      for (const key of area) {
        const [q, r] = key.split(',').map(Number);
        const sec = this.map.sectors.find((s) => s.q === q && s.r === r);
        if (!sec) continue;
        ctx.beginPath();
        for (let i = 0; i < 6; i++) {
          const a = (Math.PI / 180) * (i * 60);
          const x = this.toScreenX(sec.x + this.map.edge * Math.cos(a));
          const y = this.toScreenY(sec.y + this.map.edge * Math.sin(a));
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.closePath();
        ctx.strokeStyle = 'rgba(229,72,77,0.9)';
        ctx.lineWidth = 2;
        ctx.stroke();
      }
    }
  }

  private drawStormOrbits(): void {
    const ctx = this.ctx;
    for (const rs of this.ships.values()) {
      if (!rs.alive || rs.cerberusType !== 'storm' || !rs.cerberusSector) continue;
      const [q, r] = rs.cerberusSector;
      const sec = this.map.sectors.find((s) => s.q === q && s.r === r);
      if (!sec) continue;
      const cx = this.toScreenX(sec.x);
      const cy = this.toScreenY(sec.y);
      const rad = 140 * this.transform.scale;
      ctx.beginPath();
      ctx.arc(cx, cy, rad, 0, Math.PI * 2);
      ctx.strokeStyle = 'rgba(255,255,255,0.85)';
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
  }

  private drawCircle(): void {
    if (!this.circle) return;
    const ctx = this.ctx;
    const cx = this.toScreenX(this.circle.x);
    const cy = this.toScreenY(this.circle.y);
    const r = this.circle.radius * this.transform.scale;
    const rn = this.circle.next_radius * this.transform.scale;
    // area removed by the next shrink: red flashing semi-transparent donut
    const since = this.serverT - (this.circle.next_shrink_at - this.circle.interval);
    const period = since < 10 ? 1.0 : 0.25;
    const visible = (since % period) < period * 0.5;
    if (visible && rn < r) {
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.arc(cx, cy, rn, 0, Math.PI * 2, true);
      ctx.fillStyle = 'rgba(255,70,70,0.4)';
      ctx.fill();
    }
    // current circle (blue)
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.strokeStyle = 'rgba(128,216,251,0.55)';
    ctx.lineWidth = 2;
    ctx.stroke();
  }

  private drawBelts(): void {
    const ctx = this.ctx;
    for (const b of this.map.belts) {
      if (this.hiddenBelts.has(b.id)) continue;
      const sx = this.toScreenX(b.x);
      const sy = this.toScreenY(b.y);
      const r = Math.max(3, 14 * this.transform.scale);
      ctx.beginPath();
      ctx.arc(sx, sy, r, 0, Math.PI * 2);
      ctx.fillStyle = '#79849b';
      ctx.fill();
      ctx.strokeStyle = 'rgba(30,38,58,0.85)';
      ctx.lineWidth = 1;
      ctx.stroke();
      // craters
      ctx.fillStyle = 'rgba(30,38,58,0.35)';
      for (const [ox, oy, cr] of [[-r * 0.35, -r * 0.25, r * 0.16], [r * 0.3, r * 0.2, r * 0.13], [r * 0.05, -r * 0.45, r * 0.1]] as Array<[number, number, number]>) {
        ctx.beginPath();
        ctx.arc(sx + ox, sy + oy, cr, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }

  private drawShieldAuras(): void {
    const ctx = this.ctx;
    for (const rs of this.ships.values()) {
      if (!rs.alive) continue;
      if (rs.shieldDisabledTicks > 0) continue;
      const sx = this.toScreenX(rs.cx);
      const sy = this.toScreenY(rs.cy);
      if (rs.shieldType === 'impulse' && rs.shieldPhase === 'impulse') {
        const ir = (SHIELDS.impulse.range || 0) * this.transform.scale;
        if (ir <= 0) continue;
        const own = rs.id === this.myShipId;
        ctx.beginPath();
        ctx.arc(sx, sy, ir, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(255,215,0,0.12)';
        ctx.fill();
        ctx.strokeStyle = own ? 'rgba(255,215,0,0.7)' : 'rgba(255,215,0,0.45)';
        ctx.lineWidth = own ? 1.5 : 1;
        ctx.stroke();
      } else if (rs.shieldType === 'ally' && rs.shieldPhase === 'active') {
        const ar = (SHIELDS.ally.range || 160) * this.transform.scale;
        const astrength = SHIELDS.ally.strength || 20000;
        const aratio = Math.max(0, Math.min(1, rs.shieldHp / astrength));
        const own = rs.id === this.myShipId;
        const abase = own ? this.allyBaseBlue : this.allyBaseRed;
        const aring = own ? this.allyRingBlue : this.allyRingRed;
        if (abase) {
          ctx.save();
          ctx.globalAlpha = 0.85;
          ctx.drawImage(abase, sx - ar, sy - ar, ar * 2, ar * 2);
          ctx.restore();
        }
        if (aring) {
          ctx.save();
          ctx.globalAlpha = 0.9;
          ctx.beginPath();
          ctx.moveTo(sx, sy);
          ctx.arc(sx, sy, ar, -Math.PI / 2, -Math.PI / 2 + aratio * Math.PI * 2);
          ctx.closePath();
          ctx.clip();
          ctx.drawImage(aring, sx - ar, sy - ar, ar * 2, ar * 2);
          ctx.restore();
        }
      } else if (rs.shieldType === 'blast' && rs.shieldPhase === 'active' && this.blastRing) {
        // blast shield: AreaShieldRing tinted orange, scaled to the 180 AU range;
        // the ring's completeness follows the remaining shield strength (full ring
        // at 100%, right half at 50%, upper-left corner cut at 75%, ...)
        const r = (SHIELDS.blast.range || 180) * this.transform.scale;
        const strength = SHIELDS.blast.strength || 20000;
        const ratio = Math.max(0, Math.min(1, rs.shieldHp / strength));
        // ShipShield as the base bubble, scaled to the same size, never clipped
        if (this.blastBase) {
          ctx.save();
          ctx.globalAlpha = 0.85;
          ctx.drawImage(this.blastBase, sx - r, sy - r, r * 2, r * 2);
          ctx.restore();
        }
        // AreaShieldRing on top; completeness follows remaining strength
        ctx.save();
        ctx.globalAlpha = 0.9;
        ctx.beginPath();
        ctx.moveTo(sx, sy);
        ctx.arc(sx, sy, r, -Math.PI / 2, -Math.PI / 2 + ratio * Math.PI * 2);
        ctx.closePath();
        ctx.clip();
        ctx.drawImage(this.blastRing, sx - r, sy - r, r * 2, r * 2);
        ctx.restore();
      }
    }
  }

  private drawRanges(): void {
    const ctx = this.ctx;
    const showAll = this.altHeld || this.rangeToggle;
    for (const rs of this.ships.values()) {
      if (!rs.alive) continue;
      const sel = this.inspected?.kind === 'ship' && this.inspected.id === rs.id;
      if (!showAll && !sel) continue;
      const w = WEAPONS[rs.weapon as WeaponKey];
      if (!w) continue;  // support drones (repair/decoy) carry no weapon
      const own = rs.id === this.myShipId;
      const sx = this.toScreenX(rs.cx);
      const sy = this.toScreenY(rs.cy);
      const scale = this.transform.scale;

      // rocket minimum range: black semi-transparent circle (0.6)
      if (w.minRange) {
        const mr = w.minRange * scale;
        ctx.beginPath();
        ctx.arc(sx, sy, mr, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(0,0,0,0.6)';
        ctx.fill();
      }
      // chain ray support mode: light-blue translucent link-range circle
      if (rs.weapon === 'chain_ray' && rs.chainMode === 'support') {
        const lr = (w.linkRange || 360) * scale;
        ctx.beginPath();
        ctx.arc(sx, sy, lr, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(128,216,251,0.08)';
        ctx.fill();
        if (own) {
          ctx.font = '12px sans-serif';
          ctx.textAlign = 'center';
          ctx.fillStyle = 'rgba(128,216,251,0.85)';
          ctx.fillText(`链接范围 ${w.linkRange || 360} AU`, sx, sy - lr - 8);
        }
        continue;
      }
      // attack range: colorless semi-transparent circle, no dashed border
      const effRange = w.range + (w.linkRangePerLink || 0) * (rs.chainLinks || 0);
      const r = effRange * scale;
      ctx.beginPath();
      ctx.arc(sx, sy, r, 0, Math.PI * 2);
      ctx.fillStyle = own ? 'rgba(255,255,255,0.06)' : 'rgba(255,255,255,0.03)';
      ctx.fill();
      if (own) {
        ctx.font = '12px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillStyle = 'rgba(255,255,255,0.85)';
        ctx.fillText(`射程 ${effRange} AU`, sx, sy - r - 8);
      }
    }
    // combat module ranges: only while hovering the module icon
    if (this.hoveredModule && this.inspected?.kind === 'ship') {
      const rs = this.ships.get(this.inspected.id);
      if (rs && rs.alive && rs.combatModules.includes(this.hoveredModule)) {
        const hx = this.toScreenX(rs.cx);
        const hy = this.toScreenY(rs.cy);
        if (this.hoveredModule === 'emp') {
          const er = (COMBAT_MODULES.emp.range || 120) * this.transform.scale;
          ctx.beginPath();
          ctx.arc(hx, hy, er, 0, Math.PI * 2);
          ctx.strokeStyle = 'rgba(128,216,251,0.6)';
          ctx.setLineDash([4, 4]);
          ctx.lineWidth = 1.2;
          ctx.stroke();
          ctx.setLineDash([]);
        } else if (this.hoveredModule === 'teleport') {
          const tr = (COMBAT_MODULES.teleport.range || 1400) * this.transform.scale;
          ctx.beginPath();
          ctx.arc(hx, hy, tr, 0, Math.PI * 2);
          ctx.strokeStyle = 'rgba(255,255,255,0.5)';
          ctx.setLineDash([6, 6]);
          ctx.lineWidth = 1.2;
          ctx.stroke();
          ctx.setLineDash([]);
        } else {
          const cr = COMBAT_MODULES[this.hoveredModule]?.range;
          if (cr) {
            ctx.beginPath();
            ctx.arc(hx, hy, cr * this.transform.scale, 0, Math.PI * 2);
            ctx.strokeStyle = 'rgba(255,255,255,0.5)';
            ctx.setLineDash([6, 6]);
            ctx.lineWidth = 1.2;
            ctx.stroke();
            ctx.setLineDash([]);
          }
        }
      }
    }
    // drone module deploy range: hovering the icon or while picking a drop point
    const droneHover = this.hoveredModule && DRONE_MODULES[this.hoveredModule]
      ? this.hoveredModule : this.dronePicking;
    if (droneHover && this.inspected?.kind === 'ship') {
      const rs = this.ships.get(this.inspected.id);
      if (rs && rs.alive && (rs.droneModules || []).includes(droneHover)) {
        const cfg = DRONE_MODULES[droneHover];
        const hx = this.toScreenX(rs.cx);
        const hy = this.toScreenY(rs.cy);
        const dr = cfg.range * this.transform.scale;
        ctx.beginPath();
        ctx.arc(hx, hy, dr, 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(255,255,255,0.6)';
        ctx.setLineDash([6, 6]);
        ctx.lineWidth = 1.5;
        ctx.stroke();
        ctx.setLineDash([]);
        if (rs.id === this.myShipId) {
          ctx.font = '12px sans-serif';
          ctx.textAlign = 'center';
          ctx.fillStyle = 'rgba(255,255,255,0.85)';
          ctx.fillText(`部署范围 ${cfg.range} AU`, hx, hy - dr - 8);
        }
      }
    }
    // teleport target picking: always show the own ship's radius
    if (this.teleportPicking) {
      const me = this.myShip();
      if (me && me.alive) {
        const tr = (COMBAT_MODULES.teleport.range || 1400) * this.transform.scale;
        ctx.beginPath();
        ctx.arc(this.toScreenX(me.cx), this.toScreenY(me.cy), tr, 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(255,255,255,0.6)';
        ctx.setLineDash([6, 6]);
        ctx.lineWidth = 1.5;
        ctx.stroke();
        ctx.setLineDash([]);
      }
    }
  }

  private shipDps(rs: RenderShip): number {
    const w = WEAPONS[rs.weapon as WeaponKey];
    if (!w) return 0;  // support drones (repair/decoy) carry no weapon
    const mult = rs.damageMult || 1;
    if (rs.weapon === 'drone_rocket') {
      return ((w.missileDamage || 0) / (w.interval || 12)) * mult;
    }
    if (rs.weapon === 'laser' || rs.weapon === 'dual_laser' || rs.weapon === 'colossus_laser' || rs.weapon === 'phoenix_dual_laser') {
      const ramp = w.ramp || [];
      const rampTime = (rs.weapon === 'dual_laser' || rs.weapon === 'phoenix_dual_laser')
        ? Math.max(0, ...rs.dualRamps)
        : rs.laserRamp;
      const effectMult = rs.weapon === 'laser' && rs.weaponEffectPhase === 'active'
        ? (this.laserActivation(rs)?.damageMultiplier || 1)
        : 1;
      return rampDps(rampTime, ramp) * mult * effectMult;
    }
    if (rs.weapon === 'drone_laser') {
      // turret beam: show the max ramp stage (2400 DPS) as its nominal DPS
      const ramp = w.ramp || [];
      return rampDps(1e9, ramp) * mult;
    }
    if (rs.weapon === 'barrage') {
      let extras = 0;
      if (w.addDpsPerTarget && w.maxExtraTargets) {
        for (const o of this.ships.values()) {
          if (!o.alive || o.playerId === rs.playerId || o.id === rs.targetId) continue;
          if (Math.hypot(o.cx - rs.cx, o.cy - rs.cy) <= w.range) extras++;
        }
        extras = Math.min(w.maxExtraTargets, extras);
      }
      return ((w.dps || 0) + (w.addDpsPerTarget || 0) * extras) * mult;
    }
    if (rs.weapon === 'rocket_launcher') {
      const extra = VARIANT_EFFECTS[`rocket_launcher:${rs.weaponVariant}`]
        ?.extraProjectileStrengths || [];
      return (w.dps || 0) * (1 + extra.reduce((sum, value) => sum + value, 0)) * mult;
    }
    if (rs.weapon === 'chain_ray') {
      if (rs.chainMode === 'support') return 0;
      const links = rs.chainLinks || 0;
      return (w.dps || 0) * (1 + (w.linkDpsPct || 0) * links / 100) * mult;
    }
    return (w.dps || 0) * mult;
  }

  private updateDetailPanel(): void {
    const panel = this.detailPanelEl;
    panel.replaceChildren();
    if (!this.detailMode) return;
    const shown = this.resolveShown();
    if (!shown) {
      panel.hidden = true;
      return;
    }
    const title = document.createElement('div');
    title.className = 'dt-title';
    if (shown?.kind === 'missile') {
      const ms = shown.ms;
      const w = WEAPONS[ms.weapon as WeaponKey];
      const variant = (ms.variant || 'none') as ModuleVariant;
      title.textContent = `导弹 · ${moduleDisplayName(w?.label || ms.weapon, variant)}`;
      panel.appendChild(title);
      this.addDetailRow(panel, '生命', `${Math.ceil(ms.hp)}/${ms.max_hp}`);
      const missileSpeed = ms.speed ?? w.missileSpeed;
      const missileDamage = ms.damage ?? w.missileDamage;
      if (missileSpeed) this.addDetailRow(panel, '速度', `${missileSpeed.toFixed(1)} AU/s`);
      if (w.missileDamage) {
        const rng = w.blast ? `（范围 ${w.blast} AU）` : '';
        this.addDetailRow(panel, '爆炸伤害', `${Math.round(missileDamage || 0).toLocaleString()}${rng}`);
      }
      if (w.suppressionDamage) {
        const rng = w.suppressionBlast ? `（范围 ${w.suppressionBlast} AU）` : '';
        this.addDetailRow(panel, '压伤', `${w.suppressionDamage.toLocaleString()}${rng}`);
      }
      if ((ms.area_heal_total || 0) > 0) {
        const healRange = w.blast ? `（范围 ${w.blast} AU）` : '';
        this.addDetailRow(panel, '爆炸治疗', `${(ms.area_heal_total || 0).toLocaleString()}${healRange}`);
      }
      if (ms.weapon === 'delta_rocket') {
        this.addDetailRow(panel, '航段', (ms.delta_leg || 0) === 0 ? '第一航段' : '第二航段');
        if (ms.can_set_delta_waypoint) this.addDetailRow(panel, '追加航点', '可用（F2）');
        const deltaEffect = VARIANT_EFFECTS[`delta_rocket:${variant}`];
        if (deltaEffect?.projectileSpeedIncrPct) {
          this.addDetailRow(panel, '光物质', `弹丸速度 +${deltaEffect.projectileSpeedIncrPct}%`);
        } else if (deltaEffect?.deltaSpeedIncrPct) {
          this.addDetailRow(panel, '暗物质', `第一航点后速度 +${deltaEffect.deltaSpeedIncrPct}% · 伤害 +${deltaEffect.deltaDamageIncrPct}%`);
        }
      }
      if ((ms.shield_disable_ticks || 0) > 0) {
        this.addDetailRow(panel, '命中效果', `护盾失效 ${ms.shield_disable_ticks}s`);
      }
      panel.hidden = false;
      return;
    }
    const ship = shown?.kind === 'ship' ? shown.ship : this.myShip();
    if (ship && ship.droneType) {
      const dc = DRONE_MODULES[ship.droneType];
      title.textContent = `无人机 · ${dc?.label || ship.droneType}`;
      panel.appendChild(title);
      const w = WEAPONS[ship.weapon as WeaponKey];
      this.addDetailRow(panel, '生命', `${Math.ceil(ship.hp)}/${ship.maxHp}`);
      if (dc?.speed) this.addDetailRow(panel, '速度', `${dc.speed} AU/s`);
      this.addDetailRow(panel, '剩余寿命', `${ship.droneLifetime.toFixed(1)}s`);
      if (ship.droneType === 'laser_turret' && ship.droneSetup > 0) {
        this.addDetailRow(panel, '部署', `剩余 ${ship.droneSetup.toFixed(1)}s`);
      }
      if (w) {
        this.addDetailRow(panel, '武器', moduleDisplayName(w.label, ship.weaponVariant));
        this.addDetailRow(panel, 'DPS', `${this.shipDps(ship).toFixed(0)}`);
        this.addDetailRow(panel, '射程', `${w.range} AU`);
        if (w.minRange) this.addDetailRow(panel, '最小射程', `${w.minRange} AU`);
        this.addDetailRow(panel, '攻击间隔', `${w.interval}s`);
        if (dc?.missile) {
          const owner = ship.droneOwner ? this.ships.get(ship.droneOwner) : null;
          const droneIndex = owner?.droneModules.indexOf(ship.droneType) ?? -1;
          const droneVariant = droneIndex >= 0
            ? (owner?.droneModuleVariants[droneIndex] || 'none') : 'none';
          const droneEffect = VARIANT_EFFECTS[`${ship.droneType}:${droneVariant}`];
          if (droneVariant !== 'none') {
            const label = dc?.label || ship.droneType;
            this.addDetailRow(panel, '无人机变种', moduleDisplayName(label, droneVariant));
          }
          if (droneEffect?.rocketHpBoostPct) {
            this.addDetailRow(panel, '火箭生命加成', `+${droneEffect.rocketHpBoostPct}%`);
          }
          if (droneEffect?.shieldDisableSeconds) {
            this.addDetailRow(panel, '命中效果',
              `护盾失效 ${droneEffect.shieldDisableSeconds}s`);
          }
          this.addDetailRow(panel, '火箭速度', `${dc.missile.speed} AU/s`);
          const missileHp = dc.missile.hp * (1 + (droneEffect?.rocketHpBoostPct || 0) / 100);
          this.addDetailRow(panel, '火箭生命', `${missileHp}`);
          this.addDetailRow(panel, '爆炸伤害', `${dc.missile.damage.toLocaleString()}（范围 ${dc.missile.blast} AU）`);
        }
      }
      panel.hidden = false;
      return;
    }
    title.textContent = ship && ship.id !== this.myShipId ? `敌舰 ${ship.name}` : '战斗舰';
    panel.appendChild(title);
    if (ship && ship.alive) {
      const w = WEAPONS[ship.weapon as WeaponKey];
      this.addDetailRow(panel, '生命', `${Math.ceil(ship.hp)}/${ship.maxHp}`);
      if (ship.shieldType !== 'none') {
        let txt: string;
        if (ship.shieldDisabledTicks > 0) {
          txt = `失效 ${ship.shieldDisabledTicks.toFixed(1)}s`;
        } else if (ship.shieldType === 'alpha') {
          txt = ship.shieldPhase === 'active'
            ? '无敌'
            : ship.shieldPhase === 'cooling'
              ? `冷却 ${ship.shieldTimer.toFixed(1)}s`
              : '可用';
        } else if (ship.shieldType === 'motion') {
          const pct = SHIELDS.motion.motionPct || 15;
          txt = ship.shieldPhase === 'active' ? `移动中 · 吸收 ${pct}%` : '静止失效';
        } else {
          const strength = SHIELDS[ship.shieldType]?.strength || 0;
          txt = ship.shieldPhase === 'impulse' || ship.shieldPhase === 'active'
            ? `${Math.ceil(ship.shieldHp)}/${strength}`
            : ship.shieldPhase === 'cooling'
              ? `冷却 ${ship.shieldTimer.toFixed(1)}s`
              : '可用';
        }
        const shieldLabel = SHIELDS[ship.shieldType]?.label || ship.shieldType;
        this.addDetailRow(panel, '护盾',
                         `${moduleDisplayName(shieldLabel, ship.shieldVariant)} · ${txt}`);
        const shieldEffect = VARIANT_EFFECTS[`${ship.shieldType}:${ship.shieldVariant}`];
        if (shieldEffect?.equipHpBoostPct) {
          this.addDetailRow(panel, '护盾变种', `最大生命 +${shieldEffect.equipHpBoostPct}%（永久）`);
        } else if (shieldEffect?.enemyShieldAbsorptionPct !== undefined) {
          this.addDetailRow(panel, '护盾变种',
            `敌方护盾吸收 ${shieldEffect.enemyShieldAbsorptionPct}% · ${shieldEffect.auraDuration || 0}s`);
        }
        if (ship.shieldBypassPct > 0 && ship.shieldBypassTicks > 0) {
          this.addDetailRow(panel, '护盾穿透',
            `${ship.shieldBypassPct.toFixed(0)}% · ${ship.shieldBypassTicks.toFixed(1)}s`);
        }
      }
      this.addDetailRow(panel, '武器', moduleDisplayName(w.label, ship.weaponVariant));
      const laserActivation = this.laserActivation(ship);
      if (laserActivation) {
        const effect = ship.weaponVariant === 'dark'
          ? `伤害 ×${laserActivation.damageMultiplier || 1}`
          : `吸血 ${laserActivation.healRatePct || 0}%`;
        this.addDetailRow(panel, '激光效果', effect);
        this.addDetailRow(panel, '激活',
          `${this.weaponEffectStatus(ship)} · ${laserActivation.duration}s/${laserActivation.cooldown}s`);
      }
      if (ship.weapon === 'rocket_launcher') {
        const rocketEffect = VARIANT_EFFECTS[`rocket_launcher:${ship.weaponVariant}`];
        if (rocketEffect?.extraProjectileStrengths?.length) {
          const strengths = rocketEffect.extraProjectileStrengths.map((v) => `${Math.round(v * 100)}%`).join('、');
          this.addDetailRow(panel, '火箭变种', `额外 ${rocketEffect.extraProjectileStrengths.length} 发（${strengths}）`);
        } else if (rocketEffect?.explosionHealTotal) {
          this.addDetailRow(panel, '火箭变种', `爆炸治疗 ${rocketEffect.explosionHealTotal}（范围 ${w.blast} AU）`);
        }
      }
      const deltaIndex = ship.combatModules.indexOf('delta_rocket');
      if (deltaIndex >= 0) {
        const deltaVariant = ship.combatModuleVariants[deltaIndex] || 'none';
        const deltaEffect = VARIANT_EFFECTS[`delta_rocket:${deltaVariant}`];
        if (deltaEffect?.projectileSpeedIncrPct) {
          this.addDetailRow(panel, '德尔塔变种', `所有舰载导弹速度 +${deltaEffect.projectileSpeedIncrPct}%（永久）`);
        } else if (deltaEffect?.deltaSpeedIncrPct) {
          this.addDetailRow(panel, '德尔塔变种',
            `第一航点后速度 +${deltaEffect.deltaSpeedIncrPct}% · 伤害 +${deltaEffect.deltaDamageIncrPct}%`);
        }
      }
      if (ship.weapon === 'chain_ray') {
        const support = ship.chainMode === 'support';
        this.addDetailRow(panel, '模式', support ? '支援' : '攻击');
        if (support) {
          if (ship.chainLinkedTo) {
            const lt = this.ships.get(ship.chainLinkedTo);
            this.addDetailRow(panel, '支援目标', lt ? lt.name : ship.chainLinkedTo);
          }
          this.addDetailRow(panel, 'DPS', '—');
          this.addDetailRow(panel, '射程', `链接范围 ${w.linkRange} AU`);
          this.addDetailRow(panel, '攻击间隔', '—');
        } else {
          const links = ship.chainLinks || 0;
          const effRange = w.range + (w.linkRangePerLink || 0) * links;
          this.addDetailRow(panel, 'DPS', `${this.shipDps(ship).toFixed(0)}`);
          this.addDetailRow(panel, '射程', `${effRange} AU`);
          this.addDetailRow(panel, '攻击间隔', `${w.interval}s`);
        }
      } else {
        this.addDetailRow(panel, 'DPS', `${this.shipDps(ship).toFixed(0)}`);
        this.addDetailRow(panel, '射程', `${w.range} AU`);
        this.addDetailRow(panel, '攻击间隔', `${w.interval}s`);
      }
      if (ship.combatModules && ship.combatModules.length > 0) {
        const mods = ship.combatModules
          .map((k, i) => `${moduleDisplayName(
            COMBAT_MODULES[k]?.label || k,
            ship.combatModuleVariants[i] || 'none')}·${this.moduleStatusText(ship, k)}`)
          .join('，');
        this.addDetailRow(panel, '战斗模组', mods);
      }
      if (ship.droneModules && ship.droneModules.length > 0) {
        const drones = ship.droneModules
          .map((key, i) => moduleDisplayName(
            DRONE_MODULES[key]?.label || key,
            ship.droneModuleVariants[i] || 'none'))
          .join('，');
        this.addDetailRow(panel, '无人机模组', drones);
      }
    }
    panel.hidden = false;
  }

  private addDetailRow(panel: HTMLDivElement, key: string, value: string): void {
    const row = document.createElement('div');
    row.className = 'dt-row';
    const k = document.createElement('span');
    k.className = 'k';
    k.textContent = key;
    const v = document.createElement('span');
    v.textContent = value;
    row.appendChild(k);
    row.appendChild(v);
    panel.appendChild(row);
  }

  private drawModuleAuras(): void {
    const ctx = this.ctx;
    const scale = this.transform.scale;
    for (const rs of this.ships.values()) {
      if (!rs.alive) continue;
      const x = this.toScreenX(rs.cx);
      const y = this.toScreenY(rs.cy);
      const own = rs.id === this.myShipId;
      // amplifier: magenta circle over the effect range while active
      if (rs.amplifierTicks > 0) {
        const r = (COMBAT_MODULES.amplifier.range || 130) * scale;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(255,0,255,0.08)';
        ctx.fill();
        ctx.strokeStyle = 'rgba(255,0,255,0.45)';
        ctx.lineWidth = 1.2;
        ctx.stroke();
      }
      // barrier: blue circle + edge (own blue / enemy red) while active
      if (rs.barrierTicks > 0) {
        const r = (COMBAT_MODULES.barrier.range || 220) * scale;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(77,163,255,0.08)';
        ctx.fill();
        ctx.strokeStyle = own ? 'rgba(77,163,255,0.8)' : 'rgba(255,96,142,0.8)';
        ctx.lineWidth = 2;
        ctx.stroke();
      }
      // bond: link line between the owner and the dragged enemy
      if (rs.bondPhase === 'active' && rs.bondTargetId) {
        const tgt = this.ships.get(rs.bondTargetId);
        if (tgt && tgt.alive) {
          ctx.beginPath();
          ctx.setLineDash([5, 4]);
          ctx.moveTo(x, y);
          ctx.lineTo(this.toScreenX(tgt.cx), this.toScreenY(tgt.cy));
          ctx.strokeStyle = own ? '#80D8FB' : '#FF608E';
          ctx.lineWidth = 1.5;
          ctx.stroke();
          ctx.setLineDash([]);
        }
      }
      // suspend: translucent area circle while active
      if (rs.suspendTicks > 0) {
        const r = (COMBAT_MODULES.suspend.range || 240) * scale;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(150,160,255,0.06)';
        ctx.fill();
        ctx.strokeStyle = 'rgba(150,160,255,0.4)';
        ctx.lineWidth = 1.2;
        ctx.stroke();
      }
      // destiny / vengeance prep: red-tinted indicator sweeping from the top
      if (this.vengeanceIndicator) {
        let prepRange = 0;
        let total = 0;
        let elapsed = 0;
        if (rs.destinyPhase === 'prep') {
          prepRange = COMBAT_MODULES.destiny.range || 100;
          total = COMBAT_MODULES.destiny.prep || 3;
          elapsed = total - rs.destinyTicks;
        } else if (rs.vengeancePhase === 'prep') {
          prepRange = COMBAT_MODULES.vengeance.range || 300;
          total = COMBAT_MODULES.vengeance.prep || 10;
          elapsed = total - rs.vengeanceTicks;
        }
        if (prepRange > 0) {
          const progress = Math.max(0, Math.min(1, total > 0 ? elapsed / total : 0));
          const rad = prepRange * scale;
          // base: the whole indicator except the outermost r 0.98-1.0 ring
          const ringIn = rad * 0.98;
          ctx.save();
          ctx.beginPath();
          ctx.arc(x, y, ringIn, 0, Math.PI * 2);
          ctx.clip();
          ctx.drawImage(this.vengeanceIndicator, x - rad, y - rad, rad * 2, rad * 2);
          ctx.restore();
          // sweep: the r 0.98-1.0 ring fills clockwise from the top
          ctx.save();
          ctx.beginPath();
          ctx.arc(x, y, rad, 0, Math.PI * 2);
          ctx.arc(x, y, ringIn, 0, Math.PI * 2, true);
          ctx.clip();
          ctx.beginPath();
          ctx.moveTo(x, y);
          ctx.arc(x, y, rad, -Math.PI / 2, -Math.PI / 2 + progress * Math.PI * 2);
          ctx.closePath();
          ctx.clip();
          ctx.drawImage(this.vengeanceIndicator, x - rad, y - rad, rad * 2, rad * 2);
          ctx.restore();
        }
      }
    }
    // rocket aiming: show the range circle for the module being aimed
    if (this.rocketAiming) {
      const me = this.myShip();
      const cfg = COMBAT_MODULES[this.rocketAiming];
      if (me && me.alive && cfg && cfg.range) {
        const r = cfg.range * scale;
        ctx.beginPath();
        ctx.arc(this.toScreenX(me.cx), this.toScreenY(me.cy), r, 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(255,255,255,0.6)';
        ctx.setLineDash([6, 6]);
        ctx.lineWidth = 1.5;
        ctx.stroke();
        ctx.setLineDash([]);
      }
    }
  }

  private drawWaypoints(): void {
    const ctx = this.ctx;
    for (const rs of this.ships.values()) {
      if (!rs.alive) continue;
      const own = rs.id === this.myShipId;
      const points: Array<[number, number]> = [[rs.cx, rs.cy]];
      for (const p of rs.waypoints) points.push([p[0], p[1]]);
      if (points.length < 2) continue;
      ctx.beginPath();
      ctx.setLineDash([8, 8]);
      ctx.strokeStyle = own ? 'rgba(128,216,251,0.85)' : 'rgba(255,96,142,0.6)';
      ctx.lineWidth = own ? 1.5 : 1.2;
      ctx.moveTo(this.toScreenX(points[0][0]), this.toScreenY(points[0][1]));
      for (let i = 1; i < points.length; i++) {
        ctx.lineTo(this.toScreenX(points[i][0]), this.toScreenY(points[i][1]));
      }
      ctx.stroke();
      ctx.setLineDash([]);
      for (let i = 1; i < points.length; i++) {
        ctx.beginPath();
        ctx.arc(this.toScreenX(points[i][0]), this.toScreenY(points[i][1]), 3, 0, Math.PI * 2);
        ctx.fillStyle = own ? '#80D8FB' : 'rgba(255,96,142,0.8)';
        ctx.fill();
      }
    }

    // destination preview for own ship
    const me = this.myShip();
    if (!me || !me.alive) return;
    const target = this.selectMode === 'confirming' ? this.pickedBelt : (this.dragging ? this.dragBelt : null);
    if (!target) return;
    const x0 = this.toScreenX(me.cx);
    const y0 = this.toScreenY(me.cy);
    const x1 = this.toScreenX(target.x);
    const y1 = this.toScreenY(target.y);
    ctx.beginPath();
    ctx.setLineDash([8, 8]);
    ctx.strokeStyle = 'rgba(128,216,251,0.5)';
    ctx.lineWidth = 1.5;
    ctx.moveTo(x0, y0);
    ctx.lineTo(x1, y1);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.beginPath();
    ctx.arc(x1, y1, 6, 0, Math.PI * 2);
    ctx.strokeStyle = '#80D8FB';
    ctx.lineWidth = 2;
    ctx.stroke();
    const dist = Math.hypot(target.x - me.cx, target.y - me.cy);
    const eta = dist / SHIP.speed;
    const label = `预计 ${eta.toFixed(1)}s`;
    ctx.font = '12px sans-serif';
    const tw = ctx.measureText(label).width;
    const mx = (x0 + x1) / 2;
    const my = (y0 + y1) / 2;
    ctx.fillStyle = 'rgba(11,16,32,0.8)';
    ctx.fillRect(mx - tw / 2 - 5, my - 10, tw + 10, 18);
    ctx.fillStyle = '#9cc3ff';
    ctx.textAlign = 'center';
    ctx.fillText(label, mx, my + 3);
  }

  private drawPendingRoutes(): void {
    const ctx = this.ctx;
    for (const rs of this.ships.values()) {
      if (!rs.alive) continue;
      const own = rs.id === this.myShipId;
      let dest = rs.pendingDest;
      if (own && this.selectMode === 'confirming' && this.pickedBelt) {
        dest = [this.pickedBelt.x, this.pickedBelt.y];
      }
      if (!dest) continue;
      const color = own ? 'rgba(128,216,251,0.9)' : 'rgba(255,96,142,0.75)';
      const x0 = this.toScreenX(rs.cx);
      const y0 = this.toScreenY(rs.cy);
      const x1 = this.toScreenX(dest[0]);
      const y1 = this.toScreenY(dest[1]);
      // route line
      ctx.beginPath();
      ctx.setLineDash([8, 8]);
      ctx.strokeStyle = color;
      ctx.lineWidth = own ? 1.8 : 1.3;
      ctx.moveTo(x0, y0);
      ctx.lineTo(x1, y1);
      ctx.stroke();
      ctx.setLineDash([]);
      // ETA at the middle of the route
      const dist = Math.hypot(dest[0] - rs.cx, dest[1] - rs.cy);
      const eta = dist / SHIP.speed;
      const mx = (x0 + x1) / 2;
      const my = (y0 + y1) / 2;
      const label = `预计 ${eta.toFixed(1)}s`;
      ctx.font = '12px sans-serif';
      const tw = ctx.measureText(label).width;
      ctx.fillStyle = 'rgba(11,16,32,0.8)';
      ctx.fillRect(mx - tw / 2 - 5, my - 10, tw + 10, 18);
      ctx.fillStyle = own ? '#9cc3ff' : '#ffb3b5';
      ctx.textAlign = 'center';
      ctx.fillText(label, mx, my + 3);
      // rotation direction arc
      const targetAngle = Math.atan2(dest[1] - rs.cy, dest[0] - rs.cx);
      let diff = targetAngle - rs.heading;
      while (diff > Math.PI) diff -= 2 * Math.PI;
      while (diff < -Math.PI) diff += 2 * Math.PI;
      if (Math.abs(diff) > 0.02) {
        const R = SPRITE_W_PX / 2 + 10;
        ctx.beginPath();
        ctx.arc(x0, y0, R, rs.heading, rs.heading + diff, diff < 0);
        ctx.strokeStyle = color;
        ctx.lineWidth = 2;
        ctx.stroke();
      }
    }
  }

  private drawTeleportRoutes(): void {
    const ctx = this.ctx;
    for (const rs of this.ships.values()) {
      const prepT = rs.teleportPhase === 'prep' ? rs.teleportTarget : null;
      const prepL = rs.leapPhase === 'prep' ? rs.leapTarget : null;
      const tgt = prepT || prepL;
      if (!rs.alive || !tgt) continue;
      const own = rs.id === this.myShipId;
      const color = rs.cerberusType ? '#FEAFCD' : own ? '#80D8FB' : '#FF608E';
      const x0 = this.toScreenX(rs.cx);
      const y0 = this.toScreenY(rs.cy);
      const tx = this.toScreenX(tgt[0]);
      const ty = this.toScreenY(tgt[1]);
      ctx.beginPath();
      ctx.setLineDash([8, 8]);
      ctx.strokeStyle = own ? 'rgba(128,216,251,0.85)'
        : rs.cerberusType ? 'rgba(254,175,205,0.7)'
        : 'rgba(255,96,142,0.6)';
      ctx.lineWidth = own ? 1.5 : 1.2;
      ctx.moveTo(x0, y0);
      ctx.lineTo(tx, ty);
      ctx.stroke();
      ctx.setLineDash([]);
      // landing marker at the teleport destination
      ctx.beginPath();
      ctx.arc(tx, ty, 6, 0, Math.PI * 2);
      ctx.strokeStyle = color;
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(tx, ty, 2, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
    }
  }

  private drawBeams(): void {
    const now = performance.now();
    const ctx = this.ctx;
    this.beams = this.beams.filter((b) => now - b.t0 < b.dur * 1000);
    for (const b of this.beams) {
      const alpha = 1 - (now - b.t0) / (b.dur * 1000);
      const x1 = this.toScreenX(b.x1);
      const y1 = this.toScreenY(b.y1);
      const x2 = this.toScreenX(b.x2);
      const y2 = this.toScreenY(b.y2);
      const dx = x2 - x1;
      const dy = y2 - y1;
      const length = Math.hypot(dx, dy) || 1;
      const offset = b.offsetPx || 0;
      const ox = -dy / length * offset;
      const oy = dx / length * offset;
      ctx.beginPath();
      ctx.moveTo(x1 + ox, y1 + oy);
      ctx.lineTo(x2 + ox, y2 + oy);
      ctx.strokeStyle = b.color;
      ctx.globalAlpha = alpha * 0.85;
      ctx.lineWidth = (b.weapon === 'laser' || b.weapon === 'chain_ray') ? 2.5 : b.weapon === 'pulse' ? 3 : 1.5;
      ctx.stroke();
      ctx.globalAlpha = 1;
    }
  }

  private drawShips(): void {
    const ctx = this.ctx;
    const scale = this.transform.scale;
    const selectedId = this.inspected?.kind === 'ship' ? this.inspected.id : null;
    for (const rs of this.ships.values()) {
      if (!rs.alive) continue;
      const x = this.toScreenX(rs.cx);
      const y = this.toScreenY(rs.cy);
      const own = rs.id === this.myShipId;
      const isDrone = !!rs.droneType;
      let sprite = rs.cerberusType
        ? (this.cerberusSprites[rs.cerberusType] || null)
        : (own ? this.spriteBlue : this.spriteRed);
      if (isDrone) {
        const sk = rs.droneType === 'repair' ? 'repair'
          : rs.droneType === 'decoy' ? 'decoy'
          : rs.droneType === 'laser_turret' ? 'turret'
          : rs.droneType === 'cerb_drone' ? 'cerb' : 'alpha';
        const tone = rs.droneType === 'cerb_drone' ? 'cerb'
          : (rs.droneOwner === this.myShipId ? 'blue' : 'red');
        sprite = this.droneSprites[`${sk}-${tone}`] || null;
      }
      let topOffset: number;

      if (sprite) {
        let dw = SPRITE_W_PX;
        let dh = SPRITE_H_PX;
        if (rs.cerberusType || isDrone) {
          // keep the sprite's natural aspect ratio (no stretching)
          const ar = sprite.width / sprite.height;
          const mw = isDrone ? 34 : SPRITE_W_PX;
          const mh = isDrone ? 34 : SPRITE_H_PX;
          if (ar * mh > mw) {
            dw = mw;
            dh = mw / ar;
          } else {
            dh = mh;
            dw = mh * ar;
          }
        }
        ctx.save();
        ctx.translate(x, y);
        ctx.rotate(Math.PI / 2 - rs.heading + SPRITE_TILT_RAD); // sprite nose points up
        ctx.drawImage(sprite, -dw / 2, -dh / 2, dw, dh);
        if (rs.id === selectedId) {
          // selected ship: gold hull highlight
          ctx.strokeStyle = 'rgba(255,215,0,0.25)';
          ctx.lineWidth = 5;
          ctx.beginPath();
          ctx.roundRect(-dw / 2, -dh / 2, dw, dh, 7);
          ctx.stroke();
          ctx.strokeStyle = 'rgba(255,215,0,0.95)';
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.roundRect(-dw / 2, -dh / 2, dw, dh, 7);
          ctx.stroke();
        }
        ctx.restore();
        topOffset = dh / 2;
      } else {
        const r = 14;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fillStyle = rs.color;
        ctx.fill();
        ctx.strokeStyle = own ? '#ffffff' : 'rgba(0,0,0,0.55)';
        ctx.lineWidth = own ? 2 : 1;
        ctx.stroke();
        if (rs.id === selectedId) {
          ctx.beginPath();
          ctx.arc(x, y, r + 3, 0, Math.PI * 2);
          ctx.strokeStyle = 'rgba(255,215,0,0.9)';
          ctx.lineWidth = 2;
          ctx.stroke();
        }
        topOffset = r;
      }

      // center dot (battleships only)
      if (!isDrone) {
        ctx.beginPath();
        ctx.arc(x, y, 2, 0, Math.PI * 2);
        ctx.fillStyle = '#000000';
        ctx.fill();
        ctx.strokeStyle = 'rgba(0,0,0,0.5)';
        ctx.lineWidth = 1;
        ctx.stroke();
      }

      // shield visual while active
      if (rs.shieldDisabledTicks <= 0
          && (rs.shieldPhase === 'active' || rs.shieldPhase === 'impulse')) {
        if (rs.shieldType === 'omega') {
          // omega shield: deep blue circle wrapping the ship
          const r = 40;
          ctx.beginPath();
          ctx.arc(x, y, r, 0, Math.PI * 2);
          ctx.fillStyle = 'rgba(11,42,110,0.30)';
          ctx.fill();
          ctx.strokeStyle = 'rgba(24,80,190,0.35)';
          ctx.lineWidth = 8;
          ctx.beginPath();
          ctx.arc(x, y, r, 0, Math.PI * 2);
          ctx.stroke();
          ctx.strokeStyle = 'rgba(32,96,220,0.95)';
          ctx.lineWidth = 3.5;
          ctx.beginPath();
          ctx.arc(x, y, r, 0, Math.PI * 2);
          ctx.stroke();
        } else if (rs.shieldType === 'motion') {
          // motion shield: deep-blue arcs hugging the hull sides + forward arrows
          ctx.save();
          ctx.translate(x, y);
          ctx.rotate(Math.PI / 2 - rs.heading + SPRITE_TILT_RAD);
          ctx.strokeStyle = 'rgba(20,70,180,0.95)';
          ctx.lineWidth = 4;
          ctx.lineCap = 'round';
          ctx.shadowColor = 'rgba(30,90,210,0.8)';
          ctx.shadowBlur = 6;
          ctx.beginPath();
          ctx.ellipse(0, 0, 16, 30, 0, -Math.PI / 2, Math.PI / 2);
          ctx.stroke();
          ctx.beginPath();
          ctx.ellipse(0, 0, 16, 30, 0, Math.PI / 2, Math.PI * 1.5);
          ctx.stroke();
          ctx.shadowBlur = 0;
          ctx.fillStyle = 'rgba(128,224,255,0.95)';
          for (const off of [-8, 8]) {
            ctx.beginPath();
            ctx.moveTo(off - 4, -12);
            ctx.lineTo(off + 4, -12);
            ctx.lineTo(off, -20);
            ctx.closePath();
            ctx.fill();
          }
          ctx.restore();
        } else if (rs.shieldType === 'ally') {
        // ally shield carrier: hollow frame in the ship's display color
        const fw = SPRITE_W_PX + 8;
        const fh = SPRITE_H_PX + 8;
        ctx.strokeStyle = own ? '#80D8FB' : '#FF608E';
        ctx.lineWidth = 2;
        ctx.strokeRect(x - fw / 2, y - fh / 2, fw, fh);
      } else if (rs.shieldDisabledTicks <= 0 && this.shieldSprite && rs.shieldType !== 'blast') {
          const sd = 76;
          ctx.save();
          ctx.globalAlpha = 0.9;
          ctx.drawImage(this.shieldSprite, x - sd / 2, y - sd / 2, sd, sd);
          ctx.restore();
          // regen shield: two very bright thick arcs on both sides, fading with shield amount
          if (rs.shieldType === 'regen') {
            const strength = SHIELDS.regen.strength || 11000;
            const ratio = Math.max(0, Math.min(1, rs.shieldHp / strength));
            ctx.strokeStyle = `rgba(255,255,255,${(0.95 * ratio).toFixed(3)})`;
            ctx.lineWidth = 7;
            ctx.lineCap = 'round';
            ctx.shadowColor = `rgba(160,235,255,${(0.9 * ratio).toFixed(3)})`;
            ctx.shadowBlur = 12;
            for (const a0 of [0, Math.PI]) {
              ctx.beginPath();
              ctx.arc(x, y, 36, a0 - Math.PI * 0.22, a0 + Math.PI * 0.22);
              ctx.stroke();
            }
            ctx.shadowBlur = 0;
            ctx.lineCap = 'butt';
          }
          // impulse shield: two blue arcs jumping to random positions
          if (rs.shieldType === 'impulse') {
            const tq = Math.floor(this.serverT / 0.4);
            const a1 = ((tq * 137.508) % 360) * Math.PI / 180;
            const a2 = ((tq * 97.3) % 360) * Math.PI / 180;
            ctx.strokeStyle = '#80D8FB';
            ctx.lineWidth = 3;
            ctx.lineCap = 'round';
            for (const a0 of [a1, a2]) {
              ctx.beginPath();
              ctx.arc(x, y, 36, a0, a0 + Math.PI * 0.55);
              ctx.stroke();
            }
            ctx.lineCap = 'butt';
          }
        }
      }

      // amplifier: purple aura ring while active
      if (rs.amplifierTicks > 0) {
        ctx.beginPath();
        ctx.arc(x, y, 34, 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(190,120,255,0.7)';
        ctx.lineWidth = 3;
        ctx.stroke();
      }
      // barrier: blue force-field ring while active
      if (rs.barrierTicks > 0) {
        ctx.beginPath();
        ctx.arc(x, y, 40, 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(80,180,255,0.75)';
        ctx.lineWidth = 2.5;
        ctx.stroke();
      }

      // EMP: two screen-fixed red arcs, blinking (fade in/out), not ship-rotated
      if (rs.empTicks > 0) {
        const blink = 0.3 + 0.5 * Math.abs(Math.sin(this.serverT * 4));
        ctx.strokeStyle = `rgba(255,80,100,${blink.toFixed(3)})`;
        ctx.lineWidth = 4;
        ctx.lineCap = 'round';
        ctx.beginPath();
        ctx.arc(x, y, 34, Math.PI * 0.55, Math.PI * 1.45);
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(x, y, 34, -Math.PI * 0.45, Math.PI * 0.45);
        ctx.stroke();
        ctx.lineCap = 'butt';
      }
      // Fortify: orange glow ring while active
      if (rs.fortifyTicks > 0) {
        ctx.beginPath();
        ctx.arc(x, y, 30, 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(255,170,60,0.85)';
        ctx.lineWidth = 3;
        ctx.stroke();
      }

      // HP bar (fixed pixel size)
      const bw = 40;
      const bh = 4;
      const bx = x - bw / 2;
      const by = y - topOffset - 12;
      const ratio = Math.max(0, Math.min(1, rs.hp / rs.maxHp));
      ctx.fillStyle = 'rgba(0,0,0,0.6)';
      ctx.fillRect(bx, by, bw, bh);
      ctx.fillStyle = ratio > 0.5 ? '#3e9b4f' : ratio > 0.25 ? '#f5a524' : '#FF608E';
      ctx.fillRect(bx, by, bw * ratio, bh);
      // shield bar above the HP bar (only while the shield is up)
      const shieldRatio = this.shieldStatusText(rs, own).ratio;
      if (shieldRatio > 0) {
        const sbh = 3;
        const sby = by - sbh - 2;
        ctx.fillStyle = 'rgba(0,0,0,0.6)';
        ctx.fillRect(bx, sby, bw, sbh);
        ctx.fillStyle = '#4da3ff';
        ctx.fillRect(bx, sby, bw * shieldRatio, sbh);
      }
    }
  }

  private drawSelectedTarget(): void {
    if (this.inspected?.kind !== 'ship') return;
    const sel = this.ships.get(this.inspected.id);
    if (!sel || !sel.alive || !sel.targets || sel.targets.length === 0) return;
    const ctx = this.ctx;
    const x0 = this.toScreenX(sel.cx);
    const y0 = this.toScreenY(sel.cy);
    for (const tid of sel.targets) {
      let tx: number | null = null;
      let ty: number | null = null;
      if (tid.startsWith('m')) {
        const ms = this.missiles.find((m) => `m${m.id}` === tid);
        if (ms) { tx = ms.x; ty = ms.y; }
      } else {
        const tgt = this.ships.get(tid);
        if (tgt && tgt.alive) { tx = tgt.cx; ty = tgt.cy; }
      }
      if (tx === null || ty === null) continue;
      const x1 = this.toScreenX(tx);
      const y1 = this.toScreenY(ty);
      ctx.beginPath();
      ctx.setLineDash([6, 5]);
      ctx.strokeStyle = 'rgba(255,215,0,0.8)';
      ctx.lineWidth = 1.5;
      ctx.moveTo(x0, y0);
      ctx.lineTo(x1, y1);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.arc(x1, y1, 5, 0, Math.PI * 2);
      ctx.strokeStyle = 'rgba(255,215,0,0.95)';
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
  }

  private drawChainLinks(): void {
    const ctx = this.ctx;
    for (const rs of this.ships.values()) {
      if (!rs.alive || rs.weapon !== 'chain_ray' || rs.chainMode !== 'support' || !rs.chainLinkedTo) continue;
      const tgt = this.ships.get(rs.chainLinkedTo);
      if (!tgt || !tgt.alive) continue;
      ctx.beginPath();
      ctx.setLineDash([5, 4]);
      ctx.strokeStyle = 'rgba(128,216,251,0.75)';
      ctx.lineWidth = 1.5;
      ctx.moveTo(this.toScreenX(rs.cx), this.toScreenY(rs.cy));
      ctx.lineTo(this.toScreenX(tgt.cx), this.toScreenY(tgt.cy));
      ctx.stroke();
      ctx.setLineDash([]);
    }
  }

  private drawShipWarnings(): void {
    if (!this.circle) return;
    const ctx = this.ctx;
    const blinkOn = (this.serverT % 1.0) < 0.5;
    for (const rs of this.ships.values()) {
      if (!rs.alive) continue;
      const dist = Math.hypot(rs.cx - this.circle.x, rs.cy - this.circle.y);
      if (dist <= this.circle.next_radius) continue;
      const x = this.toScreenX(rs.cx);
      const y = this.toScreenY(rs.cy);
      ctx.fillStyle = blinkOn ? 'rgba(229,72,77,0.35)' : 'rgba(229,72,77,0.08)';
      ctx.fillRect(x - 26, y - 42, 52, 84);
    }
  }

  private drawMissiles(): void {
    const ctx = this.ctx;
    for (const ms of this.missiles) {
      const own = ms.from === this.myShipId;
      const cerb = !!this.ships.get(ms.from)?.cerberusType;
      const isDart = ms.weapon === 'dart_launcher' || ms.weapon === 'storm_darts';
      const sprite = isDart
        ? (cerb ? this.dartCerb : own ? this.dartBlue : this.dartRed)
        : ms.weapon === 'delta_rocket'
          ? (own ? this.deltaBlue : this.deltaRed)
          : ms.weapon === 'omega_rocket'
            ? (own ? this.omegaBlue : this.omegaRed)
            : ms.weapon === 'remote_bomb'
              ? (own ? this.bombBlue : this.bombRed)
              : (cerb ? this.rocketCerb : own ? this.rocketBlue : this.rocketRed);
      const x = this.toScreenX(ms.x);
      const y = this.toScreenY(ms.y);
      const dx = this.toScreenX(ms.dest_x);
      const dy = this.toScreenY(ms.dest_y);
      // straight-line path (not homing)
      ctx.beginPath();
      ctx.setLineDash([3, 5]);
      ctx.strokeStyle = cerb ? 'rgba(254,175,205,0.4)' : own ? 'rgba(128,216,251,0.35)' : 'rgba(255,96,142,0.35)';
      ctx.lineWidth = 1;
      ctx.moveTo(x, y);
      ctx.lineTo(dx, dy);
      ctx.stroke();
      ctx.setLineDash([]);
      let finalX = dx;
      let finalY = dy;
      if (ms.additional_waypoint) {
        finalX = this.toScreenX(ms.additional_waypoint[0]);
        finalY = this.toScreenY(ms.additional_waypoint[1]);
        ctx.beginPath();
        ctx.setLineDash([7, 5]);
        ctx.strokeStyle = own ? 'rgba(128,216,251,0.65)' : 'rgba(255,96,142,0.5)';
        ctx.lineWidth = 1.2;
        ctx.moveTo(dx, dy);
        ctx.lineTo(finalX, finalY);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.beginPath();
        ctx.arc(finalX, finalY, 5, 0, Math.PI * 2);
        ctx.strokeStyle = own ? '#80D8FB' : '#FF608E';
        ctx.lineWidth = 1.5;
        ctx.stroke();
      }
      const wdef = WEAPONS[ms.weapon as WeaponKey];
      const selMs = this.inspected?.kind === 'missile' && this.inspected.id === ms.id;
      if (this.altHeld || selMs) {
      // blast range around the missile destination
      if (wdef.blast) {
        const br = wdef.blast * this.transform.scale;
        ctx.beginPath();
        ctx.arc(finalX, finalY, br, 0, Math.PI * 2);
        ctx.fillStyle = own ? 'rgba(255,90,90,0.10)' : 'rgba(255,90,90,0.05)';
        ctx.fill();
        ctx.strokeStyle = own ? 'rgba(255,90,90,0.4)' : 'rgba(255,90,90,0.22)';
        ctx.setLineDash([6, 6]);
        ctx.lineWidth = 1;
        ctx.stroke();
        ctx.setLineDash([]);
      }
      // suppression range around the missile current position
      if (wdef.suppressionBlast) {
        const sr = wdef.suppressionBlast * this.transform.scale;
        ctx.beginPath();
        ctx.arc(x, y, sr, 0, Math.PI * 2);
        ctx.fillStyle = own ? 'rgba(255,120,120,0.16)' : 'rgba(255,120,120,0.08)';
        ctx.fill();
        ctx.strokeStyle = own ? 'rgba(255,120,120,0.5)' : 'rgba(255,120,120,0.28)';
        ctx.lineWidth = 1;
        ctx.stroke();
      }
      }
      if (sprite) {
        const heading = Math.atan2(ms.dest_y - ms.y, ms.dest_x - ms.x);
        const dh = 28; // at least half the battleship height (56px)
        const dw = dh * (sprite.width / sprite.height);
        ctx.save();
        ctx.translate(x, y);
        ctx.rotate(Math.PI / 2 - heading);
        ctx.drawImage(sprite, -dw / 2, -dh / 2, dw, dh);
        ctx.restore();
      } else {
        ctx.beginPath();
        ctx.arc(x, y, 4, 0, Math.PI * 2);
        ctx.fillStyle = own ? '#80D8FB' : '#FF608E';
        ctx.fill();
      }
      // HP bar above the missile
      const bw = 20;
      const bh = 3;
      const bx = x - bw / 2;
      const by = y - 16;
      const ratio = ms.max_hp > 0 ? Math.max(0, Math.min(1, ms.hp / ms.max_hp)) : 0;
      ctx.fillStyle = 'rgba(0,0,0,0.6)';
      ctx.fillRect(bx, by, bw, bh);
      ctx.fillStyle = ratio > 0.5 ? '#3e9b4f' : ratio > 0.25 ? '#f5a524' : '#FF608E';
      ctx.fillRect(bx, by, bw * ratio, bh);
    }
  }

  private drawExplosions(): void {
    const now = performance.now();
    this.explosions = this.explosions.filter((e) => now - e.t0 < 350);
    const ctx = this.ctx;
    for (const e of this.explosions) {
      const p = (now - e.t0) / 350;
      ctx.beginPath();
      ctx.arc(this.toScreenX(e.x), this.toScreenY(e.y), 6 + 36 * p, 0, Math.PI * 2);
      ctx.strokeStyle = `rgba(255,130,60,${(1 - p) * 0.9})`;
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(this.toScreenX(e.x), this.toScreenY(e.y), 2 + 14 * p, 0, Math.PI * 2);
      ctx.fillStyle = `rgba(255,200,120,${(1 - p) * 0.8})`;
      ctx.fill();
    }
  }

  private drawPulses(): void {
    const now = performance.now();
    this.pulses = this.pulses.filter((p) => now - p.t0 < 600);
    const ctx = this.ctx;
    for (const p of this.pulses) {
      const k = (now - p.t0) / 600;
      const r = Math.max(2, p.range * this.transform.scale * k);
      const x = this.toScreenX(p.x);
      const y = this.toScreenY(p.y);
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.strokeStyle = p.color;
      ctx.globalAlpha = (1 - k) * 0.9;
      ctx.lineWidth = 3;
      ctx.stroke();
      ctx.globalAlpha = 1;
      ctx.beginPath();
      ctx.arc(x, y, r * 0.92, 0, Math.PI * 2);
      ctx.fillStyle = p.color;
      ctx.globalAlpha = (1 - k) * 0.12;
      ctx.fill();
      ctx.globalAlpha = 1;
    }
  }
}
