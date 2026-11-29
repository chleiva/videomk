package com.videomk.app.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** Every My media call. All of them go to `/users/{me}/library/...` (the user id comes from the token, never from the caller). */
interface MediaApi {
    suspend fun summary(): MediaSummary
    suspend fun requestUploads(items: List<UploadRequestItem>): UploadsResponse
    suspend fun items(limit: Int = 60, cursor: String? = null, filter: MediaFilter = MediaFilter()): MediaPage
    suspend fun item(id: String): MediaPhoto
    suspend fun delete(ids: List<String>): DeleteResult
    suspend fun search(query: String, limit: Int = 60, drop: List<String> = emptyList(), cursor: String? = null, kind: MediaKind = MediaKind.Photo): SearchResult
    /** Keep a READY clip (Create's or one just added here) in My media: `POST /library/items {clip_id}`. Errors: [ApiError.LibraryVideo], [ApiError.StorageFull], [ApiError.Plan]. */
    suspend fun keep(clipId: String, taken: String? = null): KeepResult = throw ApiError.Server
    /** Raw videos (docs/MEDIA_VIDEOS_RAW_2026-11-29.md): up to 50 slots in one call, one answer each. */
    suspend fun rawInit(items: List<RawInit>): List<RawSlot> = throw ApiError.Server
    /** The file of a video has arrived (all parts uploaded): the server starts its work. Idempotent; also the retry of a failed one. */
    suspend fun rawComplete(id: String, parts: List<RawPart>): RawPoll = throw ApiError.Server
    /** The state of up to 50 videos in one call. */
    suspend fun rawPoll(ids: List<String>): List<RawPoll> = throw ApiError.Server
    /** R216: fresh upload links for the SAME unfinished slot (`POST /items/{id} {links: true}`): same id, `parts_done` says what arrived. [ApiError.NotFound] when the slot is gone. */
    suspend fun rawLinks(id: String): RawSlot = throw ApiError.Server
    suspend fun collections(): List<MediaCollection>
    suspend fun createCollection(name: String, emoji: String? = null): MediaCollection
    suspend fun updateCollection(id: String, name: String? = null, emoji: String? = null): MediaCollection
    suspend fun deleteCollection(id: String)
    suspend fun editCollection(id: String, add: List<String> = emptyList(), remove: List<String> = emptyList())
    /** Smart collections. [since] is a UTC "YYYY-MM-DDTHH:MM:SS" (the batch just uploaded); null means every photo that is in no collection. */
    suspend fun organizePreview(since: String? = null): OrganizePreview
    suspend fun organizeApply(single: Boolean, since: String? = null, name: String? = null, collectionId: String? = null): OrganizeApplyResult
    suspend fun setOrganizePref(pref: OrganizePref)
}

class ApiMediaApi(private val api: ApiClient) : MediaApi {
    override suspend fun summary() = MediaSummary.fromJson(api.library("GET", listOf("summary")))

    override suspend fun requestUploads(items: List<UploadRequestItem>): UploadsResponse {
        require(items.size in 1..100)
        return UploadsResponse.fromJson(api.library("POST", listOf("uploads"), buildJsonObject { put("items", kotlinx.serialization.json.JsonArray(items.map { it.toJson() })) }))
    }

    override suspend fun items(limit: Int, cursor: String?, filter: MediaFilter): MediaPage {
        val q = buildList {
            add("limit" to limit.toString())
            cursor?.let { add("cursor" to it) }
            filter.from?.let { add("from" to it) }; filter.to?.let { add("to" to it) }
            filter.collection?.let { add("collection" to it) }; filter.place?.let { add("place" to it) }
            add("kind" to filter.kind.wire)   // ALWAYS: a call without it answers photos only
            if (filter.counts) add("counts" to "1")
        }
        return MediaPage.fromJson(api.library("GET", listOf("items"), query = q))
    }

    override suspend fun item(id: String) = MediaPhoto.fromJson(api.library("GET", listOf("items", id)))

    override suspend fun delete(ids: List<String>): DeleteResult {
        val o = api.library("POST", listOf("items", "delete"), buildJsonObject { put("ids", jsonIds(ids)) })
        return DeleteResult(o.int("deleted") ?: 0, o.num("used_bytes")?.toLong() ?: 0L)
    }

