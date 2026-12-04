// Values from userxinos.github.io/HadesSpace wiki data (Blue Star / BS numbers).
export const SHIP = {
  hp: 10000,          // battleship lv7
  speed: 20,          // AU/s
  accelPerTick: 40,   // SpeedIncrPerTick
  accel: 800,         // AU/s^2 (40 per 0.05s tick)
  radius: 50,         // AU
};

export type WeaponKey = 'battery' | 'mass_battery' | 'laser' | 'barrage' | 'dual_laser' | 'pulse' | 'dart_launcher' | 'rocket_launcher' | 'chain_ray' | 'sentinel_battery' | 'guardian_battery' | 'colossus_laser' | 'interceptor_mbattery' | 'bomber_launcher' | 'phoenix_dual_laser' | 'storm_darts' | 'delta_rocket' | 'omega_rocket' | 'remote_bomb' | 'drone_chain_ray' | 'drone_battery_squad' | 'drone_battery_delta' | 'drone_battery_cerb' | 'drone_laser' | 'drone_rocket';

export const WEAPONS: Record<WeaponKey, {
  label: string;
  dps?: number;
  range: number;
  interval: number;
  maxTargets: number;
  switchSeconds?: number;
  ramp?: Array<[number, number]>;
  blast?: number;
  suppressionBlast?: number;
  minRange?: number;
  addDpsPerTarget?: number;
  maxExtraTargets?: number;
  missileSpeed?: number;
  missileDamage?: number;
  suppressionDamage?: number;
  linkRange?: number;
  linkDpsPct?: number;
  linkRangePerLink?: number;
  maxLinks?: number;
  hidden?: boolean;
}> = {
  battery: {
    label: '火炮',
    dps: 704,
    range: 120,
    interval: 0.5,
    maxTargets: 1,
    switchSeconds: 2,
  },
  mass_battery: {
    label: '大型火炮',
    dps: 564,
    range: 120,
    interval: 0.5,
    maxTargets: 3,
  },
  laser: {
    label: '激光',
    range: 120,
    interval: 0.2,
    maxTargets: 1,
    ramp: [[0, 158], [3, 356], [6, 2000]],
  },
  barrage: {
    label: '密集弹幕',
    dps: 564,
    range: 120,
    interval: 0.5,
    maxTargets: 1,
    addDpsPerTarget: 676,
    maxExtraTargets: 2,
  },
  dual_laser: {
    label: '双重激光',
    range: 120,
    interval: 0.2,
    maxTargets: 2,
    ramp: [[0, 566], [3, 840], [6, 2264]],
  },
  pulse: {
    label: '脉冲',
    dps: 1500,
    range: 120,
    interval: 12,
    maxTargets: 1,
  },
  dart_launcher: {
    label: '达特发射器',
    dps: 1800,
    range: 234,
    interval: 10,
    maxTargets: 1,
    blast: 60,
    missileSpeed: 25,
    missileDamage: 18000,
  },
  rocket_launcher: {
    label: '火箭发射器',
    dps: 1641.7,
    range: 312,
    interval: 6,
    maxTargets: 1,
    blast: 120,
    suppressionBlast: 80,
    minRange: 156,
    missileSpeed: 25,
    missileDamage: 9850,
    suppressionDamage: 2500,
  },
  chain_ray: {
    label: '链式射线',
    dps: 630,
    range: 160,
    interval: 0.2,
    maxTargets: 1,
    switchSeconds: 3,
    linkRange: 360,
    linkDpsPct: 20,
    linkRangePerLink: 32,
    maxLinks: 2,
  },
  sentinel_battery: {
    label: '哨兵火炮', hidden: true,
    dps: 200, range: 120, interval: 0.5, maxTargets: 1,
  },
  guardian_battery: {
    label: '守卫火炮', hidden: true,
    dps: 50, range: 120, interval: 0.5, maxTargets: 1,
  },
  colossus_laser: {
    label: '巨像激光', hidden: true,
    range: 120, interval: 0.2, maxTargets: 1,
    ramp: [[0, 60], [3, 150], [6, 500]],
  },
  interceptor_mbattery: {
    label: '拦截者多管', hidden: true,
    dps: 90, range: 120, interval: 0.5, maxTargets: 4,
  },
  bomber_launcher: {
    label: '轰炸火箭', hidden: true,
    dps: 83.3, range: 400, interval: 24, maxTargets: 1,
    missileSpeed: 25, missileDamage: 2000, blast: 120,
    suppressionBlast: 60, suppressionDamage: 500,
  },
  phoenix_dual_laser: {
    label: '凤凰双联激光', hidden: true,
    range: 120, interval: 0.2, maxTargets: 2,
    ramp: [[0, 120], [3, 300], [6, 450]],
  },
  storm_darts: {
    label: '风暴飞镖', hidden: true,
    dps: 3840, range: 200, interval: 5, maxTargets: 16,
    missileSpeed: 25, missileDamage: 1200, blast: 100,
  },
  delta_rocket: {
    label: '德尔塔火箭', hidden: true,
    range: 2000, interval: 60, maxTargets: 1,
    missileSpeed: 35, missileDamage: 10000, blast: 90,
  },
  omega_rocket: {
    label: '奥米加火箭', hidden: true,
    range: 1000, interval: 60, maxTargets: 1,
    missileSpeed: 15, missileDamage: 22000, blast: 120,
    suppressionBlast: 60, suppressionDamage: 6000,
  },
  remote_bomb: {
    label: '远程炸弹', hidden: true,
    range: 0, interval: 60, maxTargets: 1,
    missileSpeed: 0, missileDamage: 34000, blast: 120,
    suppressionBlast: 80, suppressionDamage: 7500,
  },
  drone_chain_ray: { label: '链式射线（无人机）', dps: 800, range: 160, interval: 0.2, maxTargets: 1, hidden: true },
  drone_battery_squad: { label: '无人机炮', dps: 206, range: 120, interval: 0.5, maxTargets: 1, hidden: true },
  drone_battery_delta: { label: '无人机炮', dps: 400, range: 120, interval: 0.5, maxTargets: 1, hidden: true },
  drone_battery_cerb: { label: '冥犬无人机炮', dps: 1500, range: 120, interval: 0.5, maxTargets: 1, hidden: true },
  drone_laser: { label: '激光炮塔', range: 120, interval: 0.2, maxTargets: 3, ramp: [[0, 200], [5, 1512], [10, 2400]], hidden: true },
  drone_rocket: { label: '无人机火箭', range: 600, interval: 12, maxTargets: 1, minRange: 140, hidden: true, missileDamage: 5100, missileSpeed: 100, blast: 100 },
};

