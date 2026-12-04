package com.videomk.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.LinkState
import com.videomk.app.core.WebLink

/**
 * R475 (docs/WEB_ADDRESS_INPUT.md section 10): the "Use this page" card, the twin of the attached-text chip. Reading (the site and a progress line), ready (kicker, title in two lines at most,
 * "site · N words", the long-page cost, the retelling hint), refused (the site as the title, the plain sentence, "Nothing was charged.", Try again only where it helps). One remove button (48 dp).
 */
@Composable
internal fun LinkCard(state: LinkState, replaced: Boolean, onRemove: () -> Unit, onRetry: () -> Unit) {
    val shape = RoundedCornerShape(20.dp)
    val failed = state as? LinkState.Failed
    Column(
        Modifier.fillMaxWidth().clip(shape).background(Vmk.colors.surface).border(1.dp, if (failed != null) Vmk.colors.warning else Vmk.colors.outline, shape).padding(12.dp).testTag("linkCard"),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        when (state) {
            is LinkState.Reading -> {
                val spoken = stringResource(R.string.link_a11y_reading, state.site)
                Header(stringResource(R.string.link_reading), state.site, onRemove, Modifier.semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite; contentDescription = spoken })
                if (reduceMotion(LocalContext.current)) Text(stringResource(R.string.common_loading), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
                else LinearProgressIndicator(Modifier.fillMaxWidth().testTag("linkProgress"), color = Vmk.colors.primary, trackColor = Vmk.colors.surface3)
            }
            is LinkState.Ready -> {
                val r = state.ready
                val spoken = stringResource(R.string.link_a11y_ready, r.source.title.ifBlank { r.source.site })
                Header(stringResource(R.string.link_use), r.source.title.ifBlank { r.source.site }, onRemove, Modifier.semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite; contentDescription = spoken })
                Text(
                    stringResource(R.string.link_facts, r.source.site, pluralStringResource(R.plurals.link_words, r.words, r.words).replace(r.words.toString(), java.text.NumberFormat.getIntegerInstance(com.videomk.app.core.Txt.locale).format(r.words))),
                    style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.padding(start = 36.dp).testTag("linkFacts"),
                )
                if (r.credits > 0) Text(
                    stringResource(R.string.link_cost, pluralStringResource(R.plurals.link_pages, r.pages, r.pages), pluralStringResource(R.plurals.options_credits, r.credits, r.credits)),
                    style = MaterialTheme.typography.bodySmall, color = Vmk.colors.text, modifier = Modifier.padding(start = 36.dp).testTag("linkCost"),
                )
                Text(stringResource(R.string.link_hint), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.padding(start = 36.dp))
                if (replaced) Text(stringResource(R.string.link_replaced), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.padding(start = 36.dp))
            }
            is LinkState.Failed -> {
                Header(failed!!.site.ifBlank { stringResource(R.string.link_label) }, null, onRemove, Modifier, warning = true)
                Column(Modifier.padding(start = 36.dp).semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite }, verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text(stringResource(WebLink.problemRes(state.code)), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.testTag("linkError"))
                    Text(stringResource(R.string.link_nothing_charged, state.site.ifBlank { stringResource(R.string.link_label) }), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
                }
                if (WebLink.canRetry(state.code)) Box(Modifier.padding(start = 24.dp)) { TextAction(stringResource(R.string.common_try_again), onRetry, Modifier.testTag("linkRetry")) }
            }
            LinkState.Idle -> {}
        }
    }
}

@Composable
private fun Header(kicker: String, title: String?, onRemove: () -> Unit, modifier: Modifier, warning: Boolean = false) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Box(Modifier.size(24.dp), contentAlignment = Alignment.Center) { Icon(if (warning) Sym.Warning else Sym.Link, null, tint = if (warning) Vmk.colors.warning else Vmk.colors.primary, modifier = Modifier.size(22.dp)) }
        Column(modifier.weight(1f)) {
            Text(kicker, style = if (title == null) MaterialTheme.typography.titleMedium else MaterialTheme.typography.labelMedium, fontWeight = if (title == null) FontWeight.Bold else FontWeight.SemiBold,
                color = if (title == null) Vmk.colors.text else Vmk.colors.primary, maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.testTag("linkKicker"))
            if (title != null) Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, color = Vmk.colors.text, maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.testTag("linkTitle"))
        }
        GlassIconButton(Sym.Close, stringResource(R.string.link_remove), onRemove, Modifier.testTag("linkRemove"))
    }
}
