package com.strictor.mobile.monitor

import android.view.accessibility.AccessibilityNodeInfo
import com.strictor.mobile.core.PageKeys

data class BrowserPageInfo(val url: String = "", val title: String = "", val signature: String = "")

/**
 * Reads the current page address/title/fingerprint from a browser's accessibility tree.
 * Firefox exposes the address in the contentDescription of ADDRESSBAR_URL_BOX
 * (e.g. " m.youtube.com/watch?v=... Search or enter address"); Chrome uses
 * the url_bar node text.
 *
 * Traversal is breadth-first and bounded: the toolbar nodes are shallow, so the address
 * is found quickly even on very long pages (a DFS used to exhaust its node budget inside
 * the page content on wikiHow/StackOverflow before reaching the address bar).
 */
object BrowserPages {
    private const val MAX_NODES = 1200
    private const val MAX_DEPTH = 50
    private val titleSuffixes = listOf(" - YouTube", " - YouTube Music", " - YouTube Детям", " - YouTube Kids")

    private fun isAddressNodeId(id: String): Boolean =
        id.contains("url_bar") || id.contains("addressbar_url") || id.contains("address_bar") ||
            id.contains("toolbar_url") || id.contains("mozac_browser_toolbar_url") || id.contains("urlview")

    fun extract(root: AccessibilityNodeInfo?): BrowserPageInfo {
        if (root == null) return BrowserPageInfo()
        var url = ""
        var title = ""
        var visited = 0
        var foundAddressWithHint = false
        val texts = LinkedHashSet<String>()

        val queue = ArrayDeque<Pair<AccessibilityNodeInfo, Int>>()
        queue.add(root to 0)
        while (queue.isNotEmpty() && visited < MAX_NODES) {
            val (node, depth) = queue.removeFirst()
            visited++
            val id = (node.viewIdResourceName ?: "").lowercase()
            val text = node.text?.toString()?.trim().orEmpty()
            val desc = node.contentDescription?.toString()?.trim().orEmpty()

            // Visible page texts for the SPA content fingerprint (toolbar/address bar excluded).
            if (text.length in 3..160 && texts.size < 70 && !PageKeys.looksLikeUrl(text) &&
                !isAddressNodeId(id) && !id.contains("tabcounter") && !id.contains("toolbar")
            ) {
                texts.add(text)
            }

            if (url.isEmpty()) {
                if (isAddressNodeId(id)) {
                    val fromText = PageKeys.cleanAddress(text)
                    val fromDesc = PageKeys.cleanAddress(desc)
                    if (fromText.isNotEmpty()) url = fromText
                    else if (fromDesc.isNotEmpty()) url = fromDesc
                    if (url.isNotEmpty()) foundAddressWithHint = true
                } else if (!foundAddressWithHint && desc.isNotEmpty() && id.isEmpty()) {
                    // Fallback for Fenix builds whose address bar lost its test tag:
                    // " <url>. Search or enter address"
                    val low = desc.lowercase()
                    if (low.contains("search or enter address") || low.contains("поиск или введите адрес") || low.contains("поиск или адрес")) {
                        val cand = PageKeys.cleanAddress(desc)
                        if (cand.isNotEmpty()) url = cand
                    }
                }
            }
            if (title.isEmpty() && text.isNotEmpty() && text.length in 4..220) {
                for (suffix in titleSuffixes) {
                    if (text.endsWith(suffix, ignoreCase = true) && text.length > suffix.length + 2) {
                        title = text.dropLast(suffix.length).trim()
                        break
                    }
                }
            }

            if (depth < MAX_DEPTH) {
                val count = node.childCount
                for (i in 0 until count) {
                    if (visited + queue.size >= MAX_NODES) break
                    val child = runCatching { node.getChild(i) }.getOrNull() ?: continue
                    queue.add(child to depth + 1)
                }
            }
        }
        val signature = buildString {
            if (title.isNotBlank()) append("T:").append(title).append('\n')
            texts.forEach { append(it).append('\n') }
        }.trim().take(900)
        return BrowserPageInfo(url = url, title = title, signature = signature)
    }
}
