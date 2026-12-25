@file:OptIn(androidx.compose.ui.text.ExperimentalTextApi::class)

package com.strictor.mobile.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import com.strictor.mobile.R

object StrictorColors {
    val Ink = Color(0xFF0B0E0C)
    val Ink700 = Color(0xFF2C332D)
    val Ink500 = Color(0xFF5F685F)
    val Ink400 = Color(0xFF8A938A)
    val Ink300 = Color(0xFFAEB5AD)
    val Line = Color(0xFFE5E8E0)
    val LineSoft = Color(0xFFEEF0EA)
    val Paper = Color(0xFFF5F6F1)
    val Paper2 = Color(0xFFECEFE8)
    val White = Color(0xFFFFFFFF)
    val Lime = Color(0xFFD7FF3F)
    val LimeSoft = Color(0xFFEDFFB5)
    val LimeWash = Color(0xFFF7FFE1)
    val LimeDeep = Color(0xFFB9EE1C)
    val Green = Color(0xFF0E9F6E)
    val GreenSoft = Color(0xFFE1F7EC)
    val GreenText = Color(0xFF0A7F56)
    val Amber = Color(0xFFF2A900)
    val AmberText = Color(0xFF9A6400)
    val AmberSoft = Color(0xFFFFF1D2)
    val Red = Color(0xFFE8324A)
    val RedText = Color(0xFFC8203A)
    val RedSoft = Color(0xFFFFE4E8)
    val Lilac = Color(0xFFB9A7FF)
    val LilacSoft = Color(0xFFEEE9FF)
    val LilacText = Color(0xFF5B45C9)
    val SkySoft = Color(0xFFE6F4FF)
    val SkyText = Color(0xFF135D93)
    val OverlayBg = Color(0xFF0F0E0C)
    val OverlayPanel = Color(0xFF1B1712)
    val OverlayText = Color(0xFFF1E9DA)
    val OverlayMuted = Color(0xFFA79C8B)
    val OverlayDim = Color(0xFF756C5F)
    val Gold = Color(0xFFC9A45C)
    val GoldBright = Color(0xFFE3C07B)
}

private fun manropeFont(weight: Int) = Font(
    R.font.manrope,
    weight = FontWeight(weight),
    style = FontStyle.Normal,
    variationSettings = FontVariation.Settings(FontVariation.weight(weight)),
)

val Manrope: FontFamily = FontFamily(
    manropeFont(400), manropeFont(500), manropeFont(600), manropeFont(700), manropeFont(800),
)

val Unbounded: FontFamily = FontFamily(
    Font(
        R.font.unbounded,
        weight = FontWeight.ExtraBold,
        style = FontStyle.Normal,
        variationSettings = FontVariation.Settings(FontVariation.weight(800)),
    ),
)

val QuoteSerif: FontFamily = FontFamily.Serif

private val LightColors = lightColorScheme(
    primary = StrictorColors.Ink,
    onPrimary = StrictorColors.White,
    secondary = StrictorColors.Lime,
    onSecondary = StrictorColors.Ink,
    background = StrictorColors.Paper,
    onBackground = StrictorColors.Ink,
    surface = StrictorColors.White,
    onSurface = StrictorColors.Ink,
    surfaceVariant = StrictorColors.Paper2,
    onSurfaceVariant = StrictorColors.Ink500,
    outline = StrictorColors.Line,
    error = StrictorColors.Red,
    onError = StrictorColors.White,
)

private val StrictorTypography = Typography(
    headlineLarge = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 30.sp, lineHeight = 36.sp, letterSpacing = (-0.6).sp, color = StrictorColors.Ink),
    headlineMedium = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 25.sp, lineHeight = 31.sp, letterSpacing = (-0.4).sp, color = StrictorColors.Ink),
    headlineSmall = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 21.sp, lineHeight = 27.sp, letterSpacing = (-0.2).sp, color = StrictorColors.Ink),
    titleLarge = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 17.sp, lineHeight = 23.sp, color = StrictorColors.Ink),
    titleMedium = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 15.sp, lineHeight = 20.sp, color = StrictorColors.Ink),
    bodyLarge = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 15.sp, lineHeight = 21.sp, color = StrictorColors.Ink),
    bodyMedium = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.5.sp, lineHeight = 19.sp, color = StrictorColors.Ink),
    bodySmall = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, lineHeight = 16.sp, color = StrictorColors.Ink500),
    labelLarge = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.sp, lineHeight = 18.sp, color = StrictorColors.Ink),
    labelMedium = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 12.sp, lineHeight = 16.sp, color = StrictorColors.Ink),
    labelSmall = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, lineHeight = 14.sp, letterSpacing = 0.3.sp, color = StrictorColors.Ink400),
)

@Composable
fun StrictorTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = LightColors,
        typography = StrictorTypography,
        content = content,
    )
}
