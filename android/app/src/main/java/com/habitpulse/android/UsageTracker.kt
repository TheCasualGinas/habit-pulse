package com.habitpulse.android

import android.app.AppOpsManager
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Process
import android.provider.Settings
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

data class AppSessionRecord(
    val syncUid: String,
    val processName: String,
    val appLabel: String,
    val startTs: Double,
    val endTs: Double,
    val durationSec: Double,
    val dateStr: String,
    val endReason: String
)

data class InstalledAppItem(
    val packageName: String,
    val appLabel: String
)

object UsageTracker {

    private val dateFmt = SimpleDateFormat("yyyy-MM-dd", Locale.US)

    private val ignoredPackages = setOf(
        "android",
        "com.android.systemui",
        "com.android.launcher",
        "com.android.launcher3",
        "com.google.android.apps.nexuslauncher",
        "com.sec.android.app.launcher",
        "com.miui.home",
        "com.oppo.launcher",
        "com.bbk.launcher2",
        "com.huawei.android.launcher",
        "com.android.permissioncontroller",
        "com.google.android.permissioncontroller"
    )

    fun hasUsagePermission(context: Context): Boolean {
        val appOps = context.getSystemService(Context.APP_OPS_SERVICE) as? AppOpsManager ?: return false
        val mode = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            appOps.unsafeCheckOpNoThrow(
                AppOpsManager.OPSTR_GET_USAGE_STATS,
                Process.myUid(),
                context.packageName
            )
        } else {
            @Suppress("DEPRECATION")
            appOps.checkOpNoThrow(
                AppOpsManager.OPSTR_GET_USAGE_STATS,
                Process.myUid(),
                context.packageName
            )
        }
        return mode == AppOpsManager.MODE_ALLOWED
    }

    fun openUsageAccessSettings(context: Context) {
        try {
            val intent = Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS).apply {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    data = Uri.parse("package:${context.packageName}")
                }
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
        } catch (_: Exception) {
            val fallback = Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(fallback)
        }
    }

    fun getAppLabel(context: Context, packageName: String): String {
        return try {
            val pm = context.packageManager
            val appInfo = pm.getApplicationInfo(packageName, 0)
            pm.getApplicationLabel(appInfo).toString().ifBlank { packageName }
        } catch (_: Exception) {
            packageName.substringAfterLast('.')
        }
    }

    fun listLaunchableApps(context: Context): List<InstalledAppItem> {
        val pm = context.packageManager
        val intent = Intent(Intent.ACTION_MAIN, null).apply {
            addCategory(Intent.CATEGORY_LAUNCHER)
        }
        val resolved = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            pm.queryIntentActivities(intent, PackageManager.ResolveInfoFlags.of(0))
        } else {
            @Suppress("DEPRECATION")
            pm.queryIntentActivities(intent, 0)
        }

        val seen = LinkedHashMap<String, InstalledAppItem>()
        for (ri in resolved) {
            val pkg = ri.activityInfo?.packageName ?: continue
            if (pkg == context.packageName) continue
            if (!seen.containsKey(pkg)) {
                val label = ri.loadLabel(pm)?.toString()?.trim().orEmpty().ifBlank { pkg }
                seen[pkg] = InstalledAppItem(pkg, label)
            }
        }
        return seen.values.sortedBy { it.appLabel.lowercase(Locale.getDefault()) }
    }

    /**
     * Reads exact foreground/background sessions from Android UsageStatsManager.queryEvents().
     * Automatically ends sessions on screen off (SCREEN_NON_INTERACTIVE -> "sleep") or app switch.
     * Uses ZERO Accessibility Services — 100% compatible with banking apps.
     */
    fun collectSessions(
        context: Context,
        deviceId: String,
        daysBack: Int = 7
    ): List<AppSessionRecord> {
        if (!hasUsagePermission(context)) return emptyList()

        val usm = context.getSystemService(Context.USAGE_STATS_SERVICE) as? UsageStatsManager
            ?: return emptyList()

        val nowMs = System.currentTimeMillis()
        val cal = Calendar.getInstance().apply {
            timeInMillis = nowMs
            add(Calendar.DAY_OF_YEAR, -daysBack)
            set(Calendar.HOUR_OF_DAY, 0)
            set(Calendar.MINUTE, 0)
            set(Calendar.SECOND, 0)
            set(Calendar.MILLISECOND, 0)
        }
        val startMs = cal.timeInMillis

        val events = usm.queryEvents(startMs, nowMs) ?: return emptyList()
        val ev = UsageEvents.Event()
        val labelCache = HashMap<String, String>()
        val results = ArrayList<AppSessionRecord>()

        var currentPkg: String? = null
        var currentStartMs: Long = 0L

        fun closeCurrent(endMs: Long, reason: String) {
            val pkg = currentPkg ?: return
            val safeEnd = maxOf(endMs, currentStartMs)
            val durSec = (safeEnd - currentStartMs) / 1000.0
            if (durSec >= 1.5 && pkg !in ignoredPackages) {
                val label = labelCache.getOrPut(pkg) { getAppLabel(context, pkg) }
                val dateStr = synchronized(dateFmt) { dateFmt.format(Date(currentStartMs)) }
                val uid = "$deviceId-s-$currentStartMs-$pkg"
                results.add(
                    AppSessionRecord(
                        syncUid = uid,
                        processName = pkg,
                        appLabel = label,
                        startTs = currentStartMs / 1000.0,
                        endTs = safeEnd / 1000.0,
                        durationSec = durSec,
                        dateStr = dateStr,
                        endReason = reason
                    )
                )
            }
            currentPkg = null
            currentStartMs = 0L
        }

        val resumedEvent = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            UsageEvents.Event.ACTIVITY_RESUMED
        } else {
            @Suppress("DEPRECATION")
            UsageEvents.Event.MOVE_TO_FOREGROUND
        }

        val pausedEvent = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            UsageEvents.Event.ACTIVITY_PAUSED
        } else {
            @Suppress("DEPRECATION")
            UsageEvents.Event.MOVE_TO_BACKGROUND
        }

        while (events.hasNextEvent()) {
            events.getNextEvent(ev)
            val pkg = ev.packageName ?: ""
            val ts = ev.timeStamp

            when (ev.eventType) {
                resumedEvent,
                @Suppress("DEPRECATION") UsageEvents.Event.MOVE_TO_FOREGROUND -> {
                    if (pkg.isBlank()) continue
                    if (currentPkg != null && currentPkg != pkg) {
                        closeCurrent(ts, "switched")
                    }
                    if (currentPkg == null) {
                        currentPkg = pkg
                        currentStartMs = ts
                    }
                }

                pausedEvent,
                @Suppress("DEPRECATION") UsageEvents.Event.MOVE_TO_BACKGROUND -> {
                    if (currentPkg == pkg) {
                        closeCurrent(ts, "switched")
                    }
                }

                UsageEvents.Event.SCREEN_NON_INTERACTIVE -> {
                    if (currentPkg != null) {
                        closeCurrent(ts, "sleep")
                    }
                }

                UsageEvents.Event.DEVICE_SHUTDOWN -> {
                    if (currentPkg != null) {
                        closeCurrent(ts, "shutdown")
                    }
                }
            }
        }

        // If an app is still open right now (not stale > 30m), close up to now as active
        if (currentPkg != null && (nowMs - currentStartMs) < 30 * 60 * 1000L) {
            closeCurrent(nowMs, "active")
        }

        return results
    }
}
