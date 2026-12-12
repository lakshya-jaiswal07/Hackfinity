package com.crisisnet.app.data

import android.content.Context
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Index
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase
import com.crisisnet.app.model.Ack
import com.crisisnet.app.model.MeshMessage
import com.crisisnet.app.model.WireJson
import kotlinx.coroutines.flow.Flow

/**
 * One message this phone carries: its own SOS, one relayed for someone else,
 * or an ACK from the control room. [json] is the wire JSON, forwarded as-is.
 */
@Entity(tableName = "messages", indices = [Index("expiresAt"), Index("kind")])
data class StoredMessage(
    @PrimaryKey val id: String,
    val kind: String,            // SOS | STATUS | ACK
    val json: String,
    val createdAt: Long,
    val expiresAt: Long,
    val receivedAt: Long,
    val receivedFrom: String?,   // neighbour's device id; null if made here or downloaded
    val isMine: Boolean,         // created on this phone
    val delivered: Boolean,      // the control room has it
    val ackFor: String?,         // ACK only: the SOS it answers
    val verified: Boolean,       // ACK only: control-room signature checked
) {
    fun message(): MeshMessage? = if (kind == "ACK") null else runCatching {
        WireJson.decodeFromString(MeshMessage.serializer(), json)
    }.getOrNull()

    fun ack(): Ack? = if (kind != "ACK") null else runCatching {
        WireJson.decodeFromString(Ack.serializer(), json)
    }.getOrNull()

    companion object {
        fun of(m: MeshMessage, now: Long, from: String?, mine: Boolean) = StoredMessage(
            id = m.id, kind = m.type, json = WireJson.encodeToString(MeshMessage.serializer(), m),
            createdAt = m.createdAt, expiresAt = m.expiresAt, receivedAt = now, receivedFrom = from,
            isMine = mine, delivered = false, ackFor = null, verified = false,
        )

        fun of(a: Ack, now: Long, from: String?, verified: Boolean) = StoredMessage(
            id = a.id, kind = "ACK", json = WireJson.encodeToString(Ack.serializer(), a),
            createdAt = a.createdAt, expiresAt = a.expiresAt, receivedAt = now, receivedFrom = from,
            isMine = false, delivered = true, ackFor = a.ackFor, verified = verified,
        )
    }
}

@Dao
interface MessageDao {
    @Query("SELECT * FROM messages ORDER BY createdAt DESC")
    fun observeAll(): Flow<List<StoredMessage>>

    @Query("SELECT * FROM messages WHERE id = :id")
    suspend fun get(id: String): StoredMessage?

    @Query("SELECT * FROM messages WHERE id IN (:ids)")
    suspend fun getMany(ids: List<String>): List<StoredMessage>

    @Query("SELECT id FROM messages WHERE expiresAt > :now ORDER BY createdAt DESC LIMIT :limit")
    suspend fun liveIds(now: Long, limit: Int): List<String>

    @Query("SELECT id FROM messages WHERE expiresAt > :now AND delivered = 1 AND kind != 'ACK'")
    suspend fun deliveredIds(now: Long): List<String>

    @Query("SELECT * FROM messages WHERE kind != 'ACK' AND delivered = 0 AND expiresAt > :now ORDER BY createdAt LIMIT :limit")
    suspend fun pendingUpload(now: Long, limit: Int): List<StoredMessage>

    /** Returns -1 if the id already exists. */
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insert(m: StoredMessage): Long

    @Query("UPDATE messages SET delivered = 1 WHERE id IN (:ids)")
    suspend fun markDelivered(ids: List<String>)

    @Query("DELETE FROM messages WHERE id IN (:ids)")
    suspend fun delete(ids: List<String>)

    @Query("DELETE FROM messages WHERE expiresAt <= :now")
    suspend fun purgeExpired(now: Long): Int

    @Query("DELETE FROM messages")
    suspend fun clear()
}

@Database(entities = [StoredMessage::class], version = 1, exportSchema = false)
abstract class AppDatabase : RoomDatabase() {
    abstract fun messages(): MessageDao

    companion object {
        fun create(context: Context): AppDatabase =
            Room.databaseBuilder(context, AppDatabase::class.java, "crisisnet.db").build()
    }
}
