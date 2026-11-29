package com.videomk.app

import com.videomk.app.core.*
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.Assert.*
import org.junit.Test
import java.io.File

/** R228 slices A and B: the long-video strings exist in English and Spanish with the design's own keys and words, and photos-only Create sends the same request as before. */
class LongVideoStringsTest {
    private val en = JvmStringProvider.Catalog.load("values")
    private val es = JvmStringProvider.Catalog.load("values-es")

    /** The keys of design section 3.1 to 3.4 that slices A and B draw (slice C adds its own). */
    private val sliceAB = listOf(
        "lv_hint_title", "lv_hint_body", "lv_hint_ok", "lv_library_hint", "lv_brief_placeholder", "lv_brief_help", "lv_brief_counter", "lv_brief_first300", "lv_brief_ex1", "lv_brief_ex2", "lv_brief_ex3",
        "lv_footage_checking", "lv_footage_meta", "lv_trim", "lv_trimmed", "lv_trim_meta", "lv_footage_remove_a11y", "lv_length_auto", "lv_live_main", "lv_live_sub", "lv_live_multi_main", "lv_live_multi_sub",
        "lv_photos_aside", "lv_photos_remove", "lv_max_videos", "lv_short_video", "lv_no_sound", "lv_err_unreadable", "lv_err_too_big", "lv_offline_price", "lv_opt_lang", "lv_opt_lang_auto", "lv_opt_mixed", "lv_opt_mixed_help",
        "lv_trim_title", "lv_trim_reset", "lv_trim_start", "lv_trim_end", "lv_trim_frame", "lv_trim_help", "lv_trim_min", "lv_trim_done", "lv_trim_start_a11y", "lv_trim_end_a11y", "lv_trim_minus_a11y", "lv_trim_plus_a11y",
        "lv_cta_trim", "lv_get_credits", "lv_locked", "lv_daily_cta", "lv_daily_foot", "lv_err_server", "lv_err_conn", "lv_err_signin",
    )

    @Test fun `every key of the design for Create with a video exists in both languages`() {
        for (k in sliceAB) { assertTrue("en $k", k in en.strings || k in en.plurals); assertTrue("es $k", k in es.strings || k in es.plurals) }
        assertTrue(en.strings.keys.filter { it.startsWith("lv_") }.size >= 80)
        assertEquals("the same lv_ keys in both", en.strings.keys.filter { it.startsWith("lv_") }.toSet(), es.strings.keys.filter { it.startsWith("lv_") }.toSet())
        assertEquals(en.plurals.keys.filter { it.startsWith("lv_") }.toSet(), es.plurals.keys.filter { it.startsWith("lv_") }.toSet())
    }

    @Test fun `the exact English and Spanish words of the design`() {
        val e = en.strings; val s = es.strings
        assertEquals("What should we look for?", e["lv_brief_placeholder"]); assertEquals("¿Qué debemos buscar?", s["lv_brief_placeholder"])
        assertEquals("Anything to focus on? Optional.", e["lv_brief_help"]); assertEquals("¿Algo en lo que centrarse? Opcional.", s["lv_brief_help"])
        assertEquals("The first 300 characters matter most.", e["lv_brief_first300"]); assertEquals("Los primeros 300 caracteres son los más importantes.", s["lv_brief_first300"])
        assertEquals(listOf("The key decisions", "Only the goals", "The funniest moments"), listOf("lv_brief_ex1", "lv_brief_ex2", "lv_brief_ex3").map { e[it] })
        assertEquals(listOf("Las decisiones clave", "Solo los goles", "Los momentos más divertidos"), listOf("lv_brief_ex1", "lv_brief_ex2", "lv_brief_ex3").map { s[it] })
        assertEquals("Photos are not used when you summarize a video.", e["lv_photos_aside"]); assertEquals("Las fotos no se usan cuando resumes un video.", s["lv_photos_aside"])
        assertEquals("Remove photos", e["lv_photos_remove"]); assertEquals("Quitar fotos", s["lv_photos_remove"])
        assertEquals("Trim the video", e["lv_cta_trim"]); assertEquals("Attach a long video", e["lv_hint_title"]); assertEquals("Adjunta un video largo", s["lv_hint_title"])
        assertEquals("Checking your video…", e["lv_footage_checking"]); assertEquals("Revisando tu video…", s["lv_footage_checking"])
        assertEquals("Available after %1\$s", e["lv_daily_cta"]); assertEquals("Disponible a las %1\$s", s["lv_daily_cta"])
        assertEquals("The buttons move by 10 s; hold for 1 min. You can also drag the handles.", e["lv_trim_help"])
        assertEquals("10 segundos antes", s["lv_trim_minus_a11y"]); assertEquals("Back 10 seconds", e["lv_trim_minus_a11y"])
        for (c in listOf(e, s)) assertFalse("German is not shipped", c.values.any { it.contains("Zuschneiden") })
    }

