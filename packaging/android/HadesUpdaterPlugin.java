package com.hadesarena.game;

import android.app.DownloadManager;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;

import androidx.core.content.ContextCompat;
import androidx.core.content.FileProvider;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

import java.io.File;
import java.net.URI;

@CapacitorPlugin(name = "HadesUpdater")
public class HadesUpdaterPlugin extends Plugin {
    private static final String DOWNLOAD_MIME = "application/vnd.android.package-archive";
    private static final long NO_DOWNLOAD = -1L;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private long downloadId = NO_DOWNLOAD;
    private long expectedBytes = 0;
    private File updateFile;
    private boolean receiverRegistered = false;

    private final BroadcastReceiver downloadReceiver = new BroadcastReceiver() {
        @Override
        public void onReceive(Context context, Intent intent) {
            long completedId = intent.getLongExtra(DownloadManager.EXTRA_DOWNLOAD_ID, NO_DOWNLOAD);
            if (completedId == downloadId) finishDownload(completedId);
        }
    };

    private final Runnable progressPoll = new Runnable() {
        @Override
        public void run() {
            if (downloadId == NO_DOWNLOAD) return;
            pollDownload(downloadId);
            handler.postDelayed(this, 500);
        }
    };

    @PluginMethod
    public void downloadAndInstall(PluginCall call) {
        String url = call.getString("url");
        String fileName = call.getString("fileName");
        Double size = call.getDouble("expectedBytes", 0.0);
        if (url == null || fileName == null || !isTrustedGithubUrl(url)) {
            call.reject("无效的更新下载地址");
            return;
        }
        if (!fileName.matches("[A-Za-z0-9._-]+\\.apk")) {
            call.reject("无效的 APK 文件名");
            return;
        }
        if (downloadId != NO_DOWNLOAD) {
            call.reject("已有更新正在下载");
            return;
        }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                && !getContext().getPackageManager().canRequestPackageInstalls()) {
            try {
                Intent settings = new Intent(
                        Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:" + getContext().getPackageName()));
                settings.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                getContext().startActivity(settings);
                JSObject result = new JSObject();
                result.put("status", "permission-required");
                call.resolve(result);
            } catch (Exception error) {
                call.reject("无法打开安装权限设置", error);
            }
            return;
        }

        try {
            File downloads = getContext().getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
            if (downloads == null) throw new IllegalStateException("无法访问下载目录");
            updateFile = new File(downloads, fileName);
            if (updateFile.exists() && !updateFile.delete()) {
                throw new IllegalStateException("无法清理旧 APK");
            }
            expectedBytes = size == null ? 0 : size.longValue();

            DownloadManager manager =
                    (DownloadManager) getContext().getSystemService(Context.DOWNLOAD_SERVICE);
            DownloadManager.Request request = new DownloadManager.Request(Uri.parse(url))
                    .setTitle("Hades Arena 更新")
                    .setDescription("正在下载新版本，请稍候")
                    .setMimeType(DOWNLOAD_MIME)
                    .setNotificationVisibility(
                            DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                    .setDestinationInExternalFilesDir(
                            getContext(), Environment.DIRECTORY_DOWNLOADS, fileName);
            downloadId = manager.enqueue(request);
            registerDownloadReceiver();
            handler.post(progressPoll);

            JSObject result = new JSObject();
            result.put("status", "started");
            call.resolve(result);
        } catch (Exception error) {
            resetDownload();
            call.reject("无法开始下载 APK", error);
        }
    }

    @PluginMethod
    public void openExternal(PluginCall call) {
        String url = call.getString("url");
        if (url == null || !isTrustedGithubUrl(url)) {
            call.reject("无效的 Release 页面地址");
            return;
        }
        try {
            Intent browser = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            browser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            getContext().startActivity(browser);
            call.resolve();
        } catch (Exception error) {
            call.reject("无法打开 Release 页面", error);
        }
    }

    private boolean isTrustedGithubUrl(String value) {
        try {
            URI uri = URI.create(value);
            return "https".equalsIgnoreCase(uri.getScheme())
                    && "github.com".equalsIgnoreCase(uri.getHost())
                    && uri.getPath() != null
                    && uri.getPath().startsWith("/WindowsEmbedded/hades-arena/releases/");
        } catch (Exception ignored) {
            return false;
        }
    }

    private void registerDownloadReceiver() {
        if (receiverRegistered) return;
        IntentFilter filter = new IntentFilter(DownloadManager.ACTION_DOWNLOAD_COMPLETE);
        ContextCompat.registerReceiver(
                getContext(), downloadReceiver, filter, ContextCompat.RECEIVER_EXPORTED);
        receiverRegistered = true;
    }

    private void finishDownload(long id) {
        DownloadManager manager =
                (DownloadManager) getContext().getSystemService(Context.DOWNLOAD_SERVICE);
        try (Cursor cursor = manager.query(new DownloadManager.Query().setFilterById(id))) {
            if (cursor == null || !cursor.moveToFirst()) {
                emitError("无法读取 APK 下载状态");
                resetDownload();
                return;
            }
            int status = cursor.getInt(cursor.getColumnIndexOrThrow(
                    DownloadManager.COLUMN_STATUS));
            long downloaded = cursor.getLong(cursor.getColumnIndexOrThrow(
                    DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR));
            long total = cursor.getLong(cursor.getColumnIndexOrThrow(
                    DownloadManager.COLUMN_TOTAL_SIZE_BYTES));
            if (status != DownloadManager.STATUS_SUCCESSFUL
                    || updateFile == null
                    || !updateFile.isFile()) {
                emitError("APK 下载失败");
                resetDownload();
                return;
            }
            if ((expectedBytes > 0 && updateFile.length() != expectedBytes)
                    || (total > 0 && downloaded != total)) {
                updateFile.delete();
                emitError("下载的 APK 大小不匹配");
                resetDownload();
                return;
            }

            JSObject complete = new JSObject();
            complete.put("phase", "downloading");
            complete.put("received", updateFile.length());
            complete.put("total", updateFile.length());
            complete.put("percent", 100);
            notifyListeners("downloadProgress", complete);
            openSystemInstaller(updateFile);
            JSObject done = new JSObject();
            done.put("phase", "complete");
            notifyListeners("downloadProgress", done);
            resetDownload();
        } catch (Exception error) {
            emitError("启动 APK 安装器失败：" + error.getMessage());
            resetDownload();
        }
    }

    private void openSystemInstaller(File apk) {
        Uri uri = FileProvider.getUriForFile(
                getContext(), getContext().getPackageName() + ".fileprovider", apk);
        Intent installer = new Intent(Intent.ACTION_VIEW)
                .setDataAndType(uri, DOWNLOAD_MIME)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        getContext().startActivity(installer);
    }

    private void pollDownload(long id) {
        DownloadManager manager =
                (DownloadManager) getContext().getSystemService(Context.DOWNLOAD_SERVICE);
        try (Cursor cursor = manager.query(new DownloadManager.Query().setFilterById(id))) {
            if (cursor == null || !cursor.moveToFirst()) return;
            int status = cursor.getInt(cursor.getColumnIndexOrThrow(
                    DownloadManager.COLUMN_STATUS));
            if (status == DownloadManager.STATUS_SUCCESSFUL) {
                finishDownload(id);
                return;
            }
            if (status == DownloadManager.STATUS_FAILED) {
                emitError("APK 下载失败");
                resetDownload();
                return;
            }
            long received = cursor.getLong(cursor.getColumnIndexOrThrow(
                    DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR));
            long total = cursor.getLong(cursor.getColumnIndexOrThrow(
                    DownloadManager.COLUMN_TOTAL_SIZE_BYTES));
            JSObject progress = new JSObject();
            progress.put("phase", "downloading");
            progress.put("received", received);
            progress.put("total", total);
            if (total > 0) progress.put("percent", Math.min(100, received * 100.0 / total));
            notifyListeners("downloadProgress", progress);
        }
    }

    private void emitError(String message) {
        JSObject error = new JSObject();
        error.put("phase", "error");
        error.put("message", message);
        notifyListeners("downloadProgress", error);
    }

    private void resetDownload() {
        handler.removeCallbacks(progressPoll);
        if (receiverRegistered) {
            try {
                getContext().unregisterReceiver(downloadReceiver);
            } catch (Exception ignored) {
                // Receiver may already have been detached with the activity.
            }
            receiverRegistered = false;
        }
        downloadId = NO_DOWNLOAD;
    }

    @Override
    protected void handleOnDestroy() {
        resetDownload();
        super.handleOnDestroy();
    }
}
