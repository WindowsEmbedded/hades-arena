import { BUILD_VERSION } from './generated/build-version.js';
import {
  checkForUpdate,
  type AvailableRelease,
  type UpdateCheckResult,
  type UpdateProgress,
} from './update.js';

interface ElectronUpdateBridge {
  supported: boolean;
  check: () => Promise<UpdateCheckResult>;
  install: () => Promise<{ status: 'started' | 'error'; message?: string }>;
  openReleasePage: () => Promise<void>;
  onProgress: (callback: (progress: UpdateProgress) => void) => void;
}

interface AndroidUpdatePlugin {
  downloadAndInstall: (options: {
    url: string;
    fileName: string;
    expectedBytes: number;
  }) => Promise<{ status: 'started' | 'permission-required' | 'error'; message?: string }>;
  openExternal: (options: { url: string }) => Promise<void>;
  addListener: (
    eventName: 'downloadProgress',
    callback: (progress: UpdateProgress) => void,
  ) => Promise<{ remove: () => Promise<void> }>;
}

interface CapacitorBridge {
  getPlatform?: () => string;
  registerPlugin?: <T>(name: string) => T;
  nativePromise?: <T>(
    pluginName: string,
    methodName: string,
    options?: Record<string, unknown>,
  ) => Promise<T>;
  addListener?: (
    pluginName: string,
    eventName: string,
    callback: (progress: UpdateProgress) => void,
  ) => { remove: () => Promise<void> | void };
}

export function createAndroidUpdatePlugin(
  capacitor: CapacitorBridge | undefined,
): AndroidUpdatePlugin | null {
  if (!capacitor) return null;
  if (capacitor.registerPlugin) {
    return capacitor.registerPlugin<AndroidUpdatePlugin>('HadesUpdater');
  }
  if (!capacitor.nativePromise) return null;

  const nativePromise = capacitor.nativePromise.bind(capacitor);
  return {
    downloadAndInstall: (options) => nativePromise('HadesUpdater', 'downloadAndInstall', options),
    openExternal: (options) => nativePromise('HadesUpdater', 'openExternal', options),
    addListener: async (eventName, callback) => {
      const listener = capacitor.addListener
        ? capacitor.addListener('HadesUpdater', eventName, callback)
        : null;
      return {
        remove: async () => {
          if (listener) await listener.remove();
        },
      };
    },
  };
}

function element<T extends HTMLElement>(doc: Document, id: string): T {
  const value = doc.getElementById(id);
  if (!value) throw new Error(`missing element #${id}`);
  return value as T;
}

