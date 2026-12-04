package com.videomk.app.core

import com.videomk.app.R
import kotlinx.serialization.json.JsonObject

/*
 * R475 (docs/WEB_ADDRESS_INPUT.md section 10): a pasted link becomes the source text of the video. The Android twin of the web's `lib/webLink.ts` and the iPhone's `WebLink.swift`: pure rules
 * (tested in WebLinkTest), then the one call (FeatureApi.readLink). The SERVER reads the page (never the phone); the answer is the card's facts (title, site, words, the pages' cost) or one plain reason.
 * Nothing about a link is logged.
 */

data class LinkSource(val url: String, val title: String, val site: String, val published: String = "", val lang: String = "")
data class LinkReady(val id: String, val source: LinkSource, val pages: Int, val words: Int, val credits: Int)

/** The link card's state. [Reading] shows the site while the server reads; [Failed] keeps the code (the sentence and whether "Try again" makes sense come from it). */
sealed interface LinkState {
    data object Idle : LinkState
    data class Reading(val url: String, val site: String) : LinkState
    data class Ready(val ready: LinkReady) : LinkState
    data class Failed(val url: String, val site: String, val code: String) : LinkState
    val active: Boolean get() = this != Idle
}

sealed interface LinkReadResult {
    data class Ready(val ready: LinkReady) : LinkReadResult
    data class Failed(val code: String) : LinkReadResult
}

object WebLink {
    const val MAX_URL = 2000
    private val LOCAL = listOf("local", "localhost", "internal", "lan", "home", "corp", "test", "invalid", "example")

    /** The pasted text when it is exactly ONE web address and nothing else, else null. A sentence that contains a link stays a sentence. */
    fun soleUrl(pasted: String): String? {
        val t = pasted.trim()
        if (t.isEmpty() || t.length > MAX_URL || t.any { it.isWhitespace() }) return null
        val lower = t.lowercase()
        if (!lower.startsWith("http://") && !lower.startsWith("https://")) return null
        val uri = runCatching { java.net.URI(t) }.getOrNull() ?: return null
        val scheme = uri.scheme?.lowercase()
        if (scheme != "http" && scheme != "https") return null
        if (uri.rawUserInfo != null || uri.port != -1) return null
        val host = uri.host?.lowercase()?.takeIf { it.isNotEmpty() } ?: return null
        // a name with a dot, not an IP address in any spelling, not a local name: the server checks again and for real; this only avoids a pointless round trip
        if (!host.contains('.') || host.startsWith("[") || host.all { it in "0123456789.x" } || host == "localhost") return null
        if (host.split('.').all { p -> p.all { it.isDigit() } || (p.startsWith("0x") && p.drop(2).all { c -> c.isDigit() || c in 'a'..'f' }) }) return null
        if (LOCAL.any { host.endsWith(".$it") }) return null
        return t
    }

    /** A change of the text box that inserted exactly one web address on its own (a paste): the box without it and the address. Typing never qualifies (one character at a time). */
    fun pastedLink(old: String, new: String): Pair<String, String>? {
        if (new.length < old.length + 8) return null
        var pre = 0
        while (pre < old.length && pre < new.length && old[pre] == new[pre]) pre++
        var suf = 0
        while (suf < old.length - pre && suf < new.length - pre && old[old.length - 1 - suf] == new[new.length - 1 - suf]) suf++
        val inserted = new.substring(pre, new.length - suf)
        val url = soleUrl(inserted) ?: return null
        val rest = new.substring(0, pre) + new.substring(new.length - suf)
        return (if (rest.isBlank()) "" else rest) to url
    }

    /** The site of an address for the card while the page is read ("example.com"); "" when it cannot be told. */
    fun host(url: String): String {
        val h = runCatching { java.net.URI(url).host?.lowercase() }.getOrNull() ?: return ""
        return if (h.startsWith("www.")) h.drop(4) else h
    }

