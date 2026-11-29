package com.videomk.app

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import java.io.File

/** The shared golden fixtures of the long-video client (docs/fixtures/lv_client/): read by every client, rewritten by none. */
object LvFixtures {
    private val dir: File = listOf("../../../docs/fixtures/lv_client", "../../docs/fixtures/lv_client", "docs/fixtures/lv_client").map { File(it) }.first { it.isDirectory }
    fun text(name: String): String = File(dir, name).readText()
    fun obj(name: String): JsonObject = Json.parseToJsonElement(text(name)).jsonObject
    fun names(prefix: String): List<String> = dir.listFiles { f -> f.name.startsWith(prefix) && f.name.endsWith(".json") }!!.map { it.name }.sorted()
}
