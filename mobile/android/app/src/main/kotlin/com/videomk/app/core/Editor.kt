package com.videomk.app.core

import com.videomk.app.R
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

// what the server sends for the editor (GET .../plan)

data class PhotoCandidate(
    val provider: String,
    val candidateId: String,
    val thumbUrl: String? = null,
    val creator: String = Txt.s(R.string.editor_unknown_creator),
    val license: String = "",
    val alt: String = "",
    val landingUrl: String? = null,
) {
    /** The id the server's `pick_image` operation expects. */
    val key: String get() = "$provider:$candidateId"

    companion object {
        fun fromJson(o: JsonObject) = PhotoCandidate(
            provider = o.requireString("provider"), candidateId = o.requireString("id"), thumbUrl = o.str("thumb_url"),
            creator = o.str("creator") ?: Txt.s(R.string.editor_unknown_creator), license = o.str("license") ?: "", alt = o.str("alt") ?: "", landingUrl = o.str("landing_url"),
        )
    }
}

data class BeatPhoto(val url: String? = null, val credit: String? = null, val chosen: String? = null, val noPhoto: Boolean = false) {
    companion object {
        fun fromJson(o: JsonObject) = BeatPhoto(o.str("url"), o.str("credit"), o.str("chosen"), o.bool("no_photo") ?: false)
    }
}

/** The scene types this app knows how to label. The server may send others (it recently added `clip` and `gallery`); those show as a generic "Scene". */
enum class SceneKind(val wire: String, @androidx.annotation.StringRes private val labelRes: Int) {
    Title("title", R.string.editor_scene_title), Bullets("bullets", R.string.editor_scene_list), Diagram("diagram", R.string.editor_scene_diagram), Chart("chart", R.string.editor_scene_chart), Timeline("timeline", R.string.editor_scene_timeline),
    Stat("stat", R.string.editor_scene_stat), Quote("quote", R.string.editor_scene_quote), Image("image", R.string.editor_scene_photo), Clip("clip", R.string.editor_scene_clip), Gallery("gallery", R.string.editor_scene_gallery);

    val label: String get() = Txt.s(labelRes)

    companion object {
        fun fromWire(type: String?): SceneKind? = entries.firstOrNull { it.wire == type }
    }
}

data class EditorBeat(
    val id: String,
    val narration: String,
    /** Null for a scene type this app doesn't know: shown with a generic label, never an error. */
    val kind: SceneKind?,
    val sceneType: String = "",
    val summary: String = "",
    val chapter: String? = null,
    val duration: Double? = null,
    val stale: Boolean = false,
    /** A pause: nothing is spoken, the picture is held for [hold] seconds while the music carries it. */
    val silent: Boolean = false,
    val hold: Double? = null,
    val photo: BeatPhoto? = null,
    val candidates: List<PhotoCandidate> = emptyList(),
    /** R260: the picture of the scene in the published video; null while there is none (the kind icon is shown). */
    val poster: ScenePoster? = null,
) {
    val label: String get() = kind?.label ?: Txt.s(R.string.editor_scene_generic)

    companion object {
        fun fromJson(o: JsonObject): EditorBeat {
            val scene = o.obj("scene")
            val type = scene?.str("type") ?: ""
            val silent = o.bool("silent") ?: false
            return EditorBeat(
                id = o.requireString("id"), narration = o.str("narration") ?: if (silent) "" else throw ApiError.Server, kind = SceneKind.fromWire(type), sceneType = type,
                summary = summary(type, scene?.obj("props") ?: JsonObject(emptyMap())),
                chapter = o.str("chapter")?.takeIf { it.isNotEmpty() }, duration = o.num("duration"), stale = o.bool("stale") ?: false,
                silent = silent, hold = o.num("hold"),
                photo = o.obj("photo")?.let { BeatPhoto.fromJson(it) },
                candidates = o.arr("candidates")?.mapNotNull { e -> e.asObject()?.let { runCatching { PhotoCandidate.fromJson(it) }.getOrNull() } } ?: emptyList(),
                poster = runCatching { ScenePoster.fromJson(o.obj("poster")) }.getOrNull(),
            )
        }

        /** One line describing what the scene shows, for the list. Unknown scene types fall back to any title-like prop. */
        fun summary(type: String, p: JsonObject): String {
            fun s(k: String) = p.str(k)
            return when (type) {
                "title", "diagram", "chart", "timeline" -> s("title") ?: ""
                "bullets" -> s("heading") ?: ""
                "stat" -> listOfNotNull(s("value"), s("label")).joinToString(" ")
                "quote" -> s("text") ?: ""
                "image" -> s("alt") ?: s("image_query") ?: ""
                "clip" -> s("alt") ?: s("clip_query") ?: ""
                else -> s("title") ?: s("heading") ?: s("alt") ?: s("caption") ?: ""
            }
        }
    }
}