export const CERBERUS_TYPES: Record<string, { label: string; sprite: string }> = {
  sentinel: { label: '哨兵', sprite: 'img/cerberus/Sentinel.png' },
  guardian: { label: '守卫', sprite: 'img/cerberus/Guardian.png' },
  colossus: { label: '巨型舰', sprite: 'img/cerberus/Colossus.png' },
  interceptor: { label: '拦截者', sprite: 'img/cerberus/Interceptor.png' },
  bomber: { label: '轰炸舰', sprite: 'img/cerberus/Bomber.png' },
  phoenix: { label: '凤凰舰', sprite: 'img/cerberus/Phoenix.png' },
  storm: { label: '风暴舰', sprite: 'img/cerberus/Storm.png' },
};
export const CERBERUS_COLOR = '#FEAFCD';

export const WEAPON_KEYS = Object.keys(WEAPONS) as WeaponKey[];

// 模组变种：基础模组 + 独立变种效果（基础效果与变种附加效果叠加）。
export type ModuleVariant = 'none' | 'light' | 'dark';
export interface LoadoutOption {
  key: string;
  label: string;
  icon: string;
  variant: ModuleVariant;
}
// 当前开放变种的基础模组；后续光/暗变种模组在此登记。
export const MODULE_VARIANTS: Record<string, readonly ('light' | 'dark')[]> = {
  laser: ['light', 'dark'],
  rocket_launcher: ['light', 'dark'],
  omega: ['light', 'dark'],
  fortify: ['light', 'dark'],
  delta_rocket: ['light', 'dark'],
  rocket: ['light', 'dark'],
  cerb_drone: ['light', 'dark'],
};
export interface VariantActivation {
  duration: number;
  cooldown: number;
  damageMultiplier?: number;
  healRatePct?: number;
}

export interface VariantEffect {
  statAdd?: Record<string, number>;
  auras?: string[];
  activation?: VariantActivation;
  extraProjectileStrengths?: number[];
  explosionHealTotal?: number;
  enemyShieldAbsorptionPct?: number;
  auraDuration?: number;
  equipHpBoostPct?: number;
  deltaSpeedIncrPct?: number;
  deltaDamageIncrPct?: number;
  projectileSpeedIncrPct?: number;
  rocketHpBoostPct?: number;
  shieldDisableSeconds?: number;
}