function formatBytes(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return '0 B';
  if (value >= 1024 * 1024) return `${(value / 1024 / 1024).toFixed(1)} MB`;
  if (value >= 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${Math.trunc(value)} B`;
}

export class UpdateController {
  private readonly panel: HTMLDivElement;
  private readonly versionEl: HTMLSpanElement;
  private readonly statusEl: HTMLSpanElement;
  private readonly checkBtn: HTMLButtonElement;
  private readonly bannerBtn: HTMLButtonElement;
  private readonly modal: HTMLDivElement;
  private readonly modalTitle: HTMLHeadingElement;
  private readonly modalMeta: HTMLDivElement;
  private readonly notes: HTMLPreElement;
  private readonly progress: HTMLProgressElement;
  private readonly installStatus: HTMLDivElement;
  private readonly errorEl: HTMLDivElement;
  private readonly installBtn: HTMLButtonElement;
  private readonly releaseBtn: HTMLButtonElement;
  private readonly laterBtn: HTMLButtonElement;

  private readonly electronUpdate: ElectronUpdateBridge | null;
  private readonly androidPlugin: AndroidUpdatePlugin | null;
  private readonly androidPlatform: boolean;
  private release: AvailableRelease | null = null;
  private checking = false;
  private installing = false;

  constructor(doc: Document) {
    this.panel = element(doc, 'updatePanel');
    this.versionEl = element(doc, 'updateVersion');
    this.statusEl = element(doc, 'updateStatus');
    this.checkBtn = element(doc, 'updateCheckBtn');
    this.bannerBtn = element(doc, 'updateBanner');
    this.modal = element(doc, 'updateModal');
    this.modalTitle = element(doc, 'updateModalTitle');
    this.modalMeta = element(doc, 'updateModalMeta');
    this.notes = element(doc, 'updateNotes');
    this.progress = element(doc, 'updateProgress');
    this.installStatus = element(doc, 'updateInstallStatus');
    this.errorEl = element(doc, 'updateError');
    this.installBtn = element(doc, 'updateInstallBtn');
    this.releaseBtn = element(doc, 'updateReleaseBtn');
    this.laterBtn = element(doc, 'updateLaterBtn');

    const electronApi = (window as unknown as {
      electronAPI?: { update?: ElectronUpdateBridge };
    }).electronAPI;
    this.electronUpdate = electronApi?.update?.supported ? electronApi.update : null;

    const capacitor = (window as unknown as { Capacitor?: CapacitorBridge }).Capacitor;
    const capPlatform = capacitor?.getPlatform?.();
    this.androidPlatform = capPlatform === 'android';
    this.androidPlugin = this.androidPlatform ? createAndroidUpdatePlugin(capacitor) : null;

    this.versionEl.textContent = `当前版本 ${BUILD_VERSION}`;
    this.checkBtn.addEventListener('click', () => void this.check(true));
    this.bannerBtn.addEventListener('click', () => this.openModal());
    this.installBtn.addEventListener('click', () => void this.install());
    this.releaseBtn.addEventListener('click', () => void this.openReleasePage());
    this.laterBtn.addEventListener('click', () => this.closeModal());
    this.modal.addEventListener('click', (event) => {
      if (event.target === this.modal) this.closeModal();
    });
    doc.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && !this.modal.hidden) {
        event.preventDefault();
        this.closeModal();
      }
    });

    this.electronUpdate?.onProgress((progress) => this.renderProgress(progress));
    if (this.androidPlugin) {
      void this.androidPlugin.addListener('downloadProgress', (progress) => {
        this.renderProgress(progress);
      });
    }
  }

  init(): void {
    if (!this.electronUpdate && !this.androidPlugin) return;
    this.panel.hidden = false;
    void this.check(false);
  }

  private async performCheck(): Promise<UpdateCheckResult> {
    if (this.electronUpdate) return this.electronUpdate.check();
    if (this.androidPlugin && this.androidPlatform) {
      return checkForUpdate({
        currentVersion: BUILD_VERSION,
        platform: 'android',
      });
    }
    return {
      status: 'error',
      currentVersion: BUILD_VERSION,
      message: '当前客户端不支持检查更新',
    };
  }

  private async check(manual: boolean): Promise<void> {
    this.statusEl.title = '';
    if (this.checking) return;
    this.checking = true;
    this.checkBtn.disabled = true;
    this.checkBtn.textContent = '检查中…';
    this.bannerBtn.hidden = true;
    if (manual) this.statusEl.textContent = '正在检查更新…';

    try {
      const result = await this.performCheck();
      if (result.status === 'available') {
        this.release = result.release;
        this.statusEl.textContent = '';
        this.bannerBtn.textContent = `发现新版本 ${result.release.version} · 查看`;
        this.bannerBtn.hidden = false;
      } else if (result.status === 'no-release') {
        this.release = null;
        this.statusEl.textContent = '暂无已发布版本';
      } else if (result.status === 'up-to-date') {
        this.release = null;
        this.statusEl.textContent = '已是最新版本';
      } else {
        this.release = null;
        this.statusEl.textContent = manual ? result.message : '检查更新失败';
        this.statusEl.title = result.message;
      }
    } catch (error) {
      this.release = null;
      const message = error instanceof Error ? error.message : '检查更新失败';
      this.statusEl.textContent = manual ? message : '检查更新失败';
      this.statusEl.title = message;
    } finally {
      this.checking = false;
      this.checkBtn.disabled = false;
      this.checkBtn.textContent = '检查更新';
    }
  }

  private openModal(): void {
    if (!this.release) return;
    this.modalTitle.textContent = this.release.name || `发现新版本 ${this.release.version}`;
    this.modalMeta.textContent = `当前版本 ${BUILD_VERSION}  →  最新版本 ${this.release.version}`;
    this.notes.textContent = this.release.notes.trim() || '该版本没有提供更新说明。';
    this.installBtn.hidden = !this.release.asset;
    this.installBtn.disabled = false;
    this.installBtn.textContent = '立即更新';
    this.releaseBtn.disabled = false;
    this.laterBtn.disabled = false;
    this.progress.hidden = true;
    this.progress.value = 0;
    this.installStatus.textContent = this.release.asset
      ? ''
      : '该 Release 没有当前平台的安装包，请从 Release 页面下载。';
    this.errorEl.textContent = '';
    this.modal.hidden = false;
  }

  private closeModal(): void {
    if (this.installing) return;
    this.modal.hidden = true;
  }

  private async install(): Promise<void> {
    if (!this.release?.asset || this.installing) return;
    this.installing = true;
    this.installBtn.disabled = true;
    this.releaseBtn.disabled = true;
    this.laterBtn.disabled = true;
    this.installBtn.textContent = '准备下载…';
    this.errorEl.textContent = '';
    this.progress.hidden = false;
    this.progress.value = 0;
    this.installStatus.textContent = '正在下载更新…';

    try {
      if (this.electronUpdate) {
        const result = await this.electronUpdate.install();
        if (result.status === 'error') throw new Error(result.message || '下载或启动更新失败');
      } else if (this.androidPlugin) {
        const result = await this.androidPlugin.downloadAndInstall({
          url: this.release.asset.url,
          fileName: this.release.asset.name,
          expectedBytes: this.release.asset.size,
        });
        if (result.status === 'permission-required') {
          this.installStatus.textContent = '请允许安装未知来源应用，然后再次点击“立即更新”。';
          this.installBtn.textContent = '重试更新';
          this.installBtn.disabled = false;
          this.releaseBtn.disabled = false;
          this.laterBtn.disabled = false;
          this.installing = false;
          return;
        }
        if (result.status === 'error') throw new Error(result.message || '下载 APK 失败');
        this.installStatus.textContent = '正在下载 APK，完成后将打开系统安装器…';
      } else {
        throw new Error('当前客户端不支持自动安装');
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : '下载或启动更新失败';
      this.errorEl.textContent = message;
      this.installStatus.textContent = '';
      this.progress.hidden = true;
      this.installBtn.textContent = '重试更新';
      this.installBtn.disabled = false;
      this.releaseBtn.disabled = false;
      this.laterBtn.disabled = false;
      this.installing = false;
    }
  }

  private renderProgress(updateProgress: UpdateProgress): void {
    if (updateProgress.phase === 'downloading') {
      this.progress.hidden = false;
      const total = updateProgress.total || 0;
      const received = updateProgress.received || 0;
      this.progress.value = updateProgress.percent ?? (total > 0 ? received / total * 100 : 0);
      this.installStatus.textContent = total > 0
        ? `正在下载 ${Math.floor(this.progress.value)}%（${formatBytes(received)} / ${formatBytes(total)}）`
        : `正在下载 ${formatBytes(received)}`;
      this.installBtn.textContent = '下载中…';
    } else if (updateProgress.phase === 'installing') {
      this.progress.value = 100;
      this.installStatus.textContent = '下载完成，正在启动新客户端…';
      this.installBtn.textContent = '正在安装…';
    } else if (updateProgress.phase === 'complete') {
      this.progress.value = 100;
      this.installStatus.textContent = '更新已准备完成，客户端即将重启。';
      this.installing = false;
    } else if (updateProgress.phase === 'error') {
      this.errorEl.textContent = updateProgress.message || '下载或启动更新失败';
      this.installStatus.textContent = '';
      this.installBtn.textContent = '重试更新';
      this.installBtn.disabled = false;
      this.installing = false;
      this.releaseBtn.disabled = false;
      this.laterBtn.disabled = false;
    }
  }

  private async openReleasePage(): Promise<void> {
    if (!this.release) return;
    try {
      if (this.electronUpdate) {
        await this.electronUpdate.openReleasePage();
      } else if (this.androidPlugin) {
        await this.androidPlugin.openExternal({ url: this.release.pageUrl });
      } else {
        window.open(this.release.pageUrl, '_blank', 'noopener,noreferrer');
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : '无法打开 Release 页面';
      this.errorEl.textContent = message;
    }
  }
}
