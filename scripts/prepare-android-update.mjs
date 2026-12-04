import {
  copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync,
} from 'node:fs';
import { join, resolve } from 'node:path';

const SIGNING_ENV = [
  'HADES_ANDROID_KEYSTORE',
  'HADES_ANDROID_KEYSTORE_PASSWORD',
  'HADES_ANDROID_KEY_ALIAS',
  'HADES_ANDROID_KEY_PASSWORD',
];

function replaceRequired(source, pattern, replacement, label) {
  if (!pattern.test(source)) throw new Error(`无法在 Android 工程中找到 ${label}`);
  return source.replace(pattern, replacement);
}

export function validateAndroidReleaseOptions(releaseBuild, root = process.cwd()) {
  if (!releaseBuild) return;
  const missing = SIGNING_ENV.filter((name) => !process.env[name]);
  if (missing.length) {
    throw new Error(
      `发布 APK 需要稳定签名，缺少环境变量：${missing.join(', ')}`,
    );
  }
  const keystore = resolve(root, process.env.HADES_ANDROID_KEYSTORE);
  if (!existsSync(keystore)) {
    throw new Error(`Android keystore 不存在：${keystore}`);
  }
  process.env.HADES_ANDROID_KEYSTORE = keystore;
}

export function prepareAndroidUpdate({ root, releaseBuild }) {
  validateAndroidReleaseOptions(releaseBuild, root);

  const version = readFileSync(join(root, 'VERSION'), 'utf8').trim();
  const versionCodeText = readFileSync(join(root, 'android-version-code'), 'utf8').trim();
  const versionCode = Number(versionCodeText);
  if (!Number.isSafeInteger(versionCode) || versionCode <= 0) {
    throw new Error(`android-version-code 必须是正整数：${versionCodeText}`);
  }

  const appRoot = join(root, 'android', 'app');
  const manifestPath = join(appRoot, 'src', 'main', 'AndroidManifest.xml');
  let manifest = readFileSync(manifestPath, 'utf8');
  if (!manifest.includes('android:usesCleartextTraffic=')) {
    manifest = manifest.replace(
      '<application',
      '<application\n        android:usesCleartextTraffic="true"',
    );
  }
  if (!manifest.includes('android.permission.REQUEST_INSTALL_PACKAGES')) {
    manifest = manifest.replace(
      '<uses-permission android:name="android.permission.INTERNET" />',
      '<uses-permission android:name="android.permission.INTERNET" />\n'
      + '    <uses-permission android:name="android.permission.REQUEST_INSTALL_PACKAGES" />',
    );
  }
  if (!manifest.includes('androidx.core.content.FileProvider')) {
    throw new Error('Android Manifest 缺少 Capacitor FileProvider，无法安装更新');
  }
  writeFileSync(manifestPath, manifest);

  const filePaths = join(appRoot, 'src', 'main', 'res', 'xml', 'file_paths.xml');
  let paths = readFileSync(filePaths, 'utf8');
  if (!paths.includes('name="updates"')) {
    paths = paths.replace(
      '</paths>',
      '    <external-files-path name="updates" path="Download/" />\n</paths>',
    );
    writeFileSync(filePaths, paths);
  }

  const packageDir = join(appRoot, 'src', 'main', 'java', 'com', 'hadesarena', 'game');
  mkdirSync(packageDir, { recursive: true });
  copyFileSync(
    join(root, 'packaging', 'android', 'MainActivity.java'),
    join(packageDir, 'MainActivity.java'),
  );
  copyFileSync(
    join(root, 'packaging', 'android', 'HadesUpdaterPlugin.java'),
    join(packageDir, 'HadesUpdaterPlugin.java'),
  );

  const gradlePath = join(appRoot, 'build.gradle');
  let gradle = readFileSync(gradlePath, 'utf8');
  gradle = replaceRequired(
    gradle,
    /versionCode\s+\d+/,
    `versionCode ${versionCode}`,
    'versionCode',
  );
  gradle = replaceRequired(
    gradle,
    /versionName\s+"[^"]*"/,
    `versionName ${JSON.stringify(version)}`,
    'versionName',
  );

  gradle = gradle
    .replace(/[ \t]*\/\/ HADES_UPDATE_SIGNING_START[\s\S]*?\/\/ HADES_UPDATE_SIGNING_END\n?/g, '')
    .replace(/\n\s*signingConfig signingConfigs\.hadesRelease/g, '')
    .replace(/}\s+buildTypes \{/g, '}\n    buildTypes {');
  if (releaseBuild) {
    const signingBlock = `\n    // HADES_UPDATE_SIGNING_START
    signingConfigs {
        hadesRelease {
            storeFile file(System.getenv("HADES_ANDROID_KEYSTORE"))
            storePassword System.getenv("HADES_ANDROID_KEYSTORE_PASSWORD")
            keyAlias System.getenv("HADES_ANDROID_KEY_ALIAS")
            keyPassword System.getenv("HADES_ANDROID_KEY_PASSWORD")
        }
    }
    // HADES_UPDATE_SIGNING_END
`;
    gradle = replaceRequired(
      gradle,
      /    buildTypes \{/,
      `${signingBlock}    buildTypes {`,
      'buildTypes',
    );
    gradle = replaceRequired(
      gradle,
      /        release \{\s*minifyEnabled true/,
      '        release {\n            signingConfig signingConfigs.hadesRelease\n            minifyEnabled true',
      'release build type',
    );
  }
  writeFileSync(gradlePath, gradle);

  const proguardPath = join(appRoot, 'proguard-rules.pro');
  let proguard = readFileSync(proguardPath, 'utf8');
  const keepRules = [
    '-keep @com.getcapacitor.annotation.CapacitorPlugin class * { *; }',
    '-keepclassmembers class * { @com.getcapacitor.PluginMethod public *; }',
  ];
  for (const rule of keepRules) {
    if (!proguard.includes(rule)) proguard += `${rule}\n`;
  }
  writeFileSync(proguardPath, proguard);
}