// 基础效果与变种附加效果叠加。键格式为“基础模组 key:变种”。
export const VARIANT_EFFECTS: Record<string, VariantEffect> = {
  'laser:light': {
    activation: { duration: 40, cooldown: 60, healRatePct: 200 },
  },
  'laser:dark': {
    activation: { duration: 32, cooldown: 60, damageMultiplier: 3 },
  },
  'rocket_launcher:light': {
    explosionHealTotal: 2000,
  },
  'rocket_launcher:dark': {
    extraProjectileStrengths: [1, 1],
  },
  'omega:light': {
    equipHpBoostPct: 150,
  },
  'omega:dark': {
    enemyShieldAbsorptionPct: 25,
    auraDuration: 4.5,
  },
  'delta_rocket:light': {
    projectileSpeedIncrPct: 200,
  },
  'delta_rocket:dark': {
    deltaSpeedIncrPct: 700,
    deltaDamageIncrPct: 450,
  },
  'rocket:light': {
    rocketHpBoostPct: 200,
  },
  'rocket:dark': {
    shieldDisableSeconds: 25,
  },
};
export function moduleDisplayName(label: string, variant: ModuleVariant): string {
  if (variant === 'light') return `光物质·${label}`;
  if (variant === 'dark') return `暗物质·${label}`;
  return label;
}
export function variantSwatchColor(variant: ModuleVariant, inGame = false): string {
  if (variant === 'light') return '#ffffff';
  if (variant === 'dark') return inGame ? '#5f6672' : '#000000';
  return '';
}

export const COLORS = [
  '#e5484d', '#3e9b4f', '#3b82f6', '#f5a524',
  '#a855f7', '#14b8a6', '#f97316', '#ec4899',
];

export const SHIELDS: Record<string, { label: string; range?: number; strength?: number; motionPct?: number }> = {
  none: { label: '无护盾' },
  alpha: { label: '阿尔法护盾' },
  impulse: { label: '脉冲护盾', range: 80, strength: 6390 },
  regen: { label: '再生护盾', strength: 11000 },
  omega: { label: '奥米加护盾', strength: 11000 },
  motion: { label: '运动护盾', motionPct: 85 },
  blast: { label: '防爆护盾', range: 180, strength: 20000 },
  ally: { label: '同盟护盾', range: 160, strength: 20000 },
};

export const MODULE_ICONS: Record<string, string> = {
  battery: 'img/Mod_Battery_Icon.png',
  mass_battery: 'img/Mod_MassBattery_Icon.png',
  laser: 'img/Mod_Laser_Icon.png',
  barrage: 'img/Mod_Barrage_Icon.png',
  dual_laser: 'img/Mod_DualLaser_Icon.png',
  pulse: 'img/Mod_Pulse_Icon.png',
  dart_launcher: 'img/Mod_DartLauncher_Icon.png',
  rocket_launcher: 'img/Mod_BomberRocket_Icon.png',
  alpha: 'img/Mod_AlphaShield_Icon.png',
  impulse: 'img/Mod_ImpulseShield_Icon.png',
  regen: 'img/Mod_PassiveShield_Icon.png',
  omega: 'img/Mod_ShieldsStrong_Icon.png',
  motion: 'img/Mod_MotionShields_Icon.png',
  chain_ray: 'img/Mod_ChainRay_Icon.png',
  chain_ray_linked: 'img/Mod_ChainRayLinked_Icon.png',
  chain_ray_unlinked: 'img/Mod_ChainRayUnlinked_Icon.png',
  blast: 'img/Mod_BlastShield_Icon.png',
  ally: 'img/Mod_AreaShield_Icon.png',
  // Cerberus weapon icons (wiki module icons)
  sentinel_battery: 'img/Mod_Battery_Icon.png',
  guardian_battery: 'img/Mod_Battery_Icon.png',
  colossus_laser: 'img/Mod_Laser_Icon.png',
  interceptor_mbattery: 'img/Mod_MassBattery_Icon.png',
  bomber_launcher: 'img/Mod_BomberRocket_Icon.png',
  phoenix_dual_laser: 'img/Mod_DualLaser_Icon.png',
  storm_darts: 'img/Mod_DartLauncher_Icon.png',
  emp: 'img/Mod_EMP_Icon.png',
  solitude: 'img/Mod_Unity_Icon.png',
  fortify: 'img/Mod_Fortify_Icon.png',
  teleport: 'img/Mod_Teleport_Icon.png',
  amplifier: 'img/Mod_DamageAmplifier_Icon.png',
  destiny: 'img/Mod_Destiny_Icon.png',
  barrier: 'img/Mod_Barrier_Icon.png',
  vengeance: 'img/Mod_Vengeance_Icon.png',
  bond: 'img/Mod_Bond_Icon.png',
  delta_rocket: 'img/Mod_DeltaRocket_Icon.png',
  omega_rocket: 'img/Mod_OmegaRocket_Icon.png',
  suspend: 'img/Mod_TimeSlow_Icon.png',
  remote_bomb: 'img/Mod_RemoteBomb_Icon.png',
  leap: 'img/Mod_Leap_Icon.png',
};
export const DRONE_MODULE_ICONS: Record<string, string> = {
  repair: 'img/Mod_RepairDrone_Icon.png',
  decoy: 'img/Mod_DecoyDrone_Icon.png',
  rocket: 'img/Mod_AlphaRocket_Icon.png',
  chain_ray_turret: 'img/Mod_AlphaDrone_Icon.png',
  laser_turret: 'img/Mod_TurretLaser_Icon.png',
  drone_squad: 'img/Mod_DroneSquad_Icon.png',
  delta_drones: 'img/Mod_DeltaDrone_Icon.png',
  cerb_drone: 'img/Mod_CerbDrone_Icon.png',
};