    private fun clean(v: String?, n: Int): String {
        val s = v ?: return ""
        val mapped = s.map { c -> if (c.code < 0x20 || c.code == 0x7f || c == '<' || c == '>') ' ' else c }.joinToString("")
        return mapped.trim().split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ").take(n)
    }

    fun parseSource(b: JsonObject?): LinkSource? {
        val url = b?.str("url")?.takeIf { it.startsWith("http://") || it.startsWith("https://") } ?: return null
        val site = clean(b.str("site"), 80)
        val pub = b.str("published")?.takeIf { Regex("^\\d{4}-\\d{2}-\\d{2}$").matches(it) } ?: ""
        return LinkSource(url.take(MAX_URL), clean(b.str("title"), 200), site.ifEmpty { host(url) }, pub, clean(b.str("lang"), 3))
    }

    /** The body of `POST decks {format: "web"}` to the card's facts; null for anything unexpected. */
    fun parseAnswer(o: JsonObject?): LinkReady? {
        val d = o?.obj("deck") ?: return null
        val id = d.str("id")?.takeIf { it.length == 16 && it.all { c -> c.isDigit() || c.lowercaseChar() in 'a'..'f' } } ?: return null
        if (d.str("status") != "ready") return null
        val doc = d.obj("doc") ?: return null
        val source = parseSource(d.obj("source")) ?: return null
        fun n(k: String) = doc.num(k)?.takeIf { it.isFinite() }?.toInt()
        return LinkReady(id, source, maxOf(1, n("pages") ?: 1), maxOf(0, n("words") ?: 0), maxOf(0, n("credits") ?: 0))
    }

    /** The server's code (or the phone's own: `network`, `auth`, `deck_missing`) to its plain sentence. */
    fun problemRes(code: String): Int = when (code) {
        "web_bad_address" -> R.string.link_err_bad_address
        "web_not_public" -> R.string.link_err_not_public
        "web_robots" -> R.string.link_err_robots
        "web_blocked" -> R.string.link_err_blocked
        "web_sign_in" -> R.string.link_err_sign_in
        "web_not_found" -> R.string.link_err_not_found
        "web_site_error" -> R.string.link_err_site_error
        "web_timeout" -> R.string.link_err_timeout
        "web_too_large" -> R.string.link_err_too_large
        "web_unsupported" -> R.string.link_err_unsupported
        "web_is_file" -> R.string.link_err_is_file
        "web_thin" -> R.string.link_err_thin
        "web_needs_js" -> R.string.link_err_needs_js
        "web_too_many", "too_many_decks" -> R.string.link_err_too_many
        "web_unavailable", "unavailable" -> R.string.link_err_unavailable
        "deck_missing", "deck_not_ready" -> R.string.link_err_expired
        "auth" -> R.string.link_err_auth
        else -> R.string.link_err_network
    }

    /** Is reading the same link again worth offering? (The site may answer next time, or the stored text ran out.) */
    fun canRetry(code: String): Boolean = code in listOf("web_site_error", "web_timeout", "deck_missing", "deck_not_ready", "network") || problemRes(code) == R.string.link_err_network

    /** What a non-200 answer means, when it carries no code of its own. */
    fun code(status: Int, body: JsonObject?): String = body?.str("code")?.takeIf { it.isNotEmpty() } ?: when (status) { 401, 403 -> "auth"; 404 -> "web_unavailable"; 429 -> "web_too_many"; else -> "network" }

    /** The `documents` entry of a read page (the server knows it is a page by its id): the same slot as an attached text. */
    fun docRef(r: LinkReady): DocRef = DocRef(r.id, DocMode.Auto)

    fun readBody(url: String): JsonObject = kotlinx.serialization.json.buildJsonObject { put("format", kotlinx.serialization.json.JsonPrimitive("web")); put("url", kotlinx.serialization.json.JsonPrimitive(url)) }
}
