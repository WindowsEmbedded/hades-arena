import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'com.hadesarena.game',
  appName: 'Hades Arena',
  webDir: 'build/capacitor',
  server: {
    // Use the http scheme so the WebView may open ws:// to a LAN game server
    // (https pages block plain ws:// connections as mixed content).
    androidScheme: 'http',
  },
};

export default config;
