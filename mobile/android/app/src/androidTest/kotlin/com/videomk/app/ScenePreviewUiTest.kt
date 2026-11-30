package com.videomk.app

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToIndex
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.UiDevice
import com.videomk.app.ui.EditorPhase
import com.videomk.app.ui.EditorScreen
import com.videomk.app.ui.EditorViewModel
import com.videomk.app.ui.VideoMkTheme
import org.junit.After
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * R260: the scene pictures in the editor's list and the enlarged view, on the debug build's fake server (`files/fake_posters/` holds the pictures, see scripts/scene-preview-shots.sh; `files/fake_video.mp4`
 * makes the play button work). The pictures are made on the Mac with the real renderer, so the captures show what a person sees. `-e shots <folder>` also takes the captures
 * (Android/data/com.videomk.app/files/looks/<folder>/).
 */
@RunWith(AndroidJUnit4::class)
class ScenePreviewUiTest {
    @get:Rule val rule = createComposeRule()
    private val files get() = InstrumentationRegistry.getInstrumentation().targetContext.filesDir
    private val shots: String? get() = InstrumentationRegistry.getArguments().getString("shots")
    private val device get() = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())

    private fun shot(name: String) {
        val folder = shots ?: return
        Thread.sleep(700)
        val dir = File(InstrumentationRegistry.getInstrumentation().targetContext.getExternalFilesDir(null), "looks/$folder").apply { mkdirs() }
        device.takeScreenshot(File(dir, "$name.png"))
    }

    @Before fun setUp() { assumeTrue("needs the pictures: scripts/scene-preview-shots.sh", File(files, "fake_posters").isDirectory) }
    @After fun tearDown() {}

    private val ctx get() = InstrumentationRegistry.getInstrumentation().targetContext
    private fun str(id: Int, vararg a: Any) = ctx.getString(id, *a)
    private fun desc(n: Int, kind: String, secs: Int) = ctx.resources.getQuantityString(R.plurals.editor_preview_scene_desc, secs, secs, n, 22, kind)
    private val inSheet = hasAnyAncestor(hasTestTag("scenePreviewSheet"))

    private fun open(): EditorViewModel {
        val vm = EditorViewModel("v1", FakeDebugBackend())
        rule.setContent { VideoMkTheme { EditorScreen(vm, onClose = {}) } }
        rule.waitUntil(10_000) { vm.state.value.phase == EditorPhase.Editing && rule.onAllNodesWithTag("beatList").fetchSemanticsNodes().isNotEmpty() }
        rule.waitUntil(5_000) { rule.onAllNodesWithTag("sceneTileButton").fetchSemanticsNodes().isNotEmpty() }
        Thread.sleep(500)   // the pictures decode
        return vm
    }

    @Test fun theListShowsAPictureOnEverySceneAndTalkBackSaysWhat() {
        open()
        rule.onAllNodesWithTag("sceneTileButton").onFirst().assertIsDisplayed()
        rule.onNodeWithContentDescription(desc(1, str(R.string.editor_scene_title), 7)).assertExists()
        rule.onNodeWithContentDescription(desc(2, str(R.string.editor_scene_gallery), 9)).assertExists()
        shot("01-list")
    }

    @Test fun theListStaysLightWithManyScenes() {
        open()
        rule.onNodeWithTag("beatList").performScrollToIndex(21)
        rule.waitForIdle()
        rule.onNodeWithContentDescription(str(R.string.editor_preview_scene_desc_no_length, 22, 22, "").substringBefore(","), substring = true).assertExists()
    }

    @Test fun tappingAPictureOpensTheEnlargedViewWithArrowsNarrationAndEditWords() {
        val vm = open()
        vm.setNarration("b1", "These are my own new words for the second scene, typed just now.")
        rule.waitForIdle(); shot("02-list-edited")
        rule.onAllNodesWithTag("sceneTileButton").onFirst().performClick()
        rule.onNodeWithTag("scenePreviewSheet").assertIsDisplayed()
        rule.onNode(hasText(str(R.string.editor_preview_title, 1, 22)) and inSheet).assertIsDisplayed()
        rule.onNodeWithContentDescription(str(R.string.editor_preview_prev)).assertIsNotEnabled()
        rule.onNodeWithContentDescription(str(R.string.editor_preview_next)).assertIsEnabled()
        shot("03-sheet")
        rule.onNodeWithContentDescription(str(R.string.editor_preview_next)).performClick()
        rule.onNode(hasText(str(R.string.editor_preview_title, 2, 22)) and inSheet).assertIsDisplayed()
        rule.onNode(hasText("These are my own new words for the second scene, typed just now.") and inSheet).assertIsDisplayed()   // the narration under the picture is the person's current text
        rule.onNode(hasText(str(R.string.editor_edited)) and inSheet).assertIsDisplayed()
        shot("04-sheet-edited-scene")
        rule.onNodeWithTag("sceneEditWords").performClick()
        rule.waitUntil(5_000) { rule.onAllNodesWithTag("narrationField").fetchSemanticsNodes().isNotEmpty() }   // back in the field of THAT scene
        rule.onAllNodesWithTag("scenePreviewSheet").assertCountEquals0()
    }

    @Test fun theSceneCanBePlayedMutedWithASoundSwitchWhenTheVideoIsThere() {
        assumeTrue("needs files/fake_video.mp4", File(files, "fake_video.mp4").exists())
        open()
        rule.onAllNodesWithTag("sceneTileButton").onFirst().performClick()
        rule.onNodeWithContentDescription(str(R.string.editor_preview_play)).assertIsDisplayed().performClick()
        rule.waitUntil(8_000) { rule.onAllNodesWithContentDescription(str(R.string.editor_preview_sound_on)).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithContentDescription(str(R.string.editor_preview_sound_on)).assertIsDisplayed().performClick()
        rule.onNodeWithContentDescription(str(R.string.editor_preview_sound_off)).assertIsDisplayed()
        shot("05-playing")
        Thread.sleep(3_500)   // the scene is 3 s long: it ends and the picture is back, with the play button
        rule.onNodeWithContentDescription(str(R.string.editor_preview_play)).assertIsDisplayed()
    }

    @Test fun theSheetClosesWithTheCloseButtonAndTheListIsStillThere() {
        open()
        rule.onAllNodesWithTag("sceneTileButton").onFirst().performClick()
        rule.onNode(hasContentDescription(str(R.string.common_close)) and inSheet).performClick()
        rule.waitForIdle()
        rule.onAllNodesWithTag("scenePreviewSheet").assertCountEquals0()
        rule.onNodeWithTag("beatList").assertIsDisplayed()
    }
}

private fun androidx.compose.ui.test.SemanticsNodeInteractionCollection.assertCountEquals0() = this.assertCountEquals(0)
