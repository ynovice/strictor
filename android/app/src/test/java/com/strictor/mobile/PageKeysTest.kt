package com.strictor.mobile

import com.strictor.mobile.core.PageKeys
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PageKeysTest {

    @Test fun `youtube url keeps identity and drops volatile params`() {
        assertEquals(
            "m.youtube.com/watch?v=wDmPgXhlDIg",
            PageKeys.normalizeUrl("m.youtube.com/watch?v=wDmPgXhlDIg&t=40s&pp=ygUP0YPRgNC-0LogcHl0aG9u"),
        )
        assertEquals("m.youtube.com/watch?v=wDmPgXhlDIg", PageKeys.normalizeUrl("https://m.youtube.com/watch?v=wDmPgXhlDIg#comments"))
        // Different videos must never collide.
        assertTrue(
            PageKeys.normalizeUrl("m.youtube.com/watch?v=AAA") != PageKeys.normalizeUrl("m.youtube.com/watch?v=BBB"),
        )
    }

    @Test fun `firefox address description is parsed`() {
        assertEquals(
            "m.youtube.com/watch?v=wDmPgXhlDIg",
            PageKeys.cleanAddress(" m.youtube.com/watch?v=wDmPgXhlDIg. Search or enter address"),
        )
        assertEquals("youtube.com", PageKeys.cleanAddress("youtube.com"))
        assertEquals("", PageKeys.cleanAddress("Search or enter address"))
        assertEquals("", PageKeys.cleanAddress(""))
    }

    @Test fun `content signature detects major spa changes only`() {
        val lesson = "T:Python\nPython полный курс уроки программирования функции списки словари"
        org.junit.Assert.assertFalse(PageKeys.isMajorContentChange(lesson, lesson))
        org.junit.Assert.assertFalse(PageKeys.isMajorContentChange(lesson, lesson + " лайк"))
        org.junit.Assert.assertTrue(PageKeys.isMajorContentChange(lesson, "T:Смешные коты\nСмешные коты приколы мемы реакции стрим нарезка"))
        org.junit.Assert.assertFalse(PageKeys.isMajorContentChange("", ""))
        org.junit.Assert.assertTrue(PageKeys.isMajorContentChange("", "Смешные коты приколы мемы реакции"))
        org.junit.Assert.assertFalse(PageKeys.isMajorContentChange("Смешные коты приколы мемы реакции", ""))
        // Splash stub -> real page is a major change; real page -> stub is not.
        org.junit.Assert.assertTrue(PageKeys.isMajorContentChange("Firefox", "Python полный курс уроки программирования функции"))
        org.junit.Assert.assertFalse(PageKeys.isMajorContentChange("Python полный курс уроки программирования функции", "Firefox"))
        org.junit.Assert.assertTrue(PageKeys.isThinSignature("Firefox"))
        org.junit.Assert.assertFalse(PageKeys.isThinSignature("Python полный курс уроки программирования"))
    }

    @Test fun `generic urls normalize host path and selected query`() {
        assertEquals(
            "example.com/article?id=5",
            PageKeys.normalizeUrl("https://www.example.com/article/?utm_source=x&id=5#top"),
        )
        assertEquals("example.com", PageKeys.normalizeUrl("http://example.com/"))
        assertTrue(PageKeys.looksLikeUrl("m.youtube.com/watch?v=abc"))
        assertTrue(PageKeys.looksLikeUrl("127.0.0.1:8765/spa.html"))
        assertEquals("127.0.0.1:8765/spa.html", PageKeys.normalizeUrl("http://127.0.0.1:8765/spa.html#x"))
        assertFalse(PageKeys.looksLikeUrl("Python — полный курс для начинающих"))
    }
}
