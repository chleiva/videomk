package com.videomk.app

import android.content.res.Configuration
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.unit.dp
import androidx.test.platform.app.InstrumentationRegistry
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.PendingVideo
import com.videomk.app.core.StringProvider
import com.videomk.app.ui.PendingCard
import com.videomk.app.ui.VideoMkTheme
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.After
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import java.io.File
import java.util.Locale

/**
 * R293: the Videos card of a request that waits says what it waits for, in English and Spanish, and only the counting state offers "Try now". Pure Compose (the real PendingCard,
 * the real strings and theme), no server, no account, no model: USD 0. Screenshots go to the app's external files dir (`shots/r293_*.png`).
 */
class WaitingCardUiTest {
    @get:Rule val rule = createComposeRule()

    private val lang = mutableStateOf("en")
    private val state = mutableStateOf<PendingVideo.State>(PendingVideo.State.Waiting)
    private var taps = 0

    private val original = com.videomk.app.core.Txt.provider
    /** The words that are not composables (QueueWords) follow the language this test shows, as the app's own provider follows the person's choice. */
    @Before fun followTheShownLanguage() {
        val app = InstrumentationRegistry.getInstrumentation().targetContext
        com.videomk.app.core.Txt.provider = object : StringProvider {
            private fun ctx() = com.videomk.app.data.AppLanguage.localized(app, lang.value)
            override val locale: Locale get() = Locale.forLanguageTag(lang.value)
            override fun string(id: Int, args: Array<out Any>): String = ctx().resources.getString(id, *args)
            override fun plural(id: Int, count: Int, args: Array<out Any>): String = ctx().resources.getQuantityString(id, count, *args)
        }
    }
    @After fun putBack() { com.videomk.app.core.Txt.provider = original }

    /** One composition for the whole test; the language and the state are changed under it. */
    private fun host() {
        rule.setContent {
            val base = LocalContext.current
            val cfg = Configuration(androidx.compose.ui.platform.LocalConfiguration.current).apply { setLocale(Locale.forLanguageTag(lang.value)) }
            CompositionLocalProvider(LocalContext provides base.createConfigurationContext(cfg)) {
                VideoMkTheme(dark = false) { androidx.compose.foundation.layout.Box(Modifier.background(androidx.compose.ui.graphics.Color.White)) {
                    Column(Modifier.width(360.dp).padding(12.dp)) {
                        PendingCard(PendingVideo(id = "r293", brief = "Two short clips and a few pictures of bees in a forest", options = CreateOptions(), photoCount = 3, state = state.value), onRetry = {}, onDismiss = {}, onTryNow = { taps++ })
                    }
                } }
            }
        }
    }

    private fun show(l: String, s: PendingVideo.State) { rule.runOnUiThread { lang.value = l; state.value = s }; rule.waitForIdle() }

    private fun shot(name: String) {
        val dir = File(InstrumentationRegistry.getInstrumentation().targetContext.getExternalFilesDir(null), "shots").apply { mkdirs() }
        File(dir, "$name.png").outputStream().use { rule.onRoot().captureToImage().asAndroidBitmap().compress(android.graphics.Bitmap.CompressFormat.PNG, 100, it) }
    }

    @Test fun everyReasonSaysItInEnglishAndSpanish() {
        val cases = listOf(
            Triple("a_starting", { PendingVideo.State.Waiting }, "Sending your request…" to "Enviando tu solicitud…"),
            Triple("b_videos", { PendingVideo.State.Preparing(2, 12) }, "Getting your videos ready, 3 of 12" to "Preparando tus videos, 3 de 12"),
            Triple("c_countdown", { PendingVideo.State.Retrying(System.currentTimeMillis() + 30_000) }, "A problem on our side. Trying again in 30 seconds" to "Hubo un problema de nuestro lado. Reintentamos en 30 segundos"),
            Triple("c_trying", { PendingVideo.State.Retrying(0) }, "Trying again…" to "Reintentando…"),
            Triple("d_signin", { PendingVideo.State.SignIn }, "Sign in to continue" to "Inicia sesión para continuar"),
        )
        host()
        for ((tag, st, words) in cases) for ((l, text) in listOf("en" to words.first, "es" to words.second)) {
            show(l, st())
            rule.onNodeWithText(text).assertIsDisplayed()
            shot("r293_${tag}_$l")
        }
    }

