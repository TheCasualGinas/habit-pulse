package com.habitpulse.android

import android.content.Context
import android.net.Uri
import androidx.documentfile.provider.DocumentFile
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL

data class SyncResult(
    val ok: Boolean,
    val message: String,
    val devicesCount: Int = 1
)

object SyncManager {

    private fun safeFileName(deviceId: String): String {
        val clean = deviceId.filter { it.isLetterOrDigit() || it == '-' || it == '_' }.take(64)
        return if (clean.isNotBlank()) "$clean.json" else "android-device.json"
    }

    /**
     * Cross-network conflict-free sync via Syncthing (or Google Drive / Nextcloud folder)
     * using Android Storage Access Framework (SAF).
     * Each device writes ONLY its own devices/<device_id>.json and reads other devices' JSON files.
     */
    fun syncFolderNow(context: Context): SyncResult {
        val db = LocalDatabase(context.applicationContext)
        db.refreshLocalUsageFromSystem(daysBack = 7)

        val uriStr = db.getSyncthingUri().trim()
        if (uriStr.isBlank()) {
            val msg = "Chưa chọn thư mục Syncthing."
            db.saveSyncOutcome(false, msg)
            return SyncResult(false, msg)
        }

        return try {
            val treeUri = Uri.parse(uriStr)
            val rootDir = DocumentFile.fromTreeUri(context.applicationContext, treeUri)
                ?: throw IllegalStateException("Không truy cập được thư mục Syncthing. Hãy chọn lại thư mục.")

            val devicesDir = rootDir.findFile("devices")?.takeIf { it.isDirectory }
                ?: rootDir.createDirectory("devices")
                ?: throw IllegalStateException("Không tạo được thư mục con 'devices'.")

            // 1. Write THIS Android device's own JSON snapshot
            val myFileName = safeFileName(db.deviceId)
            val mySnapshot = db.buildLocalSnapshotJson()

            val existingMine = devicesDir.findFile(myFileName)
            val targetDoc = existingMine
                ?: devicesDir.createFile("application/json", myFileName)
                ?: throw IllegalStateException("Không tạo được tệp $myFileName.")

            context.contentResolver.openOutputStream(targetDoc.uri, "wt")?.use { os ->
                os.write(mySnapshot.toString().toByteArray(Charsets.UTF_8))
                os.flush()
            } ?: throw IllegalStateException("Không mở được luồng ghi tệp $myFileName.")

            // 2. Read ALL OTHER devices' JSON files synced by Syncthing
            val devicesArr = JSONArray()
            val habitsArr = JSONArray()
            val usageArr = JSONArray()
            val sessionsArr = JSONArray()
            val habitSessionsArr = JSONArray()
            val nowSec = System.currentTimeMillis() / 1000.0
            var otherCount = 0

            for (doc in devicesDir.listFiles()) {
                val name = doc.name ?: continue
                if (!doc.isFile || !name.endsWith(".json", ignoreCase = true)) continue
                if (name.startsWith(".") || name.contains("sync-conflict", ignoreCase = true)) continue
                if (name.equals(myFileName, ignoreCase = true)) continue

                try {
                    val raw = context.contentResolver.openInputStream(doc.uri)?.use { ins ->
                        BufferedReader(InputStreamReader(ins, Charsets.UTF_8)).readText()
                    } ?: continue
                    val snap = JSONObject(raw)
                    val dev = snap.optJSONObject("device") ?: continue
                    val remId = dev.optString("device_id", "")
                    if (remId.isBlank() || remId == db.deviceId) continue

                    val lastSeen = dev.optDouble("last_seen", snap.optDouble("updated_at", 0.0))
                    val devCopy = JSONObject(dev.toString()).apply {
                        put("is_local", false)
                        put("is_online", (nowSec - lastSeen) < 300.0)
                    }
                    devicesArr.put(devCopy)
                    otherCount++

                    val remHabits = snap.optJSONArray("habits")
                    if (remHabits != null) {
                        for (i in 0 until remHabits.length()) {
                            habitsArr.put(remHabits.getJSONObject(i))
                        }
                    }
                    val remUsage = snap.optJSONArray("today_usage")
                    if (remUsage != null) {
                        for (i in 0 until remUsage.length()) {
                            usageArr.put(remUsage.getJSONObject(i))
                        }
                    }
                    val remSessions = snap.optJSONArray("sessions")
                    if (remSessions != null) {
                        for (i in 0 until remSessions.length()) {
                            sessionsArr.put(remSessions.getJSONObject(i))
                        }
                    }
                    val remHabitSessions = snap.optJSONArray("habit_sessions")
                    if (remHabitSessions != null) {
                        for (i in 0 until remHabitSessions.length()) {
                            habitSessionsArr.put(remHabitSessions.getJSONObject(i))
                        }
                    }
                } catch (_: Exception) {
                    // Ignore partially-synced remote files on this pass
                }
            }

            val pullBundle = JSONObject().apply {
                put("server_mode", "syncthing_folder")
                put("server_ts", nowSec)
                put("devices", devicesArr)
                put("habits", habitsArr)
                put("today_usage", usageArr)
                put("sessions", sessionsArr)
                put("habit_sessions", habitSessionsArr)
            }

            db.saveSyncOutcome(true, "", pullBundle.toString())
            val msg = "Syncthing OK — đã ghi máy này & đọc $otherCount thiết bị khác"
            SyncResult(true, msg, otherCount + 1)
        } catch (exc: Exception) {
            val msg = "Lỗi Syncthing: ${exc.localizedMessage ?: exc.javaClass.simpleName}"
            db.saveSyncOutcome(false, msg)
            SyncResult(false, msg)
        }
    }

