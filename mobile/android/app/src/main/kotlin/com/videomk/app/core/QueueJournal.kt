package com.videomk.app.core

import kotlinx.serialization.json.JsonObject

/** The file under a [QueueJournal]: whole lines of text. A real file in the app, a list in tests. */
interface JournalFile {
    /** Every line, in order (empty when there is no file). A half-written last line (the process died while writing) is dropped by the reader of the lines, not here. */
    fun readLines(): List<String>
    fun append(lines: List<String>)
    /** Replaces the whole content atomically (write a new file, then rename). */
    fun replaceAll(lines: List<String>)
}

class MemoryJournalFile : JournalFile {
    val lines = ArrayList<String>()
    var appends = 0; var replaces = 0
    override fun readLines(): List<String> = lines.toList()
    override fun append(lines: List<String>) { this.lines += lines; appends++ }
    override fun replaceAll(lines: List<String>) { this.lines.clear(); this.lines += lines; replaces++ }
}

/**
 * R284: the saved queue as an append-only journal instead of one big file rewritten at every change. A line is `U<json of one video>` (it was added or changed) or `D<id>` (it left). Loading replays the lines
 * (the last line for an id wins); a change writes only the videos that changed since the last write, a few hundred bytes each. When the file holds many more lines than live videos it is rewritten once
 * as a snapshot (compaction), atomically. A line cut in half by a killed process fails to parse and is ignored: the rest is intact (the worst case is losing the very last change, which the server's
 * same-file check and the saved parts make free to repeat).
 */
class QueueJournal(private val file: JournalFile, private val compactAbove: Int = 200, private val compactFactor: Int = 3) {
    private var lines = -1   // lines in the file, known after load()

    /** The live videos, in the order they were first added. */
    fun load(): List<RawItem> {
        val all = file.readLines()
        lines = all.size
        val live = LinkedHashMap<String, RawItem>()
        for (l in all) {
            if (l.length < 2) continue
            when (l[0]) {
                'U' -> runCatching { RawItem.fromJson(parseObject(l.substring(1))) }.getOrNull()?.let { live[it.id] = it }
                'D' -> live.remove(l.substring(1).trim())
            }
        }
        return live.values.toList()
    }

    /** One-time move from the old whole-file format (`{"items":[...]}`): returns the items it held. */
    fun migrate(legacyJson: String?): List<RawItem> {
        val items = runCatching { legacyJson?.let { parseObject(it).arr("items")?.mapNotNull { e -> e.asObject()?.let { o -> runCatching { RawItem.fromJson(o) }.getOrNull() } } } }.getOrNull().orEmpty()
        file.replaceAll(items.map { "U" + it.toJson() })
        lines = items.size
        return items
    }

    /** Writes what changed. [live] is the number of videos the queue holds now (to decide on compaction); [snapshot] gives them all, called only when compacting. */
    fun write(changed: List<RawItem>, removed: List<String>, live: Int, snapshot: () -> List<RawItem>) {
        if (changed.isEmpty() && removed.isEmpty()) return
        if (lines < 0) lines = file.readLines().size
        val out = ArrayList<String>(changed.size + removed.size)
        for (r in removed) out += "D$r"
        for (c in changed) out += "U" + c.toJson()
        if (lines + out.size > compactAbove && lines + out.size > compactFactor * maxOf(live, 1)) {
            val snap = snapshot()
            file.replaceAll(snap.map { "U" + it.toJson() }); lines = snap.size
        } else { file.append(out); lines += out.size }
    }

    val lineCount: Int get() = lines
}

/** A journal in a real file (plain text, one line per record). Appends are one write; the snapshot goes through a temporary file and a rename. */
class FileJournal(private val f: java.io.File) : JournalFile {
    override fun readLines(): List<String> = try { if (f.exists()) f.readLines() else emptyList() } catch (e: java.io.IOException) { emptyList() }
    override fun append(lines: List<String>) {
        java.io.FileOutputStream(f, true).use { o -> o.write(lines.joinToString(separator = "\n", postfix = "\n").toByteArray()) }
    }
    override fun replaceAll(lines: List<String>) {
        val t = java.io.File(f.parentFile, f.name + ".tmp")
        t.writeText(if (lines.isEmpty()) "" else lines.joinToString(separator = "\n", postfix = "\n"))
        if (!t.renameTo(f)) { f.delete(); t.renameTo(f) }
    }
}