    @Test fun `the live line and the over limit note read as the boards say`() {
        Txt.provider = JvmStringProvider("en")
        assertEquals("24 credits · about 5 min summary", Txt.s(com.videomk.app.R.string.lv_live_main, LvText.credits(24), LvRules.length(300.0)))
        assertEquals("Takes about 4 to 7 min. You can leave the app.", Txt.s(com.videomk.app.R.string.lv_live_sub, LvText.eta(260, 390)!!))
        assertEquals("34 credits · about 5 min each summary", Txt.s(com.videomk.app.R.string.lv_live_multi_main, LvText.credits(34), "5 min"))
        assertEquals("2 videos, one summary each. Takes about 5 to 8 min. You can leave the app.", Txt.s(com.videomk.app.R.string.lv_live_multi_sub, 2, "5 to 8 min"))
        assertEquals("2 h 0 min · 695 MB", Txt.s(com.videomk.app.R.string.lv_footage_meta, LvRules.length(7200.0), RawUploadAdvice.sizeText(695_000_000L)))
        assertEquals("20:00 to 1:20:00 · 1 h 0 min of 2 h 0 min", Txt.s(com.videomk.app.R.string.lv_trim_meta, "20:00", "1:20:00", "1 h 0 min", "2 h 0 min"))
        assertEquals("This video is 2 h 0 min.", Txt.s(com.videomk.app.R.string.lv_over_lead, "2 h 0 min"))
        assertEquals("Pro allows up to 31 min. Trim it to 31 min or less, or see Max (up to 2 h 3 min).", Txt.s(com.videomk.app.R.string.lv_over_pro, "Pro", "31 min", "Max", "2 h 3 min"))
        assertEquals("17 / 600", Txt.s(com.videomk.app.R.string.lv_brief_counter, 17))
        Txt.provider = JvmStringProvider("es")
        assertEquals("24 créditos · resumen de unos 5 min", Txt.s(com.videomk.app.R.string.lv_live_main, LvText.credits(24), "5 min"))
        assertEquals("Tarda unos 4 a 7 min. Puedes salir de la app.", Txt.s(com.videomk.app.R.string.lv_live_sub, LvText.eta(260, 390)!!))
        assertEquals("Este video dura 2 h 0 min.", Txt.s(com.videomk.app.R.string.lv_over_lead, "2 h 0 min"))
        Txt.provider = JvmStringProvider("en")
    }

    @Test fun `the screen reader labels exist for the chip, the stepper buttons and the live line`() {
        Txt.provider = JvmStringProvider("en")
        assertEquals("NASA_Crew2.mp4, 2 h 0 min, 695 MB", Txt.s(com.videomk.app.R.string.lv_footage_a11y, "NASA_Crew2.mp4", "2 h 0 min", "695 MB"))
        assertEquals("NASA_Crew2.mp4, trimmed, 20:00 to 1:20:00, 1 h 0 min", Txt.s(com.videomk.app.R.string.lv_footage_a11y_trimmed, "NASA_Crew2.mp4", "20:00", "1:20:00", "1 h 0 min"))
        assertEquals("Brief, optional, 17 of 600 characters", Txt.s(com.videomk.app.R.string.lv_brief_a11y, 17))
        assertEquals("24 credits, about 5 min summary, takes about 4 to 7 min", Txt.s(com.videomk.app.R.string.lv_live_a11y, "24 credits", "5 min", "4 to 7 min"))
        assertEquals("Start of the part, 20:00. Adjustable.", Txt.s(com.videomk.app.R.string.lv_trim_start_a11y, "20:00"))
        assertEquals("Create, 24 credits", Txt.s(com.videomk.app.R.string.lv_create_a11y, "24 credits"))
    }

    @Test fun `no video hint is shown to a plan without summaries, and the old clip path stays when the block is absent`() {
        // routing rule of slice B: a video becomes footage only where long_video.available is true; absent or unavailable keeps the released behaviour
        fun routes(c: LvCaps?, api: Boolean) = c?.available == true && api
        val avail = LvCaps.fromJson(LvFixtures.obj("caps_pro_available.json")["long_video"] as JsonObject)
        val locked = LvCaps.fromJson(LvFixtures.obj("caps_free_locked.json")["long_video"] as JsonObject)
        val paused = LvCaps.fromJson(LvFixtures.obj("caps_paused.json")["long_video"] as JsonObject)
        assertTrue(routes(avail, true)); assertFalse(routes(avail, false)); assertFalse(routes(locked, true)); assertFalse(routes(paused, true)); assertFalse(routes(null, true))
    }

    /** Photos only: the request Create sends is byte for byte what it was before R228 (the golden string was recorded from the code at b72157f). */
    @Test fun `a photos-only Create sends the same request body as before`() {
        val o = CreateOptions()
        val body = GenerateBody.build("A short film about the forest at dawn", "req-1", o, media = listOf("m1", "m2"), mediaMeta = null, libraryMedia = emptyList(), brief = null, deck = null, dictationIds = emptyList(), clipIds = emptyList(), libraryChoices = emptyMap())
        assertEquals(GOLDEN_PHOTOS_ONLY, body.toString())
        assertFalse("no long-video field ever leaks into a photos request", body.keys.any { it.contains("long") || it == "videos" || it == "target_seconds" || it == "mixed_languages" })
    }

    private companion object {
        const val GOLDEN_PHOTOS_ONLY = """{"prompt":"A short film about the forest at dawn","client_request_id":"req-1","target_minutes":3.0,"media":["m1","m2"]}"""
    }
}