    override suspend fun keep(clipId: String, taken: String?): KeepResult {
        val o = api.library("POST", listOf("items"), MediaVideoRequests.keepBody(clipId, taken))
        return KeepResult(o.str("status") == "duplicate", o.obj("item")?.let { runCatching { MediaPhoto.fromJson(it) }.getOrNull() })
    }

    override suspend fun rawInit(items: List<RawInit>): List<RawSlot> {
        require(items.size in 1..RawVideoRules.BATCH)
        val o = api.library("POST", listOf("items"), RawRequests.initBody(items))
        val byIndex = (o.arr("items") ?: throw ApiError.Server).mapNotNull { it.asObject() }.associateBy { it.int("index") ?: -1 }
        return items.indices.map { i -> byIndex[i]?.let { RawSlot.fromJson(it) } ?: RawSlot.Refused("bad_request", null) }
    }

    override suspend fun rawComplete(id: String, parts: List<RawPart>): RawPoll {
        val o = api.library("POST", listOf("items", id), RawRequests.completeBody(parts))
        return RawPoll.fromJson(o).let { if (it.id.isEmpty()) it.copy(id = id) else it }
    }

    override suspend fun rawLinks(id: String): RawSlot {
        val o = api.library("POST", listOf("items", id), RawRequests.linksBody())
        return when (o.str("status")) {
            "upload" -> RawSlot.fromJson(o)
            "failed" -> RawSlot.Failed(id)
            "processing", "ready", "rejected", "duplicate" -> RawSlot.Processing(id)   // the file is already there: the poll says how it went
            else -> RawSlot.Refused(o.str("code") ?: "bad_request", null)
        }
    }

    override suspend fun rawPoll(ids: List<String>): List<RawPoll> {
        require(ids.size in 1..RawVideoRules.BATCH)
        val o = api.library("GET", listOf("items"), query = listOf("ids" to RawRequests.pollIds(ids)))
        return (o.arr("items") ?: throw ApiError.Server).mapNotNull { e -> e.asObject()?.let { RawPoll.fromJson(it) } }
    }

    override suspend fun search(query: String, limit: Int, drop: List<String>, cursor: String?, kind: MediaKind): SearchResult =
        SearchResult.fromJson(api.library("POST", listOf("search"), buildJsonObject {
            put("query", query); put("limit", limit); cursor?.let { put("cursor", it) }; put("kind", kind.wire)
            if (drop.isNotEmpty()) put("drop", kotlinx.serialization.json.JsonArray(drop.map { kotlinx.serialization.json.JsonPrimitive(it) }))
        }))

    override suspend fun collections(): List<MediaCollection> =
        api.library("GET", listOf("collections")).arr("collections")?.mapNotNull { e -> e.asObject()?.let { runCatching { MediaCollection.fromJson(it) }.getOrNull() } } ?: throw ApiError.Server

    override suspend fun createCollection(name: String, emoji: String?) =
        MediaCollection.fromJson(api.library("POST", listOf("collections"), buildJsonObject { put("name", name.trim().take(40)); emoji?.let { put("emoji", it) } }))

    override suspend fun updateCollection(id: String, name: String?, emoji: String?) =
        MediaCollection.fromJson(api.library("POST", listOf("collections", id), buildJsonObject { name?.let { put("name", it.trim().take(40)) }; emoji?.let { put("emoji", it) } }))

    override suspend fun deleteCollection(id: String) { api.library("POST", listOf("collections", id, "delete")) }

    override suspend fun editCollection(id: String, add: List<String>, remove: List<String>) {
        api.library("POST", listOf("collections", id, "items"), buildJsonObject {
            if (add.isNotEmpty()) put("add", jsonIds(add)); if (remove.isNotEmpty()) put("remove", jsonIds(remove))
        })
    }

    override suspend fun organizePreview(since: String?) =
        OrganizePreview.fromJson(api.library("POST", listOf("organize", "preview"), buildJsonObject { since?.let { put("since", it) } }))

    override suspend fun organizeApply(single: Boolean, since: String?, name: String?, collectionId: String?) =
        OrganizeApplyResult.fromJson(api.library("POST", listOf("organize", "apply"), buildJsonObject {
            put("mode", if (single) "single" else "auto")
            since?.let { put("since", it) }
            if (single) { name?.let { put("name", it) }; collectionId?.let { put("collection_id", it) } }
        }))

    override suspend fun setOrganizePref(pref: OrganizePref) { api.library("POST", listOf("prefs"), buildJsonObject { put("organize", pref.wire) }) }
}
