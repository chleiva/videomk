package com.videomk.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.background
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.ConsentsController
import kotlinx.coroutines.launch

/**
 * The question before the first upload with time or place data (R351, docs/R351_CODE_NOTES.md). The owner's question, one plain paragraph on what it is used for and what we do not do, two buttons of
 * equal weight ("Allow", "Not now"), the privacy page. Nothing is ticked, nothing is hidden, and swiping the sheet away is "Not now". The app works fully without it.
 */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.ui.ExperimentalComposeUiApi::class)
@Composable
fun PhotoMetaSheet(consents: ConsentsController) {
    val phase by consents.phase.collectAsState()
    val working = phase is ConsentsController.Phase.Working
    val scope = rememberCoroutineScope()
    val uri = LocalUriHandler.current
    val privacy = stringResource(R.string.consent_privacy_url)
    ModalBottomSheet(
        onDismissRequest = { if (!working) consents.dismiss() },
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true, confirmValueChange = { !working }),
        shape = RoundedCornerShape(topStart = 30.dp, topEnd = 30.dp), containerColor = Vmk.colors.surface,
    ) {
        Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 20.dp).padding(bottom = 16.dp).semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("photoMetaSheet")) {
            Column(Modifier.weight(1f, fill = false).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(stringResource(R.string.consent_photo_title), style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold, color = Vmk.colors.text, modifier = Modifier.padding(top = 8.dp).semantics { heading() }.testTag("photoMetaTitle"))
                Text(stringResource(R.string.consent_photo_ask), style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.SemiBold, color = Vmk.colors.text, modifier = Modifier.testTag("photoMetaAsk"))
                Text(stringResource(R.string.consent_photo_why), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.testTag("photoMetaWhy"))
                Text(stringResource(R.string.consent_photo_not), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.testTag("photoMetaNot"))
                Text(stringResource(R.string.consent_photo_works), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text)
                TextButton(onClick = { runCatching { uri.openUri(privacy) } }, modifier = Modifier.heightIn(min = 48.dp).testTag("photoMetaPrivacy")) {
                    Text(stringResource(R.string.consent_privacy_link), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.primary)
                }
                (phase as? ConsentsController.Phase.Failed)?.let { f ->
                    Text(f.message, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text,
                        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(Vmk.colors.dangerContainer).padding(12.dp).semantics { liveRegion = LiveRegionMode.Polite }.testTag("photoMetaError"))
                }
            }
            Spacer(Modifier.size(12.dp))
            // two equal buttons: the same style and size (no pale "Not now" next to a bright "Allow")
            PhotoMetaButton(stringResource(R.string.consent_photo_allow), working, "photoMetaAllow") { scope.launch { consents.answer(true) } }
            Spacer(Modifier.size(8.dp))
            PhotoMetaButton(stringResource(R.string.consent_not_now), false, "photoMetaNotNow", enabled = !working) { scope.launch { consents.answer(false) } }
        }
    }
}

@Composable
private fun PhotoMetaButton(label: String, working: Boolean, tag: String, enabled: Boolean = true, onClick: () -> Unit) {
    PrimaryButton(if (working) stringResource(R.string.consent_working) else label, onClick, Modifier.testTag(tag), enabled = enabled && !working) {
        if (working) { CircularProgressIndicator(Modifier.size(20.dp), color = androidx.compose.material3.LocalContentColor.current, strokeWidth = 2.dp); Spacer(Modifier.padding(4.dp)) }
        Text(if (working) stringResource(R.string.consent_working) else label, style = MaterialTheme.typography.titleMedium, color = androidx.compose.material3.LocalContentColor.current)
    }
}

/** The first-upload sheet, over whatever screen asked: shown while the controller says it is asking. Registers itself so a question is only asked where something can answer it. */
@Composable
fun PhotoMetaHost(consents: ConsentsController) {
    DisposableEffect(consents) { val off = consents.attachHost(); onDispose { off() } }
    val asking by consents.asking.collectAsState()
    if (asking) PhotoMetaSheet(consents)
}

/** The Settings switch for the time and place of photos and videos (R351): OFF until the person says yes, a plain line under it says what is on or off now, and the switch is the withdraw path. */
@Composable
internal fun PhotoMetaRows(consents: ConsentsController) {
    val status by consents.status.collectAsState()   // read so the rows redraw when the server answers
    val phase by consents.phase.collectAsState()
    val scope = rememberCoroutineScope()
    androidx.compose.runtime.LaunchedEffect(Unit) { consents.refresh() }
    val on = status?.photoMeta?.granted == true
    VmkRow(stringResource(R.string.settings_photo_meta), Modifier.testTag("photoMetaSwitch"), icon = Sym.Image, subtitle = consents.photoMetaLine, checked = on,
        onCheckedChange = { v -> if (phase !is ConsentsController.Phase.Working) scope.launch { consents.setPhotoMeta(v) } })
}

/** News and offers by email (R351): an unticked, separate choice with proof on the server (when, wording version, channel, IP); off until chosen; the switch is the unsubscribe path. */
@Composable
internal fun MarketingRow(consents: ConsentsController) {
    val status by consents.status.collectAsState()
    val phase by consents.phase.collectAsState()
    val scope = rememberCoroutineScope()
    val on = status?.marketing?.granted == true
    VmkRow(stringResource(R.string.settings_marketing), Modifier.testTag("marketingSwitch"), icon = Sym.Mail, subtitle = consents.marketingLine, checked = on,
        onCheckedChange = { v -> if (phase !is ConsentsController.Phase.Working) scope.launch { consents.setMarketing(v) } })
}