    /**
     * Cross-network sync via Cloud Relay Server (or Tailscale / LAN Windows Hub).
     */
    fun syncServerNow(context: Context): SyncResult {
        val db = LocalDatabase(context.applicationContext)
        db.refreshLocalUsageFromSystem(daysBack = 7)

        val hubUrl = db.getHubUrl().trim().trimEnd('/')
        val pin = db.getSyncPin().trim()

        if (hubUrl.isBlank()) {
            val msg = "Chưa nhập Cloud / Server URL."
            db.saveSyncOutcome(false, msg)
            return SyncResult(false, msg)
        }

        val base = if (hubUrl.startsWith("http://") || hubUrl.startsWith("https://")) {
            hubUrl
        } else {
            "https://$hubUrl"
        }
        val endpoint = if (base.endsWith("/api/sync/push")) base else "$base/api/sync/push"

        return try {
            val payload = db.buildLocalSnapshotJson()

            val conn = (URL(endpoint).openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                connectTimeout = 10000
                readTimeout = 15000
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
                if (pin.isNotBlank()) {
                    setRequestProperty("X-Sync-Pin", pin)
                }
            }

            OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { writer ->
                writer.write(payload.toString())
                writer.flush()
            }

            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val responseText = if (stream != null) {
                BufferedReader(InputStreamReader(stream, Charsets.UTF_8)).use { it.readText() }
            } else {
                ""
            }
            conn.disconnect()

            if (code !in 200..299) {
                val errDetail = try {
                    JSONObject(responseText).optString("error", "HTTP $code")
                } catch (_: Exception) {
                    "HTTP $code"
                }
                val msg = "Cloud/Server Sync thất bại: $errDetail"
                db.saveSyncOutcome(false, msg)
                return SyncResult(false, msg)
            }

            val json = JSONObject(responseText)
            val pull = json.optJSONObject("pull")
            if (pull != null) {
                db.saveSyncOutcome(true, "", pull.toString())
                val count = pull.optJSONArray("devices")?.length() ?: 1
                SyncResult(true, "Đã đồng bộ Server thành công ($count thiết bị)", count)
            } else {
                db.saveSyncOutcome(true, "")
                SyncResult(true, "Đã đồng bộ Server thành công")
            }
        } catch (exc: Exception) {
            val msg = "Không kết nối được Server: ${exc.localizedMessage ?: exc.javaClass.simpleName}"
            db.saveSyncOutcome(false, msg)
            SyncResult(false, msg)
        }
    }

    fun syncNow(context: Context, mode: String = "auto"): SyncResult {
        val db = LocalDatabase(context.applicationContext)
        return when (mode.lowercase()) {
            "folder", "syncthing" -> syncFolderNow(context)
            "server", "cloud" -> syncServerNow(context)
            else -> {
                val hasFolder = db.getSyncthingUri().isNotBlank()
                val hasServer = db.getHubUrl().isNotBlank()
                when {
                    hasFolder -> syncFolderNow(context)
                    hasServer -> syncServerNow(context)
                    else -> SyncResult(false, "Hãy chọn thư mục Syncthing hoặc nhập Cloud Server URL.")
                }
            }
        }
    }
}
