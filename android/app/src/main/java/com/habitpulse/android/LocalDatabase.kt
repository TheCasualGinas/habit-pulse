package com.habitpulse.android

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import android.os.Build
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale
import java.util.UUID
import kotlin.math.max
import kotlin.math.min

class LocalDatabase(private val appContext: Context) :
    SQLiteOpenHelper(appContext, "habit_pulse_android.db", null, 1) {

    private val prefs = appContext.getSharedPreferences("habit_pulse_prefs", Context.MODE_PRIVATE)
    private val dateFmt = SimpleDateFormat("yyyy-MM-dd", Locale.US)

    val deviceId: String
        get() {
            var id = prefs.getString("device_id", null)
            if (id.isNullOrBlank()) {
                id = "and-${UUID.randomUUID().toString().replace("-", "").take(10)}"
                prefs.edit().putString("device_id", id).apply()
            }
            return id
        }

    val deviceName: String
        get() {
            val custom = prefs.getString("device_name", null)
            if (!custom.isNullOrBlank()) return custom
            val manu = Build.MANUFACTURER?.trim().orEmpty()
            val model = Build.MODEL?.trim().orEmpty()
            return if (model.startsWith(manu, ignoreCase = true)) {
                model.ifBlank { "Android Phone" }
            } else {
                "$manu $model".trim().ifBlank { "Android Phone" }
            }
        }

    fun getHubUrl(): String = prefs.getString("hub_url", "") ?: ""
    fun getSyncPin(): String = prefs.getString("sync_pin", "") ?: ""
    fun getSyncthingUri(): String = prefs.getString("syncthing_uri", "") ?: ""
    fun getSyncthingLabel(): String = prefs.getString("syncthing_label", "") ?: ""
    fun getUpdateFeedUrl(): String = prefs.getString("update_feed_url", "TheCasualGinas/habit-pulse") ?: "TheCasualGinas/habit-pulse"
    fun getLastSyncTs(): Long = prefs.getLong("last_sync_ts", 0L)
    fun getLastSyncStatus(): String = prefs.getString("last_sync_status", "idle") ?: "idle"
    fun getLastSyncError(): String = prefs.getString("last_sync_error", "") ?: ""

    fun saveSyncthingFolder(uriStr: String, label: String) {
        prefs.edit()
            .putString("syncthing_uri", uriStr)
            .putString("syncthing_label", label)
            .apply()
    }

    fun clearSyncthingFolder() {
        prefs.edit()
            .remove("syncthing_uri")
            .remove("syncthing_label")
            .apply()
    }

    fun saveUpdateFeedUrl(url: String) {
        prefs.edit().putString("update_feed_url", url.trim()).apply()
    }

    fun saveSyncConfig(url: String, pin: String, customDeviceName: String = "") {
        val cleanUrl = url.trim().trimEnd('/')
        val editor = prefs.edit()
            .putString("hub_url", cleanUrl)
            .putString("sync_pin", pin.trim())
        if (customDeviceName.isNotBlank()) {
            editor.putString("device_name", customDeviceName.trim())
        }
        editor.apply()
    }

    fun saveSyncOutcome(ok: Boolean, errorMsg: String = "", pullJson: String? = null) {
        val editor = prefs.edit()
            .putString("last_sync_status", if (ok) "ok" else "error")
            .putString("last_sync_error", errorMsg)
        if (ok) {
            editor.putLong("last_sync_ts", System.currentTimeMillis() / 1000L)
        }
        if (pullJson != null) {
            editor.putString("remote_pull_json", pullJson)
        }
        editor.apply()
    }

    fun getCachedRemotePull(): JSONObject? {
        val raw = prefs.getString("remote_pull_json", null) ?: return null
        return try {
            JSONObject(raw)
        } catch (_: Exception) {
            null
        }
    }

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS local_sessions (
                sync_uid TEXT PRIMARY KEY,
                process_name TEXT NOT NULL,
                app_label TEXT NOT NULL,
                start_ts REAL NOT NULL,
                end_ts REAL NOT NULL,
                duration_sec REAL NOT NULL,
                date_str TEXT NOT NULL,
                end_reason TEXT NOT NULL
            )
            """.trimIndent()
        )
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_ls_date ON local_sessions(date_str)")
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_ls_proc ON local_sessions(process_name)")

        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS local_habits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sync_uid TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                process_name TEXT NOT NULL,
                basic_goal_sec INTEGER NOT NULL DEFAULT 120,
                daily_goal_sec INTEGER NOT NULL DEFAULT 1800,
                color TEXT NOT NULL DEFAULT '#10F5A0',
                icon TEXT NOT NULL DEFAULT '📱',
                start_date TEXT NOT NULL,
                created_at REAL NOT NULL
            )
            """.trimIndent()
        )
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        onCreate(db)
    }

    fun refreshLocalUsageFromSystem(daysBack: Int = 7): Int {
        val collected = UsageTracker.collectSessions(appContext, deviceId, daysBack)
        if (collected.isEmpty()) return 0

        val db = writableDatabase
        db.beginTransaction()
        try {
            for (s in collected) {
                val cv = ContentValues().apply {
                    put("sync_uid", s.syncUid)
                    put("process_name", s.processName)
                    put("app_label", s.appLabel)
                    put("start_ts", s.startTs)
                    put("end_ts", s.endTs)
                    put("duration_sec", s.durationSec)
                    put("date_str", s.dateStr)
                    put("end_reason", s.endReason)
                }
                db.insertWithOnConflict("local_sessions", null, cv, SQLiteDatabase.CONFLICT_REPLACE)
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
        return collected.size
    }

    fun createLocalHabit(payload: JSONObject): Long {
        val name = payload.optString("name", "").trim()
        val proc = payload.optString("process_name", "").trim()
        require(name.isNotEmpty() && proc.isNotEmpty()) { "Name and package name required" }

        val basicMin = max(1, payload.optInt("basic_goal_min", 2))
        val fullMin = max(basicMin, payload.optInt("daily_goal_min", 30))
        val color = payload.optString("color", "#10F5A0").ifBlank { "#10F5A0" }
        val icon = payload.optString("icon", "📱").ifBlank { "📱" }
        val startDate = payload.optString("start_date", "").ifBlank { todayString() }
        val uid = "$deviceId-h-${UUID.randomUUID().toString().replace("-", "").take(10)}"

        val cv = ContentValues().apply {
            put("sync_uid", uid)
            put("name", name)
            put("process_name", proc)
            put("basic_goal_sec", basicMin * 60)
            put("daily_goal_sec", fullMin * 60)
            put("color", color)
            put("icon", icon)
            put("start_date", startDate)
            put("created_at", System.currentTimeMillis() / 1000.0)
        }
        return writableDatabase.insert("local_habits", null, cv)
    }

    fun updateLocalHabit(id: Long, payload: JSONObject) {
        val basicMin = max(1, payload.optInt("basic_goal_min", 2))
        val fullMin = max(basicMin, payload.optInt("daily_goal_min", 30))
        val cv = ContentValues().apply {
            if (payload.has("name")) put("name", payload.optString("name").trim())
            if (payload.has("process_name")) put("process_name", payload.optString("process_name").trim())
            put("basic_goal_sec", basicMin * 60)
            put("daily_goal_sec", fullMin * 60)
            if (payload.has("color")) put("color", payload.optString("color", "#10F5A0"))
            if (payload.has("icon")) put("icon", payload.optString("icon", "📱"))
            if (payload.has("start_date")) put("start_date", payload.optString("start_date", todayString()))
        }
        writableDatabase.update("local_habits", cv, "id = ?", arrayOf(id.toString()))
    }

    fun deleteLocalHabit(id: Long) {
        writableDatabase.delete("local_habits", "id = ?", arrayOf(id.toString()))
    }

    fun todayString(): String = synchronized(dateFmt) { dateFmt.format(Date()) }

    private fun getLocalTodayTotalSec(todayStr: String): Double {
        readableDatabase.rawQuery(
            "SELECT SUM(duration_sec) FROM local_sessions WHERE date_str = ?",
            arrayOf(todayStr)
        ).use { c ->
            return if (c.moveToFirst()) c.getDouble(0) else 0.0
        }
    }

    private fun getLocalAllTimeSec(): Double {
        readableDatabase.rawQuery("SELECT SUM(duration_sec) FROM local_sessions", null).use { c ->
            return if (c.moveToFirst()) c.getDouble(0) else 0.0
        }
    }

    private fun getLocalLatestSession(): JSONObject? {
        readableDatabase.rawQuery(
            """
            SELECT process_name, app_label, start_ts, end_ts, duration_sec, end_reason
            FROM local_sessions
            ORDER BY end_ts DESC
            LIMIT 1
            """.trimIndent(),
            null
        ).use { c ->
            if (!c.moveToFirst()) return null
            return JSONObject().apply {
                put("process_name", c.getString(0))
                put("app_label", c.getString(1))
                put("start_ts", c.getDouble(2))
                put("end_ts", c.getDouble(3))
                put("duration_sec", c.getDouble(4))
                put("end_reason", c.getString(5))
            }
        }
    }

    fun getLocalSessionsForSync(daysBack: Int = 7): JSONArray {
        val cal = Calendar.getInstance().apply { add(Calendar.DAY_OF_YEAR, -daysBack) }
        val cutoff = synchronized(dateFmt) { dateFmt.format(cal.time) }
        val arr = JSONArray()
        readableDatabase.rawQuery(
            """
            SELECT sync_uid, process_name, app_label, start_ts, end_ts, duration_sec, date_str, end_reason
            FROM local_sessions
            WHERE date_str >= ?
            ORDER BY start_ts DESC
            LIMIT 400
            """.trimIndent(),
            arrayOf(cutoff)
        ).use { c ->
            while (c.moveToNext()) {
                arr.put(
                    JSONObject().apply {
                        put("sync_uid", c.getString(0))
                        put("process_name", c.getString(1))
                        put("window_title", c.getString(2))
                        put("app_label", c.getString(2))
                        put("start_ts", c.getDouble(3))
                        put("end_ts", c.getDouble(4))
                        put("duration_sec", c.getDouble(5))
                        put("date_str", c.getString(6))
                        put("end_reason", c.getString(7))
                    }
                )
            }
        }
        return arr
    }

    fun buildLocalSnapshotJson(): JSONObject {
        val todayStr = todayString()
        val localTodaySec = getLocalTodayTotalSec(todayStr)
        val localLatest = getLocalLatestSession()
        val localHabits = buildLocalHabitsWithProgress(todayStr)
        val localUsage = buildLocalTodayUsage(todayStr)
        val localSessions = getLocalSessionsForSync(daysBack = 7)

        val localHabitMap = HashMap<String, JSONObject>()
        for (i in 0 until localHabits.length()) {
            val h = localHabits.getJSONObject(i)
            localHabitMap[h.getString("process_name").lowercase(Locale.US)] = h
        }
        val localHabitSessions = JSONArray()
        for (i in 0 until localSessions.length()) {
            val s = localSessions.getJSONObject(i)
            val matched = localHabitMap[s.optString("process_name").lowercase(Locale.US)]
            if (matched != null) {
                val copy = JSONObject(s.toString()).apply {
                    put("device_id", deviceId)
                    put("device_name", deviceName)
                    put("platform", "android")
                    put("habit_name", matched.getString("name"))
                    put("habit_icon", matched.getString("icon"))
                    put("habit_color", matched.getString("color"))
                }
                localHabitSessions.put(copy)
            }
        }

        val nowSec = System.currentTimeMillis() / 1000.0
        return JSONObject().apply {
            put("schema_version", 2)
            put("updated_at", nowSec)
            put(
                "device",
                JSONObject().apply {
                    put("device_id", deviceId)
                    put("device_name", deviceName)
                    put("platform", "android")
                    put("active_app", localLatest?.optString("app_label", "") ?: "")
                    put("active_title", localLatest?.optString("process_name", "") ?: "")
                    put("today_total_sec", Math.round(localTodaySec * 10.0) / 10.0)
                    put("habits_count", localHabits.length())
                    put("last_seen", nowSec)
                }
            )
            put("habits", localHabits)
            put("today_usage", localUsage)
            put("sessions", localSessions)
            put("habit_sessions", localHabitSessions)
            put("habits_full_sync", true)
        }
    }

    fun getLocalHabitsForSync(): JSONArray {
        val arr = JSONArray()
        readableDatabase.rawQuery(
            """
            SELECT sync_uid, name, process_name, basic_goal_sec, daily_goal_sec, color, icon, start_date, created_at
            FROM local_habits
            ORDER BY created_at ASC
            """.trimIndent(),
            null
        ).use { c ->
            while (c.moveToNext()) {
                arr.put(
                    JSONObject().apply {
                        put("sync_uid", c.getString(0))
                        put("name", c.getString(1))
                        put("process_name", c.getString(2))
                        put("basic_goal_sec", c.getInt(3))
                        put("daily_goal_sec", c.getInt(4))
                        put("color", c.getString(5))
                        put("icon", c.getString(6))
                        put("start_date", c.getString(7))
                        put("created_at", c.getDouble(8))
                    }
                )
            }
        }
        return arr
    }

    private fun buildLocalHabitsWithProgress(todayStr: String): JSONArray {
        val out = JSONArray()
        val todayDate = synchronized(dateFmt) { dateFmt.parse(todayStr) } ?: Date()
        val db = readableDatabase

        db.rawQuery(
            """
            SELECT id, sync_uid, name, process_name, basic_goal_sec, daily_goal_sec, color, icon, start_date, created_at
            FROM local_habits
            ORDER BY created_at ASC
            """.trimIndent(),
            null
        ).use { hc ->
            while (hc.moveToNext()) {
                val hid = hc.getLong(0)
                val syncUid = hc.getString(1)
                val name = hc.getString(2)
                val proc = hc.getString(3)
                val basicGoal = max(30, hc.getInt(4))
                val fullGoal = max(basicGoal, hc.getInt(5))
                val color = hc.getString(6)
                val icon = hc.getString(7)
                val startDateStr = hc.getString(8)

                val startDate = try {
                    synchronized(dateFmt) { dateFmt.parse(startDateStr) } ?: todayDate
                } catch (_: Exception) {
                    todayDate
                }

                val calStart = Calendar.getInstance().apply {
                    time = startDate
                    set(Calendar.HOUR_OF_DAY, 0); set(Calendar.MINUTE, 0)
                    set(Calendar.SECOND, 0); set(Calendar.MILLISECOND, 0)
                }
                val calToday = Calendar.getInstance().apply {
                    time = todayDate
                    set(Calendar.HOUR_OF_DAY, 0); set(Calendar.MINUTE, 0)
                    set(Calendar.SECOND, 0); set(Calendar.MILLISECOND, 0)
                }
                val diffDays = ((calToday.timeInMillis - calStart.timeInMillis) / 86400000L).toInt()
                val cycleDayToday = max(1, diffDays + 1)
                val inPhase1 = cycleDayToday <= 14

                val endCal = (calStart.clone() as Calendar).apply { add(Calendar.DAY_OF_YEAR, 29) }
                val startS = synchronized(dateFmt) { dateFmt.format(calStart.time) }
                val endS = synchronized(dateFmt) { dateFmt.format(endCal.time) }

                val dailyMap = HashMap<String, Double>()
                db.rawQuery(
                    """
                    SELECT date_str, SUM(duration_sec)
                    FROM local_sessions
                    WHERE LOWER(process_name) = LOWER(?) AND date_str >= ? AND date_str <= ?
                    GROUP BY date_str
                    """.trimIndent(),
                    arrayOf(proc, startS, endS)
                ).use { sc ->
                    while (sc.moveToNext()) {
                        dailyMap[sc.getString(0)] = sc.getDouble(1)
                    }
                }

                val todaySec = dailyMap[todayStr] ?: run {
                    db.rawQuery(
                        "SELECT SUM(duration_sec) FROM local_sessions WHERE LOWER(process_name) = LOWER(?) AND date_str = ?",
                        arrayOf(proc, todayStr)
                    ).use { tc -> if (tc.moveToFirst()) tc.getDouble(0) else 0.0 }
                }

                val allSec = db.rawQuery(
                    "SELECT SUM(duration_sec) FROM local_sessions WHERE LOWER(process_name) = LOWER(?)",
                    arrayOf(proc)
                ).use { ac -> if (ac.moveToFirst()) ac.getDouble(0) else 0.0 }

                val daysArr = JSONArray()
                var completedDays = 0
                var maxedDays = 0
                var day14Completed = false

                for (i in 0 until 30) {
                    val dayNum = i + 1
                    val dCal = (calStart.clone() as Calendar).apply { add(Calendar.DAY_OF_YEAR, i) }
                    val dStr = synchronized(dateFmt) { dateFmt.format(dCal.time) }
                    val sec = dailyMap[dStr] ?: 0.0
                    val dayGoal = if (dayNum <= 14) basicGoal else fullGoal
                    val pct = min(100.0, (sec / dayGoal) * 100.0)
                    val completed = sec >= dayGoal
                    val fullCompleted = sec >= fullGoal
                    if (completed) completedDays++
                    if (fullCompleted) maxedDays++
                    if (dayNum == 14) day14Completed = completed

                    daysArr.put(
                        JSONObject().apply {
                            put("day_num", dayNum)
                            put("date_str", dStr)
                            put("seconds", Math.round(sec * 10.0) / 10.0)
                            put("goal_sec", dayGoal)
                            put("pct", Math.round(pct * 10.0) / 10.0)
                            put("completed", completed)
                            put("full_completed", fullCompleted)
                            put("phase", if (dayNum <= 14) 1 else 2)
                            put("is_today", dStr == todayStr)
                            put("is_future", dCal.after(calToday))
                            put("is_milestone_14", dayNum == 14)
                        }
                    )
                }

                // Streak calculation
                var streak = 0
                val checkCal = calToday.clone() as Calendar
                val todayReq = if (inPhase1) basicGoal else fullGoal
                if (todaySec < todayReq) {
                    checkCal.add(Calendar.DAY_OF_YEAR, -1)
                }
                while (!checkCal.before(calStart)) {
                    val cStr = synchronized(dateFmt) { dateFmt.format(checkCal.time) }
                    val dIdx = ((checkCal.timeInMillis - calStart.timeInMillis) / 86400000L).toInt() + 1
                    val req = if (dIdx <= 14) basicGoal else fullGoal
                    if ((dailyMap[cStr] ?: 0.0) >= req) {
                        streak++
                        checkCal.add(Calendar.DAY_OF_YEAR, -1)
                    } else {
                        break
                    }
                }

                val habitFormed = completedDays >= 14 || day14Completed
                val xp = (allSec / 6.0).toInt() + completedDays * 150 + maxedDays * 100
                val level = max(1, (xp / 500) + 1)

                val todayBasicDone = todaySec >= basicGoal
                val todayFullDone = todaySec >= fullGoal
                val todayCompleted = todaySec >= todayReq
                val inBonusStage = inPhase1 && todayBasicDone && fullGoal > basicGoal
                val basicPct = min(100.0, (todaySec / basicGoal) * 100.0)
                val fullPct = min(100.0, (todaySec / fullGoal) * 100.0)
                val activeBarPct = if (inBonusStage || !inPhase1) fullPct else basicPct

                out.put(
                    JSONObject().apply {
                        put("id", hid)
                        put("sync_uid", syncUid)
                        put("device_id", deviceId)
                        put("device_name", deviceName)
                        put("platform", "android")
                        put("is_local_device", true)
                        put("name", name)
                        put("process_name", proc)
                        put("basic_goal_sec", basicGoal)
                        put("daily_goal_sec", fullGoal)
                        put("color", color)
                        put("icon", icon)
                        put("start_date", startDateStr)
                        put("cycle_day_today", cycleDayToday)
                        put("in_phase_1", inPhase1)
                        put("today_sec", Math.round(todaySec * 10.0) / 10.0)
                        put("today_pct", Math.round(activeBarPct * 100.0) / 100.0)
                        put("today_basic_done", todayBasicDone)
                        put("today_full_done", todayFullDone)
                        put("today_completed", todayCompleted)
                        put("in_bonus_stage", inBonusStage)
                        put("completed_days", completedDays)
                        put("streak", streak)
                        put("habit_formed", habitFormed)
                        put("day14_completed", day14Completed)
                        put("xp", xp)
                        put("level", level)
                        put("is_running", false)
                        put("days", daysArr)
                    }
                )
            }
        }
        return out
    }

    private fun buildLocalTodayUsage(todayStr: String): JSONArray {
        val arr = JSONArray()
        readableDatabase.rawQuery(
            """
            SELECT process_name, MAX(app_label), SUM(duration_sec), COUNT(*), MAX(end_ts)
            FROM local_sessions
            WHERE date_str = ?
            GROUP BY LOWER(process_name)
            ORDER BY SUM(duration_sec) DESC
            """.trimIndent(),
            arrayOf(todayStr)
        ).use { c ->
            while (c.moveToNext()) {
                arr.put(
                    JSONObject().apply {
                        put("device_id", deviceId)
                        put("device_name", deviceName)
                        put("platform", "android")
                        put("process_name", c.getString(0))
                        put("sample_title", c.getString(1))
                        put("total_sec", Math.round(c.getDouble(2) * 10.0) / 10.0)
                        put("session_count", c.getInt(3))
                        put("last_seen", c.getDouble(4))
                    }
                )
            }
        }
        return arr
    }

    private fun buildLocalTodaySessions(todayStr: String): JSONArray {
        val arr = JSONArray()
        readableDatabase.rawQuery(
            """
            SELECT sync_uid, process_name, app_label, start_ts, end_ts, duration_sec, date_str, end_reason
            FROM local_sessions
            WHERE date_str = ?
            ORDER BY start_ts DESC
            LIMIT 120
            """.trimIndent(),
            arrayOf(todayStr)
        ).use { c ->
            while (c.moveToNext()) {
                arr.put(
                    JSONObject().apply {
                        put("id", c.getString(0))
                        put("device_id", deviceId)
                        put("device_name", deviceName)
                        put("platform", "android")
                        put("process_name", c.getString(1))
                        put("window_title", c.getString(2))
                        put("start_ts", c.getDouble(3))
                        put("end_ts", c.getDouble(4))
                        put("duration_sec", Math.round(c.getDouble(5) * 10.0) / 10.0)
                        put("date_str", c.getString(6))
                        put("end_reason", c.getString(7))
                    }
                )
            }
        }
        return arr
    }

    /**
     * Merges THIS Android device's live SQLite/UsageStats data with all OTHER devices
     * cached from the Windows Sync Hub (or cloud server).
     */
    fun buildMergedStateJson(): String {
        val todayStr = todayString()
        val hasPerm = UsageTracker.hasUsagePermission(appContext)
        val localTodaySec = getLocalTodayTotalSec(todayStr)
        val localAllSec = getLocalAllTimeSec()
        val localLatest = getLocalLatestSession()
        val localHabits = buildLocalHabitsWithProgress(todayStr)
        val localUsage = buildLocalTodayUsage(todayStr)
        val localSessions = buildLocalTodaySessions(todayStr)

        // Build Habit sessions for local device by matching local habits
        val localHabitMap = HashMap<String, JSONObject>()
        for (i in 0 until localHabits.length()) {
            val h = localHabits.getJSONObject(i)
            localHabitMap[h.getString("process_name").lowercase(Locale.US)] = h
        }
        val mergedHabitSessions = JSONArray()
        for (i in 0 until localSessions.length()) {
            val s = localSessions.getJSONObject(i)
            val matched = localHabitMap[s.getString("process_name").lowercase(Locale.US)]
            if (matched != null) {
                val copy = JSONObject(s.toString()).apply {
                    put("habit_name", matched.getString("name"))
                    put("habit_icon", matched.getString("icon"))
                    put("habit_color", matched.getString("color"))
                }
                mergedHabitSessions.put(copy)
            }
        }

        // Devices list: Always put THIS Android device first
        val devicesArr = JSONArray()
        devicesArr.put(
            JSONObject().apply {
                put("device_id", deviceId)
                put("device_name", deviceName)
                put("platform", "android")
                put("is_local", true)
                put("is_online", true)
                put("today_total_sec", Math.round(localTodaySec * 10.0) / 10.0)
                put("habits_count", localHabits.length())
                put("active_app", localLatest?.optString("app_label", "") ?: "")
                put("last_seen", System.currentTimeMillis() / 1000.0)
            }
        )

        val mergedHabits = JSONArray()
        for (i in 0 until localHabits.length()) mergedHabits.put(localHabits.getJSONObject(i))

        val mergedUsage = JSONArray()
        for (i in 0 until localUsage.length()) mergedUsage.put(localUsage.getJSONObject(i))

        val mergedSessions = JSONArray()
        for (i in 0 until localSessions.length()) mergedSessions.put(localSessions.getJSONObject(i))

        var otherDevicesTodaySec = 0.0

        // Merge cached OTHER devices (Windows PC, other phones...) from last sync pull
        val remote = getCachedRemotePull()
        if (remote != null) {
            val remDevices = remote.optJSONArray("devices") ?: JSONArray()
            for (i in 0 until remDevices.length()) {
                val d = remDevices.getJSONObject(i)
                if (d.optString("device_id") == deviceId) continue
                val copy = JSONObject(d.toString()).apply { put("is_local", false) }
                devicesArr.put(copy)
                otherDevicesTodaySec += d.optDouble("today_total_sec", 0.0)
            }

            val remHabits = remote.optJSONArray("habits") ?: JSONArray()
            for (i in 0 until remHabits.length()) {
                val h = remHabits.getJSONObject(i)
                if (h.optString("device_id") == deviceId) continue
                val copy = JSONObject(h.toString()).apply { put("is_local_device", false) }
                mergedHabits.put(copy)
            }

            val remUsage = remote.optJSONArray("today_usage") ?: JSONArray()
            for (i in 0 until remUsage.length()) {
                val u = remUsage.getJSONObject(i)
                if (u.optString("device_id") == deviceId) continue
                mergedUsage.put(u)
            }

            val remSessions = remote.optJSONArray("sessions") ?: JSONArray()
            for (i in 0 until remSessions.length()) {
                val s = remSessions.getJSONObject(i)
                if (s.optString("device_id") == deviceId) continue
                mergedSessions.put(s)
            }

            val remHabitSessions = remote.optJSONArray("habit_sessions") ?: JSONArray()
            for (i in 0 until remHabitSessions.length()) {
                val hs = remHabitSessions.getJSONObject(i)
                if (hs.optString("device_id") == deviceId) continue
                mergedHabitSessions.put(hs)
            }
        }

        // Player totals across all devices
        var totalXp = (localAllSec / 30.0).toInt()
        for (i in 0 until mergedHabits.length()) {
            totalXp += mergedHabits.getJSONObject(i).optInt("xp", 0)
        }
        val level = max(1, (totalXp / 1000) + 1)
        val levelXp = totalXp % 1000

        val appVer = try {
            appContext.packageManager.getPackageInfo(appContext.packageName, 0).versionName ?: "1.2.0"
        } catch (_: Exception) {
            "1.2.0"
        }

        return JSONObject().apply {
            put("app_version", appVer)
            put("today_str", todayStr)
            put("local_device_id", deviceId)
            put("local_device_name", deviceName)
            put("has_usage_permission", hasPerm)
            put("devices", devicesArr)
            put("habits", mergedHabits)
            put("today_usage", mergedUsage)
            put("sessions", mergedSessions)
            put("habit_sessions", mergedHabitSessions)
            put(
                "player",
                JSONObject().apply {
                    put("level", level)
                    put("total_xp", totalXp)
                    put("level_xp", levelXp)
                    put("level_xp_max", 1000)
                    put("today_total_sec", Math.round((localTodaySec + otherDevicesTodaySec) * 10.0) / 10.0)
                    put("local_today_sec", Math.round(localTodaySec * 10.0) / 10.0)
                }
            )
            put(
                "sync",
                JSONObject().apply {
                    put("hub_url", getHubUrl())
                    put("sync_pin", getSyncPin())
                    put("syncthing_uri", getSyncthingUri())
                    put("syncthing_label", getSyncthingLabel())
                    put("last_sync_ts", getLastSyncTs())
                    put("status", getLastSyncStatus())
                    put("error", getLastSyncError())
                }
            )
            put("update", AndroidUpdater.getStatusJson(appContext, getUpdateFeedUrl()))
        }.toString()
    }
}
