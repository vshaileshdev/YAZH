package com.yazh.child.data

import android.content.Context
import androidx.room.*

@Entity(tableName = "sync_queue")
data class SyncQueueEntity(
    @PrimaryKey val id: String,
    @ColumnInfo(name = "entity_type") val entityType: String,
    @ColumnInfo(name = "entity_id") val entityId: String,
    val payload: String,
    val status: String = "pending",
    @ColumnInfo(name = "retry_count") val retryCount: Int = 0,
    @ColumnInfo(name = "last_error") val lastError: String? = null,
    @ColumnInfo(name = "created_at") val createdAt: Long,
    @ColumnInfo(name = "updated_at") val updatedAt: Long,
)

@Dao
interface SyncQueueDao {
    @Query("SELECT * FROM sync_queue WHERE status = 'pending' OR (status = 'failed' AND retry_count < :maxRetries) ORDER BY created_at ASC")
    suspend fun getDrainable(maxRetries: Int = 5): List<SyncQueueEntity>

    @Query("SELECT * FROM sync_queue ORDER BY created_at DESC")
    suspend fun getAll(): List<SyncQueueEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(item: SyncQueueEntity)

    @Query("UPDATE sync_queue SET status = :status, retry_count = :retryCount, last_error = :lastError, updated_at = :updatedAt WHERE id = :id")
    suspend fun updateState(
        id: String,
        status: String,
        retryCount: Int,
        lastError: String?,
        updatedAt: Long,
    )
}

@Database(entities = [SyncQueueEntity::class], version = 1, exportSchema = false)
abstract class ChildDatabase : RoomDatabase() {
    abstract fun syncQueueDao(): SyncQueueDao

    companion object {
        @Volatile
        private var INSTANCE: ChildDatabase? = null

        fun get(context: Context): ChildDatabase =
            INSTANCE ?: synchronized(this) {
                INSTANCE ?: Room.databaseBuilder(
                    context.applicationContext,
                    ChildDatabase::class.java,
                    "yazh_child.db",
                ).build().also { INSTANCE = it }
            }
    }
}
