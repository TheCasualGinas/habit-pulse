package com.habitpulse.android

import android.annotation.SuppressLint
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.documentfile.provider.DocumentFile
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {

    private lateinit var webView: WebView
    private lateinit var db: LocalDatabase
    private val ioExecutor = Executors.newSingleThreadExecutor()
    private val updateExecutor = Executors.newSingleThreadExecutor()
    private var pageReady = false

    private val folderPickerLauncher = registerForActivityResult(
        ActivityResultContracts.OpenDocumentTree()
    ) { uri: Uri? ->
        if (uri != null) {
            try {
                val flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION
                contentResolver.takePersistableUriPermission(uri, flags)
            } catch (_: Exception) {
            }
            val label = DocumentFile.fromTreeUri(this, uri)?.name ?: uri.lastPathSegment ?: "Syncthing Folder"
            db.saveSyncthingFolder(uri.toString(), label)
            triggerBackgroundSync(mode = "folder", silent = false)
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        db = LocalDatabase(applicationContext)
        SyncWorker.schedule(applicationContext)

        webView = WebView(this).apply {
            setBackgroundColor(Color.parseColor("#080A10"))
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.allowFileAccess = true
            settings.cacheMode = WebSettings.LOAD_DEFAULT
            webChromeClient = WebChromeClient()
            webViewClient = object : WebViewClient() {
                override fun onPageFinished(view: WebView?, url: String?) {
                    pageReady = true
                    refreshAndPushToUi()
                    autoCheckUpdateInBackground()
                }
            }
            addJavascriptInterface(AndroidBridge(), "AndroidBridge")
        }

        setContentView(webView)
        webView.loadUrl("file:///android_asset/www/index.html")
    }

    override fun onResume() {
        super.onResume()
        AndroidUpdater.resumePendingInstallIfPermitted(this)
        if (pageReady) {
            refreshAndPushToUi()
            if (db.getSyncthingUri().isNotBlank() || db.getHubUrl().isNotBlank()) {
                triggerBackgroundSync(mode = "auto", silent = true)
            }
        }
    }

    override fun onDestroy() {
        super.onDestroy()
        ioExecutor.shutdownNow()
        updateExecutor.shutdownNow()
    }

    private fun pushUpdateStatusToUi(statusObj: JSONObject) {
        val raw = statusObj.toString()
        runOnUiThread {
            if (pageReady) {
                webView.evaluateJavascript(
                    "window.onAndroidUpdateStatus && window.onAndroidUpdateStatus(${JSONObject.quote(raw)});",
                    null
                )
            }
        }
    }

    private fun autoCheckUpdateInBackground() {
        val feed = db.getUpdateFeedUrl()
        if (feed.isBlank()) return
        updateExecutor.execute {
            val st = AndroidUpdater.checkForUpdates(applicationContext, feed)
            pushUpdateStatusToUi(st)
        }
    }

    private fun refreshAndPushToUi() {
        ioExecutor.execute {
            db.refreshLocalUsageFromSystem(daysBack = 7)
            val stateJson = db.buildMergedStateJson()
            runOnUiThread {
                if (pageReady) {
                    webView.evaluateJavascript(
                        "window.onAndroidState && window.onAndroidState(${JSONObject.quote(stateJson)});",
                        null
                    )
                }
            }
        }
    }

    private fun triggerBackgroundSync(mode: String, silent: Boolean) {
        ioExecutor.execute {
            val res = SyncManager.syncNow(applicationContext, mode)
            val stateJson = db.buildMergedStateJson()
            val resultJson = JSONObject().apply {
                put("ok", res.ok)
                put("message", res.message)
                put("silent", silent)
                put("state", JSONObject(stateJson))
            }.toString()
            runOnUiThread {
                if (pageReady) {
                    webView.evaluateJavascript(
                        "window.onAndroidSyncDone && window.onAndroidSyncDone(${JSONObject.quote(resultJson)});",
                        null
                    )
                }
            }
        }
    }

    inner class AndroidBridge {

        @JavascriptInterface
        fun getState(): String {
            db.refreshLocalUsageFromSystem(daysBack = 7)
            return db.buildMergedStateJson()
        }

        @JavascriptInterface
        fun getInstalledApps(): String {
            val apps = UsageTracker.listLaunchableApps(applicationContext)
            val arr = JSONArray()
            for (a in apps) {
                arr.put(
                    JSONObject().apply {
                        put("package_name", a.packageName)
                        put("app_label", a.appLabel)
                    }
                )
            }
            return arr.toString()
        }

        @JavascriptInterface
        fun openUsageAccessSettings() {
            runOnUiThread {
                UsageTracker.openUsageAccessSettings(this@MainActivity)
            }
        }

        @JavascriptInterface
        fun pickSyncthingFolder() {
            runOnUiThread {
                folderPickerLauncher.launch(null)
            }
        }

        @JavascriptInterface
        fun clearSyncthingFolder(): String {
            db.clearSyncthingFolder()
            return db.buildMergedStateJson()
        }

        @JavascriptInterface
        fun launchApp(packageName: String): String {
            val res = JSONObject()
            try {
                val intent = packageManager.getLaunchIntentForPackage(packageName)
                if (intent != null) {
                    startActivity(intent)
                    res.put("ok", true)
                    res.put("message", "Đang mở $packageName")
                } else {
                    res.put("ok", false)
                    res.put("message", "Không mở được ứng dụng này trên thiết bị.")
                }
            } catch (exc: Exception) {
                res.put("ok", false)
                res.put("message", "Lỗi mở app: ${exc.localizedMessage}")
            }
            return res.toString()
        }

        @JavascriptInterface
        fun createHabit(jsonStr: String): String {
            return try {
                db.createLocalHabit(JSONObject(jsonStr))
                if (db.getSyncthingUri().isNotBlank() || db.getHubUrl().isNotBlank()) {
                    triggerBackgroundSync(mode = "auto", silent = true)
                }
                db.buildMergedStateJson()
            } catch (exc: Exception) {
                JSONObject().put("error", exc.localizedMessage).toString()
            }
        }

        @JavascriptInterface
        fun updateHabit(id: Long, jsonStr: String): String {
            return try {
                db.updateLocalHabit(id, JSONObject(jsonStr))
                if (db.getSyncthingUri().isNotBlank() || db.getHubUrl().isNotBlank()) {
                    triggerBackgroundSync(mode = "auto", silent = true)
                }
                db.buildMergedStateJson()
            } catch (exc: Exception) {
                JSONObject().put("error", exc.localizedMessage).toString()
            }
        }

        @JavascriptInterface
        fun deleteHabit(id: Long): String {
            db.deleteLocalHabit(id)
            if (db.getSyncthingUri().isNotBlank() || db.getHubUrl().isNotBlank()) {
                triggerBackgroundSync(mode = "auto", silent = true)
            }
            return db.buildMergedStateJson()
        }

        @JavascriptInterface
        fun saveSyncConfig(url: String, pin: String, deviceName: String): String {
            db.saveSyncConfig(url, pin, deviceName)
            return db.buildMergedStateJson()
        }

        @JavascriptInterface
        fun syncNow(mode: String) {
            triggerBackgroundSync(mode = mode.ifBlank { "auto" }, silent = false)
        }

        @JavascriptInterface
        fun checkUpdate(feedUrl: String) {
            val clean = feedUrl.trim()
            db.saveUpdateFeedUrl(clean)
            updateExecutor.execute {
                val st = AndroidUpdater.checkForUpdates(applicationContext, clean)
                pushUpdateStatusToUi(st)
            }
        }

        @JavascriptInterface
        fun confirmInstallUpdate() {
            val feed = db.getUpdateFeedUrl()
            updateExecutor.execute {
                AndroidUpdater.downloadAndInstall(this@MainActivity, feed) { st ->
                    pushUpdateStatusToUi(st)
                }
            }
        }
    }
}