data class EditorLimits(val minWords: Int = 6, val maxWords: Int = 70, val maxBeats: Int = 90)

enum class EditState {
    Ready, Rendering, Failed;

    companion object {
        fun fromServer(raw: String?) = when (raw) { "RENDERING" -> Rendering; "FAILED" -> Failed; else -> Ready }
    }
}

/**
 * R276: how far a running edit is, from the editor answer's `progress` (only while `edit_state` is RENDERING). [phase] is preparing, narration, rendering or finishing; [done] and [total] count the picture
 * parts that really have to be made (null until the server knows); [changedOnly] is true only when the server says most of the video was NOT re-made, false when most of it was, null while unknown;
 * [etaSeconds] is the time left (null when unknown or when the run is [late]: past its own estimate, so no number is shown).
 */
data class EditProgress(
    val phase: Phase, val scenes: Int? = null, val done: Int? = null, val total: Int? = null, val changedOnly: Boolean? = null, val etaSeconds: Int? = null, val late: Boolean = false,
) {
    enum class Phase { Preparing, Narration, Rendering, Finishing }

    /** 0..1 for a determinate bar, or null (no counts yet: an indeterminate bar). */
    val fraction: Float? get() = if (total != null && total > 0 && done != null) (done.coerceIn(0, total).toFloat() / total) else null

    companion object {
        fun fromJson(o: JsonObject?): EditProgress? {
            o ?: return null
            val phase = when (o.str("phase")) { "narration" -> Phase.Narration; "rendering" -> Phase.Rendering; "finishing" -> Phase.Finishing; else -> Phase.Preparing }
            return EditProgress(phase, scenes = o.int("scenes"), done = o.int("done")?.coerceAtLeast(0), total = o.int("total")?.coerceAtLeast(0), changedOnly = o.bool("changed_only"),
                etaSeconds = o.int("eta_s")?.takeIf { it >= 0 }, late = o.bool("late") ?: false)
        }
    }
}

data class EditorSnapshot(
    val videoId: String,
    val rev: Int,
    val editState: EditState,
    val editMode: String?,
    val title: String,
    /** Subtitles on the video (the creator's choice); on when the server does not say. */
    val captions: Boolean = true,
    val beats: List<EditorBeat>,
    val limits: EditorLimits,
    val finalUrl: String? = null, val finalRev: Int? = null,
    val previewUrl: String? = null, val previewRev: Int? = null,
    /** R260: the revision of the published video the scene pictures come from, and how many the server is still making (ask again). */
    val postersRev: Int? = null, val postersPending: Int = 0,
    /** R276: where a running edit is (null when nothing renders, or on an older server). */
    val progress: EditProgress? = null,
) {
    companion object {
        fun fromJson(o: JsonObject): EditorSnapshot {
            val l = o.obj("limits"); val f = o.obj("final"); val p = o.obj("preview"); val ps = o.obj("posters")
            return EditorSnapshot(
                videoId = o.requireString("video_id"), rev = o.requireInt("rev"), editState = EditState.fromServer(o.str("edit_state")),
                editMode = o.str("edit_mode"), title = o.str("title") ?: "", captions = o.bool("captions") ?: true,
                beats = (o.arr("beats") ?: throw ApiError.Server).map { EditorBeat.fromJson(it.asObject() ?: throw ApiError.Server) },
                limits = EditorLimits(l?.int("min_words") ?: 6, l?.int("max_words") ?: 70, l?.int("max_beats") ?: 90),
                finalUrl = f?.str("url"), finalRev = f?.int("rev"), previewUrl = p?.str("url"), previewRev = p?.int("rev"),
                postersRev = ps?.int("rev"), postersPending = (ps?.int("pending") ?: 0).coerceAtLeast(0),
                progress = EditProgress.fromJson(o.obj("progress")),
            )
        }
    }
}