    @Test fun aVideoThatDidNotUploadSaysWhyAndWhatEachActionDoes() {
        host()
        val one = PendingVideo.State.VideosFailed(1, canRetry = false, why = com.videomk.app.core.WaitWhy.FileGone, staying = 23)
        show("en", one)
        rule.onNodeWithText("1 video didn't upload").assertIsDisplayed(); rule.onNodeWithText("It is not on your phone any more.").assertIsDisplayed()
        rule.onNodeWithText("Skip it and make the video with the other 23").assertIsDisplayed(); rule.onNodeWithText("Skip it").assertIsDisplayed()
        rule.onAllNodesWithTagCount("pendingRetryVideos", 0)   // nothing to try again for a file that is gone
        shot("r293_e_failed_one_en")
        show("es", one)
        rule.onNodeWithText("1 video no se subió").assertIsDisplayed(); rule.onNodeWithText("Ya no está en tu teléfono.").assertIsDisplayed()
        rule.onNodeWithText("Sin él, el video se hace con los otros 23").assertIsDisplayed()
        shot("r293_e_failed_one_es")
        show("en", PendingVideo.State.VideosFailed(3, canRetry = true, why = com.videomk.app.core.WaitWhy.Connection, staying = 20))
        rule.onNodeWithText("3 videos didn't upload").assertIsDisplayed(); rule.onNodeWithText("They stopped because the connection was lost.").assertIsDisplayed()
        rule.onNodeWithText("Skip them and make the video with the other 20").assertIsDisplayed(); rule.onNodeWithTag("pendingRetryVideos").assertIsDisplayed()
        shot("r293_e_failed_many_en")
        show("en", PendingVideo.State.VideosFailed(1, canRetry = true, staying = 0))   // reason not known, nothing else in the video
        rule.onNodeWithText("1 video didn't upload").assertIsDisplayed(); rule.onAllNodesWithTagCount("pendingSkipVideos", 0); rule.onAllNodesWithTagCount("pendingSkipLine", 0)
    }

    @Test fun theMediaPanelSaysWhenTheNextAutomaticTryIsAndOffersTryNow() {
        var taps = 0
        val now = System.currentTimeMillis()
        val ui = com.videomk.app.core.RawUi(total = 25, done = 7, waiting = 18, active = true, retrying = 3, retryAt = now + 30_000, bytesSent = 300, bytesTotal = 1000)
        rule.setContent {
            val base = LocalContext.current
            val cfg = Configuration(androidx.compose.ui.platform.LocalConfiguration.current).apply { setLocale(Locale.forLanguageTag("en")) }
            CompositionLocalProvider(LocalContext provides base.createConfigurationContext(cfg)) {
                VideoMkTheme(dark = false) { androidx.compose.foundation.layout.Box(Modifier.background(androidx.compose.ui.graphics.Color.White)) { Column(Modifier.width(360.dp).padding(12.dp)) {
                    com.videomk.app.ui.RawHeader(ui, onPause = {}, onResume = {}, onCancelAll = {}, onMobileData = {}, onTryNow = { taps++ })
                } } }
            }
        }
        rule.onNodeWithText("A problem on our side. Trying again in 30 seconds").assertIsDisplayed()
        shot("r293_f_media_panel_retry_en")
        rule.onNodeWithTag("addTryNow").assertIsDisplayed().performClick(); assertEquals(1, taps)
    }

    @Test fun onlyTheCountingCardOffersTryNowAndItWorks() {
        host()
        show("en", PendingVideo.State.Retrying(System.currentTimeMillis() + 60_000))
        rule.onNodeWithTag("pendingTryNow").assertIsDisplayed().performClick()
        assertEquals(1, taps)
        for (s in listOf(PendingVideo.State.Waiting, PendingVideo.State.Retrying(0), PendingVideo.State.SignIn, PendingVideo.State.Preparing(0, 2))) {
            show("en", s); rule.onAllNodesWithTagCount("pendingTryNow", 0)
        }
    }

    private fun secondsShown(): Int {
        val node = rule.onNode(androidx.compose.ui.test.hasText("Trying again in", substring = true)).fetchSemanticsNode()
        return Regex("in (\\d+) second").find(node.config[androidx.compose.ui.semantics.SemanticsProperties.Text].joinToString(""))!!.groupValues[1].toInt()
    }

    @Test fun theCountdownTicksOnItsOwnOncePerSecondAndStopsWhenDue() {
        host()
        rule.mainClock.autoAdvance = false   // the card's timer runs on the test clock: it is moved by hand, one second at a time, beside the real clock the card reads
        rule.runOnUiThread { lang.value = "en"; state.value = PendingVideo.State.Retrying(System.currentTimeMillis() + 3_900) }
        rule.mainClock.advanceTimeByFrame(); rule.mainClock.advanceTimeByFrame()
        val first = secondsShown()
        assertTrue("starts near 4: $first", first in 3..4)
        Thread.sleep(1_100); rule.mainClock.advanceTimeBy(1_000)
        val second = secondsShown(); assertTrue("counts down: $first then $second", second < first)
        Thread.sleep(3_000); rule.mainClock.advanceTimeBy(1_000)
        rule.onNodeWithText("Trying again…").assertIsDisplayed()   // due: no countdown any more
        rule.onAllNodesWithTagCount("pendingTryNow", 0)
    }

    private fun androidx.compose.ui.test.junit4.ComposeContentTestRule.onAllNodesWithTagCount(tag: String, expected: Int) =
        assertEquals(tag, expected, onAllNodes(androidx.compose.ui.test.hasTestTag(tag)).fetchSemanticsNodes().size)

}
