package com.habitpulse.android

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import org.json.JSONObject
import java.io.BufferedReader
import java.io.File
import java.io.FileOutputStream
import java.io.InputStreamReader
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

object AndroidUpdater {

    @Volatile private var status: String = "idle" // idle | checking | available | up_to_date | downloading | verifying | ready_to_install | error
    @Volatile private var latestVersion: String = ""
    @Volatile private var releaseNotes: String = ""
    @Volatile private var downloadUrl: String = ""
    @Volatile private var expectedSha256: String = ""
    @Volatile private var progressPct: Int = 0
    @Volatile private var downloadedBytes: Long = 0L
    @Volatile private var totalBytes: Long = 0L
    @Volatile private var errorMessage: String = ""
    @Volatile private var pendingApkFile: File? = null

    fun getCurrentVersion(context: Context): String {
        return try {
            context.packageManager.getPackageInfo(context.packageName, 0).versionName ?: "1.2.0"
        } catch (_: Exception) {
            "1.2.0"
        }
    }

    private fun parseVersion(ver: String): List<Int> {
        val cleaned = ver.trim().replace(Regex("^[^0-9]*"), "")
        val nums = cleaned.split(Regex("[^0-9]+")).mapNotNull { it.toIntOrNull() }.toMutableList()
        while (nums.size < 3) nums.add(0)
        return nums.take(4)
    }

    private fun isNewer(remote: String, local: String): Boolean {
        val r = parseVersion(remote)
        val l = parseVersion(local)
        for (i in 0 until minOf(r.size, l.size)) {
            if (r[i] != l[i]) return r[i] > l[i]
        }
        return false
    }

    private fun normalizeFeedUrl(raw: String): String {
        val trimmed = raw.trim()
        if (trimmed.isEmpty()) return ""
        if (Regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$").matches(trimmed)) {
            return "https://api.github.com/repos/$trimmed/releases/latest"
        }
        return trimmed
    }

    fun getStatusJson(context: Context, feedUrl: String): JSONObject {
        val cur = getCurrentVersion(context)
        return JSONObject().apply {
            put("current_version", cur)
            put("status", status)
            put("latest_version", latestVersion.ifBlank { cur })
            put("release_notes", releaseNotes)
            put("download_url", downloadUrl)
            put("progress_pct", progressPct)
            put("downloaded_bytes", downloadedBytes)
            put("total_bytes", totalBytes)
            put("error", errorMessage)
            put("feed_url", feedUrl)
        }
    }