// operations and the diff that produces them

enum class RenderMode(val wire: String) { Preview("preview"), Final("final") }

sealed interface EditOp {
    data class SetNarration(val id: String, val text: String) : EditOp
    data class PickImage(val id: String, val candidate: String) : EditOp
    data class Delete(val id: String) : EditOp
    data class Move(val id: String, val to: Int) : EditOp
    data class SetTitle(val title: String) : EditOp
    data class SetCaptions(val on: Boolean) : EditOp

    val json: JsonElement get() = buildJsonObject {
        when (val op = this@EditOp) {
            is SetNarration -> { put("op", "set_narration"); put("id", op.id); put("text", op.text) }
            is PickImage -> { put("op", "pick_image"); put("id", op.id); put("candidate", op.candidate) }
            is Delete -> { put("op", "delete"); put("id", op.id) }
            is Move -> { put("op", "move"); put("id", op.id); put("to", op.to) }
            is SetTitle -> { put("op", "set_meta"); put("title", op.title) }
            is SetCaptions -> { put("op", "set_meta"); put("captions", op.on) }
        }
    }
}

object EditorDiff {
    /** The operations that turn `server` into `local`. Order matters: content first, then deletions, then moves by target index. */
    fun ops(
        serverTitle: String, server: List<EditorBeat>, localTitle: String, local: List<EditorBeat>, picks: Map<String, String> = emptyMap(),
        serverCaptions: Boolean = true, localCaptions: Boolean = true,
    ): List<EditOp> {
        val ops = ArrayList<EditOp>()
        val serverById = server.associateBy { it.id }
        val localIds = local.map { it.id }.toSet()

        for (b in local) {
            val s = serverById[b.id]
            if (s != null && normalize(s.narration) != normalize(b.narration)) ops += EditOp.SetNarration(b.id, normalize(b.narration))
            val pick = picks[b.id]
            if (pick != null && s != null) ops += EditOp.PickImage(b.id, pick)
        }
        for (s in server) if (s.id !in localIds) ops += EditOp.Delete(s.id)

        val current = server.map { it.id }.filter { it in localIds }.toMutableList()
        val target = local.map { it.id }.filter { it in serverById }
        for ((i, id) in target.withIndex()) {
            if (current[i] != id) {
                current.remove(id)
                current.add(i, id)
                ops += EditOp.Move(id, i)
            }
        }
        val t = normalize(localTitle)
        if (t.isNotEmpty() && t != normalize(serverTitle)) ops += EditOp.SetTitle(t)
        if (localCaptions != serverCaptions) ops += EditOp.SetCaptions(localCaptions)
        return ops
    }

    fun normalize(s: String): String = s.split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ")

    /** Mirrors the server's narration limits so errors show beside the field before anything is sent. */
    fun narrationError(text: String, limits: EditorLimits, silent: Boolean = false): String? {
        val n = wordCount(text)
        if (silent && n == 0) return null   // a pause has no narration; typing words into it gives it a voice, and then the usual limits apply
        if (n < limits.minWords) return Txt.n(R.plurals.editor_err_min_words, limits.minWords, n)
        if (n > limits.maxWords) return Txt.n(R.plurals.editor_err_max_words, limits.maxWords, n)
        return null
    }

    fun wordCount(text: String): Int = normalize(text).split(" ").count { it.isNotEmpty() }

    /** Spoken time at about 2.5 words per second. */
    fun spokenSeconds(text: String): Double = wordCount(text) / 2.5
}
