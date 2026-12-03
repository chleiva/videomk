package com.videomk.app

import com.videomk.app.core.*
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** R341 on Android (docs/DYNAMIC_MOTION_BUILD_R341.md section 4): the row `Motion: Calm / Dynamic`, hidden where the server does not offer it; `motion_style: "dynamic"` only when chosen; `reduced_motion` on a phone that reduces motion. */
class MotionStyleTest {
    @After fun reset() { DeviceMotion.reduced = false; Txt.provider = JvmStringProvider("en") }

    private fun caps(extra: String) = Capabilities.fromJson(parseObject("""{"aspects":[{"id":"16:9","label":"L","ready":true}],"resolutions":[{"id":"1080p","label":"1080p"}]$extra}"""))
    private val on = caps(""","motion_style":{"param":"motion_style","available":true,"default":"calm","options":[{"id":"calm","label":"Calm","note":"Slow and steady."},{"id":"dynamic","label":"Dynamic","note":"Cuts on the beat."}],"reduced_motion_param":"reduced_motion"}""").v2
    private val ready = { v2: V2Choice, c: V2Caps, reduced: Boolean -> V2Rules.sendReady(v2, LookChoice(), c, false, false, true, reduced) }

    @Test fun `the row exists only where the server says available`() {
        assertNull(caps("").v2.motion)
        assertNull(caps(""","motion_style":{"available":false,"options":[]}""").v2.motion)
        assertNull(caps(""","motion_style":"yes"""").v2.motion)
        assertTrue(V2Rules.motionShown(on)); assertFalse(V2Rules.motionShown(V2Caps.NONE))
        assertEquals("Dynamic", on.motion!!.option("dynamic")!!.label); assertEquals("Cuts on the beat.", on.motion!!.option("dynamic")!!.note)
    }

    @Test fun `only Dynamic is ever sent, Calm sends nothing`() {
        fun fields(v2: V2Choice) = kotlinx.serialization.json.buildJsonObject { V2Rules.putInto(this, v2) }
        assertTrue(fields(ready(V2Choice(), on, false)).isEmpty())
        assertTrue(fields(ready(V2Choice(motionDynamic = false), on, false)).isEmpty())
        assertEquals("dynamic", fields(ready(V2Choice(motionDynamic = true), on, false))["motion_style"]!!.jsonPrimitive.content)
        assertFalse("reduced_motion" in fields(ready(V2Choice(motionDynamic = true), on, false)))
    }

    @Test fun `a hidden choice is kept but never sent`() {
        val r = ready(V2Choice(motionDynamic = true), V2Caps.NONE, false)
        assertFalse(r.motionDynamic); assertFalse(r.motionReduced)
    }

    @Test fun `a phone that reduces motion sends reduced_motion instead and never Dynamic`() {
        val r = ready(V2Choice(motionDynamic = true), on, true)
        assertFalse(r.motionDynamic); assertTrue(r.motionReduced)
        val body = kotlinx.serialization.json.buildJsonObject { V2Rules.putInto(this, r) }
        assertEquals("true", body["reduced_motion"]!!.jsonPrimitive.content); assertFalse("motion_style" in body)
        // Calm with reduced motion on sends nothing at all
        assertTrue(kotlinx.serialization.json.buildJsonObject { V2Rules.putInto(this, ready(V2Choice(), on, true)) }.isEmpty())
        // the default of sendReady is the phone's setting
        DeviceMotion.reduced = true
        assertTrue(V2Rules.sendReady(V2Choice(motionDynamic = true), LookChoice(), on, false, false).motionReduced)
    }

    @Test fun `Create, the quote and the review carry it so the price token binds`() {
        val v2 = ready(V2Choice(motionDynamic = true), on, false)
        val gen = GenerateBody.build("tell it", "r1", CreateOptions(v2 = v2), emptyList(), null, emptyList(), null, null, emptyList(), emptyList(), emptyMap(), "tok")
        assertEquals("dynamic", gen["motion_style"]!!.jsonPrimitive.content)
        val q = QuoteRules.inputs(CreateOptions(v2 = v2), emptyList(), emptyMap(), emptyList(), 0, pendingVideoSeconds = emptyList(), usedSeconds = 45)
        assertEquals("dynamic", q.toJson()["motion_style"]!!.jsonPrimitive.content)
        val rev = IntakeRequest("tell it a story please", CreateOptions(v2 = v2), 0, creditsFor = q.toJson()).toJson()
        assertEquals("dynamic", rev["credits_for"]!!.jsonObject["motion_style"]!!.jsonPrimitive.content)
        assertEquals("dynamic", rev["options"]!!.jsonObject["motion_style"]!!.jsonPrimitive.content)
        // Calm: the very same body as before (nothing new on the wire)
        val calm = GenerateBody.build("tell it", "r1", CreateOptions(), emptyList(), null, emptyList(), null, null, emptyList(), emptyList(), emptyMap(), null)
        assertFalse("motion_style" in calm); assertFalse("reduced_motion" in calm)
        assertFalse("motion_style" in QuoteRules.inputs(CreateOptions(), emptyList(), emptyMap(), emptyList(), 0, pendingVideoSeconds = emptyList(), usedSeconds = 45).toJson())
        // reduced motion in the quote too
        val qr = QuoteRules.inputs(CreateOptions(v2 = ready(V2Choice(motionDynamic = true), on, true)), emptyList(), emptyMap(), emptyList(), 0, pendingVideoSeconds = emptyList(), usedSeconds = 45).toJson()
        assertEquals("true", qr["reduced_motion"]!!.jsonPrimitive.content); assertFalse("motion_style" in qr)
    }

    @Test fun `a saved request keeps it`() {
        val o = CreateOptions(v2 = V2Choice(motionDynamic = true))
        assertTrue(QueueCodec.decode(QueueCodec.encode(QueuedCreate(id = "q1", owner = null, brief = "x", title = null, options = o, createdAt = 0L)))!!.options.v2.motionDynamic)
        val r = CreateOptions(v2 = V2Choice(motionReduced = true))
        assertTrue(QueueCodec.decode(QueueCodec.encode(QueuedCreate(id = "q2", owner = null, brief = "x", title = null, options = r, createdAt = 0L)))!!.options.v2.motionReduced)
    }

    @Test fun `the knob going off answers 400 cap_motion_unavailable and is its own error`() {
        val api = File("src/main/kotlin/com/videomk/app/core/Api.kt").readText()
        assertTrue(api.contains("\"cap.motion.unavailable\"")); assertTrue(api.contains("ApiError.MotionUnavailable("))
        assertEquals("x", ApiError.MotionUnavailable("x").message)
        val vm = File("src/main/kotlin/com/videomk/app/ui/ComposerViewModel.kt").readText()
        assertTrue(vm.contains("withdrawMotion()"))
    }

    @Test fun `the words exist in both languages and the row marks Dynamic Experimental`() {
        for ((loc, words) in listOf("values" to listOf("Motion", "Calm", "Dynamic"), "values-es" to listOf("Movimiento", "Tranquilo", "Dinámico"))) {
            val x = File("src/main/res/$loc/strings_create_v2.xml").readText()
            for (n in listOf("v2_motion_title", "v2_motion_calm", "v2_motion_dynamic", "v2_motion_reduced")) assertTrue("$n in $loc", "name=\"$n\"" in x)
            for (w in words) assertTrue("$w in $loc", ">$w<" in x)
        }
        val sheet = File("src/main/kotlin/com/videomk/app/ui/VideoSettingsSheet.kt").readText()
        assertTrue(sheet.contains("if (composer.motionShown)")); assertTrue(sheet.contains("v2Motion-dynamic")); assertTrue(sheet.contains("R.string.v2_motion_reduced"))
        assertTrue(sheet.substringAfter("v2Motion-dynamic").substringBefore("}").contains("ExperimentalRules.label"))
    }
}
