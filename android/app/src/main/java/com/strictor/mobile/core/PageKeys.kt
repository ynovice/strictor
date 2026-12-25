package com.strictor.mobile.core

/** URL helpers used to make browser cache entries page-specific instead of package-wide. */
object PageKeys {
    private val hostLike = Regex(
        "^(?:https?://)?(?:(?:[a-z0-9-]+\\.)+[a-z]{2,}|(?:\\d{1,3}\\.){3}\\d{1,3})(?::\\d+)?(?:[/?#]\\S*)?$",
        RegexOption.IGNORE_CASE,
    )
    private val dropParams = setOf(
        "t", "pp", "si", "feature", "ref", "ref_src",
        "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
        "fbclid", "gclid",
    )

    fun looksLikeUrl(raw: String): Boolean {
        val t = raw.trim().trimEnd('.', ',', ';', ')', ']')
        if (t.isEmpty() || t.length > 400 || t.any { it.isWhitespace() }) return false
        return hostLike.matches(t)
    }

    /** Extracts an address from a browser address-bar text or content description. */
    fun cleanAddress(raw: String): String {
        val t = raw.trim()
        if (t.isEmpty()) return ""
        val first = t.substringBefore(' ').trim().trimEnd('.', ',', ';', ')', ']')
        if (looksLikeUrl(first)) return first
        for (marker in listOf(" Search or enter address", " Поиск или введите адрес", " Поиск или адрес")) {
            val idx = t.indexOf(marker, ignoreCase = true)
            if (idx > 0) {
                val candidate = t.substring(0, idx).trim().trimEnd('.', ',', ';')
                if (looksLikeUrl(candidate)) return candidate
            }
        }
        return ""
    }

    /**
     * Stable page identifier for the verdict cache: lowercased host/path without volatile
     * query parameters (YouTube's t/pp/si, UTM tags, etc.). Two different videos or articles
     * always produce different keys; reopening the same page produces the same key.
     */
    private val wordRegex = Regex("[\\p{L}\\p{N}]{4,}")

    private fun words(s: String): Set<String> =
        wordRegex.findAll(s.lowercase()).map { it.value }.toSet()

    /**
     * True when two page-text fingerprints share too few words — i.e. an SPA loaded
     * substantially different content without changing the URL (Jaccard < 0.35).
     * Small dynamic changes (a comment, a counter, video controls) stay above the threshold.
     */
    fun isMajorContentChange(oldSig: String, newSig: String): Boolean {
        val a = oldSig.trim()
        val b = newSig.trim()
        if (a == b) return false
        val wa = words(a)
        val wb = words(b)
        // Content grew from a splash/stub ("Firefox", blank) to a real page: always reclassify.
        if (wa.size < 3) return wb.size >= 3
        if (wb.size < 3) return false
        val inter = wa.count { it in wb }
        val union = wa.size + wb.size - inter
        return union > 0 && inter.toDouble() / union.toDouble() < 0.35
    }

    /** True while the page fingerprint has fewer than 3 meaningful words (splash/blank/loading). */
    fun isThinSignature(sig: String): Boolean = words(sig).size < 3

    fun normalizeUrl(raw: String): String {
        val cleaned = cleanAddress(raw)
        if (cleaned.isEmpty()) return ""
        var u = cleaned
        val scheme = u.indexOf("://")
        if (scheme >= 0) u = u.substring(scheme + 3)
        u = u.substringBefore('#')
        val cut = u.indexOfAny(charArrayOf('/', '?'))
        val host = (if (cut >= 0) u.substring(0, cut) else u).lowercase().removePrefix("www.")
        if (host.isEmpty()) return ""
        var rest = if (cut >= 0) u.substring(cut) else ""
        if (rest.startsWith("?")) rest = "/$rest"
        val q = rest.indexOf('?')
        val path = (if (q >= 0) rest.substring(0, q) else rest).trimEnd('/')
        val kept = if (q >= 0) {
            rest.substring(q + 1).split('&')
                .filter { it.isNotBlank() && it.substringBefore('=').lowercase() !in dropParams }
                .sorted()
        } else emptyList()
        val query = if (kept.isEmpty()) "" else "?" + kept.joinToString("&")
        return (host + path + query).take(300)
    }
}
