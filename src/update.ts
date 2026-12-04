export const GITHUB_OWNER = 'WindowsEmbedded';
export const GITHUB_REPOSITORY = 'hades-arena';
export const GITHUB_REPOSITORY_URL = `https://github.com/${GITHUB_OWNER}/${GITHUB_REPOSITORY}`;
export const LATEST_RELEASE_API_URL =
  `https://api.github.com/repos/${GITHUB_OWNER}/${GITHUB_REPOSITORY}/releases/latest`;

export type UpdatePlatform = 'win32' | 'linux' | 'android';

export interface ReleaseAsset {
  name: string;
  url: string;
  size: number;
}

export interface AvailableRelease {
  version: string;
  name: string;
  notes: string;
  pageUrl: string;
  asset: ReleaseAsset | null;
}

export type UpdateCheckResult =
  | {
      status: 'available';
      currentVersion: string;
      release: AvailableRelease;
    }
  | {
      status: 'up-to-date';
      currentVersion: string;
      release?: AvailableRelease;
    }
  | {
      status: 'no-release';
      currentVersion: string;
    }
  | {
      status: 'error';
      currentVersion: string;
      message: string;
    };

export interface UpdateProgress {
  phase: 'downloading' | 'installing' | 'complete' | 'error';
  received?: number;
  total?: number;
  percent?: number;
  message?: string;
}

interface GitHubReleasePayload {
  tag_name?: unknown;
  name?: unknown;
  body?: unknown;
  html_url?: unknown;
  assets?: unknown;
}

interface VersionParts {
  major: number;
  minor: number;
  revision: number;
}

type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

function parseVersion(value: string): VersionParts | null {
  // The project historically uses YYYY.N-N tags (for example 2026.1-1).
  // Also accept conventional X.Y.Z so a future tag format can be adopted
  // without changing the client.
  const match = value.trim().match(/^v?(\d+)\.(\d+)(?:[.-](\d+))?$/);
  if (!match) return null;
  const parts = [Number(match[1]), Number(match[2]), Number(match[3] || 0)];
  if (!parts.every(Number.isSafeInteger)) return null;
  return { major: parts[0], minor: parts[1], revision: parts[2] };
}

export function compareReleaseVersions(left: string, right: string): number | null {
  const a = parseVersion(left);
  const b = parseVersion(right);
  if (!a || !b) return null;
  for (const key of ['major', 'minor', 'revision'] as const) {
    if (a[key] !== b[key]) return a[key] > b[key] ? 1 : -1;
  }
  return 0;
}

function isRepositoryPageUrl(value: string): boolean {
  try {
    const url = new URL(value);
    return url.protocol === 'https:'
      && url.hostname === 'github.com'
      && url.pathname.startsWith(`/${GITHUB_OWNER}/${GITHUB_REPOSITORY}/releases/`);
  } catch {
    return false;
  }
}

function isRepositoryAssetUrl(value: string): boolean {
  try {
    const url = new URL(value);
    return url.protocol === 'https:'
      && url.hostname === 'github.com'
      && url.pathname.startsWith(
        `/${GITHUB_OWNER}/${GITHUB_REPOSITORY}/releases/download/`,
      );
  } catch {
    return false;
  }
}

function preferredAssetNames(platform: UpdatePlatform): string[] {
  switch (platform) {
    case 'win32':
      return ['hades-arena-client-win.exe'];
    case 'linux':
      return ['hades-arena-client-linux.AppImage'];
    case 'android':
      return ['hades-arena-android.apk'];
  }
}

function assetMatchesPlatform(name: string, platform: UpdatePlatform): boolean {
  const lower = name.toLowerCase();
  if (platform === 'win32') return lower.endsWith('.exe');
  if (platform === 'linux') return lower.endsWith('.appimage');
  return lower.endsWith('.apk');
}

export function selectReleaseAsset(
  assets: ReleaseAsset[],
  platform: UpdatePlatform,
): ReleaseAsset | null {
  for (const preferredName of preferredAssetNames(platform)) {
    const exact = assets.find((asset) => asset.name === preferredName);
    if (exact) return exact;
  }

  const platformAssets = assets.filter((asset) => assetMatchesPlatform(asset.name, platform));
  return platformAssets.length === 1 ? platformAssets[0] : null;
}

function parseAssets(payload: GitHubReleasePayload['assets']): ReleaseAsset[] | null {
  if (!Array.isArray(payload)) return null;
  const assets: ReleaseAsset[] = [];
  for (const raw of payload) {
    if (!raw || typeof raw !== 'object') return null;
    const asset = raw as Record<string, unknown>;
    if (typeof asset.name !== 'string'
        || typeof asset.browser_download_url !== 'string'
        || !isRepositoryAssetUrl(asset.browser_download_url)) {
      continue;
    }
    const size = typeof asset.size === 'number' && Number.isFinite(asset.size)
      ? Math.max(0, Math.trunc(asset.size))
      : 0;
    assets.push({
      name: asset.name,
      url: asset.browser_download_url,
      size,
    });
  }
  return assets;
}

function parseRelease(
  payload: GitHubReleasePayload,
  platform: UpdatePlatform,
): AvailableRelease | null {
  if (typeof payload.tag_name !== 'string'
      || typeof payload.html_url !== 'string'
      || !isRepositoryPageUrl(payload.html_url)
      || !parseVersion(payload.tag_name)) {
    return null;
  }
  const assets = parseAssets(payload.assets);
  if (!assets) return null;
  return {
    version: payload.tag_name.trim(),
    name: typeof payload.name === 'string' && payload.name.trim()
      ? payload.name.trim()
      : payload.tag_name.trim(),
    notes: typeof payload.body === 'string' ? payload.body : '',
    pageUrl: payload.html_url,
    asset: selectReleaseAsset(assets, platform),
  };
}

function errorMessage(error: unknown): string {
  if (error instanceof Error && error.name === 'AbortError') {
    return '检查更新超时，请稍后重试';
  }
  if (error instanceof Error && error.message) return error.message;
  return '检查更新失败，请检查网络连接';
}

export async function checkForUpdate(options: {
  currentVersion: string;
  platform: UpdatePlatform;
  fetchImpl?: FetchLike;
  timeoutMs?: number;
}): Promise<UpdateCheckResult> {
  const {
    currentVersion,
    platform,
    fetchImpl = fetch,
    timeoutMs = 10_000,
  } = options;

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetchImpl(LATEST_RELEASE_API_URL, {
      headers: { Accept: 'application/vnd.github+json' },
      signal: controller.signal,
      cache: 'no-store',
    });
    if (response.status === 404) {
      return { status: 'no-release', currentVersion };
    }
    if (!response.ok) {
      return {
        status: 'error',
        currentVersion,
        message: `GitHub 请求失败（HTTP ${response.status}）`,
      };
    }

    const release = parseRelease(
      await response.json() as GitHubReleasePayload,
      platform,
    );
    if (!release) {
      return {
        status: 'error',
        currentVersion,
        message: 'GitHub 返回了无法解析的 Release 数据',
      };
    }

    const comparison = compareReleaseVersions(release.version, currentVersion);
    if (comparison === null) {
      return {
        status: 'error',
        currentVersion,
        message: 'Release 版本格式无法比较',
      };
    }
    return comparison > 0
      ? { status: 'available', currentVersion, release }
      : { status: 'up-to-date', currentVersion, release };
  } catch (error) {
    return { status: 'error', currentVersion, message: errorMessage(error) };
  } finally {
    clearTimeout(timer);
  }
}

export function isTrustedReleasePageUrl(value: string): boolean {
  return isRepositoryPageUrl(value);
}