export const COMBAT_MODULES: Record<string, {
  label: string;
  range?: number;
  duration?: number;
  recharge?: number;
  prep?: number;
  dpsPct?: number;
  amplifyX?: number;
  damage?: number;
  teleportDamage?: number;
  threshold?: number;
  slowFactor?: number;
  dmgFactor?: number;
}> = {
  emp: { label: '电磁脉冲', range: 120, duration: 12.5, recharge: 60 },
  solitude: { label: '单枪匹马', dpsPct: 103 },
  fortify: { label: '固若金汤', duration: 12, recharge: 60, dpsPct: 60 },
  teleport: { label: '瞬间传送', prep: 5, recharge: 30, range: 1400 },
  amplifier: { label: '武器增幅器', range: 130, duration: 30, recharge: 60, amplifyX: 4 },
  destiny: { label: '命中注定', range: 100, prep: 3, recharge: 60, damage: 15200 },
  barrier: { label: '屏障', range: 220, duration: 27, recharge: 60, teleportDamage: 14000 },
  vengeance: { label: '报仇雪恨', range: 300, prep: 10, recharge: 60, threshold: 2000, damage: 18988 },
  bond: { label: '捆绑', range: 280, duration: 26, recharge: 60 },
  delta_rocket: { label: '德尔塔火箭', recharge: 60 },
  omega_rocket: { label: '奥米加火箭', range: 1000, recharge: 60 },
  suspend: { label: '放缓时间', range: 240, duration: 30, recharge: 60 },
  remote_bomb: { label: '远程炸弹', recharge: 60 },
  leap: { label: '信仰之跃', range: 200, prep: 10, recharge: 60, damage: 25000 },
};
export const COMBAT_MODULE_KEYS = Object.keys(COMBAT_MODULES);

export const DRONE_MODULES: Record<string, {
  label: string;
  recharge: number;
  range: number;
  hp: number;
  speed: number;
  lifetime: number;
  weapon?: string;
  dps?: number;
  weaponRange?: number;
  weaponInterval?: number;
  minRange?: number;
  missile?: { speed: number; hp: number; damage: number; blast: number };
  count?: number;
  taunt?: boolean;
  cerb?: boolean;
  setup?: number;
}> = {
  repair: { label: '维修无人机', recharge: 60, range: 1000, hp: 1000, speed: 20, lifetime: 40 },
  decoy: { label: '诱饵无人机', recharge: 60, range: 1000, hp: 4000, speed: 20, lifetime: 40, taunt: true },
  rocket: {
    label: '火箭无人机', recharge: 60, range: 600, hp: 300, speed: 20, lifetime: 48,
    weapon: 'drone_rocket', dps: 425, weaponRange: 600, weaponInterval: 12, minRange: 140,
    missile: { speed: 100, hp: 500, damage: 5100, blast: 100 },
  },
  chain_ray_turret: {
    label: '链式射线无人机', recharge: 60, range: 1000, hp: 3000, speed: 20, lifetime: 180,
    weapon: 'drone_chain_ray', dps: 800, weaponRange: 160, weaponInterval: 0.2,
  },
  laser_turret: {
    label: '激光炮塔', recharge: 60, range: 1000, hp: 3800, speed: 20, lifetime: 30,
    weapon: 'drone_laser', dps: 2400, weaponRange: 120, weaponInterval: 0.2, setup: 5,
  },
  drone_squad: {
    label: '无人机小队', recharge: 60, range: 550, hp: 500, speed: 20, lifetime: 180,
    weapon: 'drone_battery_squad', dps: 206, weaponRange: 120, weaponInterval: 0.5, count: 6,
  },
  delta_drones: {
    label: '德尔塔无人机', recharge: 60, range: 1000, hp: 2000, speed: 20, lifetime: 180,
    weapon: 'drone_battery_delta', dps: 400, weaponRange: 120, weaponInterval: 0.5, count: 2,
  },
  cerb_drone: {
    label: '冥犬无人机', recharge: 60, range: 550, hp: 20000, speed: 20, lifetime: 120,
    weapon: 'drone_battery_cerb', dps: 1500, weaponRange: 120, weaponInterval: 0.5, cerb: true,
  },
};
export const DRONE_MODULE_KEYS = Object.keys(DRONE_MODULES);

export const MATCH_SECONDS = 220;
export const HEX_EDGE = 180;  // sector diameter 360 AU = 3 × weapon range 120
export const HEX_RINGS = 3;
export const DEFAULT_SERVER = 'ws://localhost:8765';