    fun checkForUpdates(context: Context, rawFeedUrl: String): JSONObject {
        val cur = getCurrentVersion(context)
        val url = normalizeFeedUrl(rawFeedUrl)
        if (url.isBlank()) {
            status = "error"
            errorMessage = "Chưa nhập nguồn cập nhật (GitHub 'user/repo' hoặc URL manifest-android.json)."
            return getStatusJson(context, rawFeedUrl)
        }

        status = "checking"
        errorMessage = ""
        progressPct = 0

        try {
            val conn = (URL(url).openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = 10000
                readTimeout = 12000
                setRequestProperty("User-Agent", "HabitPulseAndroid/$cur")
                setRequestProperty("Accept", "application/vnd.github+json, application/json")
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val raw = if (stream != null) {
                BufferedReader(InputStreamReader(stream, Charsets.UTF_8)).use { it.readText() }
            } else {
                ""
            }
            conn.disconnect()
            if (code !in 200..299) {
                throw IllegalStateException("HTTP $code")
            }

            val json = JSONObject(raw)
            var remVer = ""
            var notes = ""
            var dlUrl = ""
            var sha = ""

            if (json.has("tag_name") && json.has("assets")) {
                // GitHub Releases API
                remVer = json.optString("tag_name", "").trimStart('v', 'V').trim()
                notes = json.optString("body", "").trim()
                val assets = json.optJSONArray("assets")
                if (assets != null) {
                    for (i in 0 until assets.length()) {
                        val a = assets.getJSONObject(i)
                        val name = a.optString("name", "").lowercase()
                        if (name.endsWith(".apk")) {
                            dlUrl = a.optString("browser_download_url", "")
                            break
                        }
                    }
                }
            } else {
                // Standard manifest-android.json
                remVer = json.optString("version", "").trimStart('v', 'V').trim()
                notes = json.optString("notes", json.optString("changelog", "")).trim()
                dlUrl = json.optString("download_url", json.optString("apk_url", "")).trim()
                sha = json.optString("sha256", "").trim().lowercase()
            }

            if (remVer.isBlank()) {
                throw IllegalStateException("Manifest không có trường 'version' hợp lệ.")
            }

            latestVersion = remVer
            releaseNotes = notes.ifBlank { "Phiên bản mới v$remVer đã sẵn sàng cài đặt." }
            downloadUrl = dlUrl
            expectedSha256 = sha

            status = if (isNewer(remVer, cur)) "available" else "up_to_date"
            errorMessage = ""
        } catch (exc: Exception) {
            status = "error"
            errorMessage = "Lỗi kiểm tra cập nhật: ${exc.localizedMessage ?: exc.javaClass.simpleName}"
        }

        return getStatusJson(context, rawFeedUrl)
    }

    /**
     * Downloads the APK with live progress callbacks, verifies optional SHA-256,
     * then launches the Android package installer (only after user confirmation!).
     */
    fun downloadAndInstall(
        context: Context,
        feedUrl: String,
        onProgress: (JSONObject) -> Unit
    ) {
        val url = downloadUrl.trim()
        if (url.isBlank()) {
            status = "error"
            errorMessage = "Không tìm thấy link file .apk trong bản phát hành."
            onProgress(getStatusJson(context, feedUrl))
            return
        }

        status = "downloading"
        progressPct = 0
        downloadedBytes = 0L
        totalBytes = 0L
        errorMessage = ""
        onProgress(getStatusJson(context, feedUrl))

        try {
            val updatesDir = File(context.cacheDir, "updates").apply { mkdirs() }
            // Clean older downloaded APKs
            updatesDir.listFiles()?.forEach { it.delete() }
            val destApk = File(updatesDir, "HabitPulse-Android-$latestVersion.apk")

            val conn = (URL(url).openConnection() as HttpURLConnection).apply {
                instanceFollowRedirects = true
                connectTimeout = 15000
                readTimeout = 45000
                setRequestProperty("User-Agent", "HabitPulseAndroid/${getCurrentVersion(context)}")
            }
            val code = conn.responseCode
            if (code !in 200..299) {
                conn.disconnect()
                throw IllegalStateException("Không tải được APK (HTTP $code)")
            }

            val total = conn.contentLengthLong.coerceAtLeast(0L)
            totalBytes = total
            val digest = MessageDigest.getInstance("SHA-256")
            var lastEmit = 0L

            conn.inputStream.use { input ->
                FileOutputStream(destApk).use { out ->
                    val buf = ByteArray(32768)
                    var read: Int
                    var acc = 0L
                    while (input.read(buf).also { read = it } != -1) {
                        out.write(buf, 0, read)
                        digest.update(buf, 0, read)
                        acc += read
                        downloadedBytes = acc
                        progressPct = if (total > 0L) ((acc * 100L) / total).toInt().coerceIn(0, 99) else 50
                        val now = System.currentTimeMillis()
                        if (now - lastEmit > 250L) {
                            lastEmit = now
                            onProgress(getStatusJson(context, feedUrl))
                        }
                    }
                    out.flush()
                }
            }
            conn.disconnect()

            status = "verifying"
            progressPct = 100
            onProgress(getStatusJson(context, feedUrl))

            if (expectedSha256.isNotBlank()) {
                val actualSha = digest.digest().joinToString("") { "%02x".format(it) }.lowercase()
                if (actualSha != expectedSha256) {
                    destApk.delete()
                    throw IllegalStateException("Mã kiểm tra SHA-256 không khớp — hủy cài đặt.")
                }
            }

            pendingApkFile = destApk
            status = "ready_to_install"
            onProgress(getStatusJson(context, feedUrl))
            launchApkInstaller(context, destApk)
        } catch (exc: Exception) {
            status = "error"
            errorMessage = "Tải/cài cập nhật thất bại: ${exc.localizedMessage ?: exc.javaClass.simpleName}"
            onProgress(getStatusJson(context, feedUrl))
        }
    }

    fun resumePendingInstallIfPermitted(context: Context) {
        val apk = pendingApkFile ?: return
        if (!apk.exists()) {
            pendingApkFile = null
            return
        }
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O || context.packageManager.canRequestPackageInstalls()) {
            pendingApkFile = null
            launchApkInstaller(context, apk)
        }
    }

    private fun launchApkInstaller(context: Context, apkFile: File) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O &&
            !context.packageManager.canRequestPackageInstalls()
        ) {
            val permIntent = Intent(
                Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                Uri.parse("package:${context.packageName}")
            ).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(permIntent)
            return
        }

        val uri = FileProvider.getUriForFile(
            context,
            "${context.packageName}.fileprovider",
            apkFile
        )
        val installIntent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        context.startActivity(installIntent)
    }
}
