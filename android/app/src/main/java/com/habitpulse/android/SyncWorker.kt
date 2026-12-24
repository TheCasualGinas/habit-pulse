package com.habitpulse.android

import android.content.Context
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

class SyncWorker(
    appContext: Context,
    params: WorkerParameters
) : Worker(appContext, params) {

    override fun doWork(): Result {
        val db = LocalDatabase(applicationContext)
        db.refreshLocalUsageFromSystem(daysBack = 3)
        // Always update Syncthing folder file (even without internet so Syncthing syncs immediately when back online)
        if (db.getSyncthingUri().isNotBlank()) {
            SyncManager.syncFolderNow(applicationContext)
        }
        if (db.getHubUrl().isNotBlank()) {
            SyncManager.syncServerNow(applicationContext)
        }
        return Result.success()
    }

    companion object {
        private const val WORK_NAME = "HabitPulsePeriodicSync"

        fun schedule(context: Context) {
            val req = PeriodicWorkRequestBuilder<SyncWorker>(15, TimeUnit.MINUTES)
                .build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(
                WORK_NAME,
                ExistingPeriodicWorkPolicy.KEEP,
                req
            )
        }
    }
}
