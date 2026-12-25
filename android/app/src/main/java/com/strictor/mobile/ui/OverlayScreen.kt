package com.strictor.mobile.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.CloudOff
import androidx.compose.material.icons.rounded.HourglassBottom
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.strictor.mobile.R
import com.strictor.mobile.core.BlockRequest
import com.strictor.mobile.core.Categories
import com.strictor.mobile.core.Texts
import com.strictor.mobile.core.TimeUtil
import com.strictor.mobile.ui.components.BrandWordmark
import com.strictor.mobile.ui.components.LogoMark
import com.strictor.mobile.ui.components.StatusChip
import com.strictor.mobile.ui.theme.Manrope
import com.strictor.mobile.ui.theme.QuoteSerif
import com.strictor.mobile.ui.theme.StrictorColors
import kotlinx.coroutines.delay
import kotlin.math.ceil

@Composable
fun OverlayScreen(request: BlockRequest, onAction: (String) -> Unit) {
    val offline = request.offline
    val startedAt = remember { System.currentTimeMillis() }
    var nowMs by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) {
        while (true) {
            nowMs = System.currentTimeMillis()
            delay(200)
        }
    }
    val elapsed = (nowMs - startedAt) / 1000f
    val unlocked = elapsed >= request.lockSeconds
    val remaining = ceil((request.lockSeconds - elapsed).coerceAtLeast(0f)).toInt()

    val catLabel = request.categoryLabel.takeIf { it.isNotBlank() } ?: Categories.label(request.verdict.category)
    val reason = Texts.decisionReason(request.decision, catLabel).takeIf { it.isNotBlank() } ?: request.verdict.reason
    val statue = if (offline) R.drawable.statue_cato else R.drawable.statue_augustus

    Box(
        Modifier.fillMaxSize().background(StrictorColors.OverlayBg),
    ) {
        // warm stage glow
        Box(
            Modifier.align(Alignment.TopEnd).size(360.dp).background(
                Brush.radialGradient(listOf(Color(0xFF6B4D20).copy(alpha = 0.55f), Color.Transparent))
            )
        )
        Box(
            Modifier.align(Alignment.BottomStart).size(340.dp).background(
                Brush.radialGradient(listOf(Color(0xFF3C2D12).copy(alpha = 0.65f), Color.Transparent))
            )
        )

        // statue hero, top-right
        Box(Modifier.align(Alignment.TopEnd).padding(top = 56.dp).width(244.dp).height(400.dp)) {
            Image(
                painter = painterResource(statue), contentDescription = null,
                contentScale = ContentScale.Fit, alignment = Alignment.TopEnd,
                modifier = Modifier.fillMaxSize(),
            )
            Box(
                Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(150.dp)
                    .background(Brush.verticalGradient(listOf(Color.Transparent, StrictorColors.OverlayBg)))
            )
        }

        Column(Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding().padding(horizontal = 24.dp).padding(top = 14.dp, bottom = 10.dp)) {
            Text(
                if (offline) "STRICTOR  /  СВЯЗЬ С ИИ НАРУШЕНА" else "STRICTOR  /  МОМЕНТ ЯСНОСТИ",
                fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, letterSpacing = 0.4.sp, color = StrictorColors.GoldBright,
            )
            Spacer(Modifier.height(12.dp))
            if (offline) {
                StatusChip("НЕТ СВЯЗИ С DEEPSEEK", Color(0xFF2A2114), StrictorColors.GoldBright, icon = Icons.Rounded.CloudOff, height = 28.dp, fontSize = 10.5.sp)
                Spacer(Modifier.height(14.dp))
                Text("DeepSeek\nнедоступен", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 32.sp, lineHeight = 36.sp, color = StrictorColors.OverlayText)
                Spacer(Modifier.height(10.dp))
                Text(
                    "Без проверки экрана контроль невозможен. Проверьте подключение к интернету или API-ключ.",
                    fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 14.sp, lineHeight = 19.sp, color = Color(0xFFD7CDBB), modifier = Modifier.width(236.dp),
                )
            } else {
                Text(
                    "${catLabel.uppercase()}  ·  ${request.window.displayName}",
                    fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, letterSpacing = 0.4.sp, color = Color(0xFFC9B896),
                )
                Spacer(Modifier.height(5.dp))
                Text(request.window.title.ifBlank { request.window.displayName }, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 15.5.sp, lineHeight = 20.sp, color = StrictorColors.OverlayText, modifier = Modifier.width(170.dp))
            }

            Spacer(Modifier.weight(1f))

            if (offline) {
                Box(
                    Modifier.fillMaxWidth().clip(RoundedCornerShape(20.dp)).background(Color(0xFF1A1611)).border(1.dp, Color(0xFF33291B), RoundedCornerShape(20.dp)).padding(14.dp)
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Rounded.HourglassBottom, null, tint = StrictorColors.GoldBright, modifier = Modifier.size(22.dp))
                        Spacer(Modifier.width(10.dp))
                        Column {
                            Text("Время ожидания истекло", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 12.5.sp, color = StrictorColors.OverlayText)
                            Text("Доверенные приложения работают как обычно", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 11.5.sp, color = StrictorColors.OverlayMuted)
                        }
                    }
                }
                Spacer(Modifier.height(22.dp))
                Text("«Часть исцеления — желание исцелиться.»", fontFamily = QuoteSerif, fontStyle = FontStyle.Italic, fontSize = 24.sp, lineHeight = 31.sp, color = StrictorColors.OverlayText)
                Spacer(Modifier.height(8.dp))
                Text("— СЕНЕКА", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, letterSpacing = 0.4.sp, color = StrictorColors.GoldBright)
                Spacer(Modifier.height(12.dp))
                Box(Modifier.width(44.dp).height(2.dp).background(StrictorColors.GoldBright))
                Spacer(Modifier.height(12.dp))
                Text(reason, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.5.sp, lineHeight = 19.sp, color = Color(0xFFD7CDBB))
            } else {
                Text(
                    "«${request.quote.text}»", fontFamily = QuoteSerif, fontStyle = FontStyle.Italic, fontSize = 26.sp, lineHeight = 34.sp,
                    color = StrictorColors.OverlayText, modifier = Modifier.fillMaxWidth(),
                )
                Spacer(Modifier.height(14.dp))
                Text("— ${request.quote.author.uppercase()}", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, letterSpacing = 0.4.sp, color = StrictorColors.GoldBright)
                Spacer(Modifier.height(12.dp))
                Box(Modifier.width(44.dp).height(2.dp).background(StrictorColors.GoldBright))
                Spacer(Modifier.height(12.dp))
                Text(reason, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.5.sp, lineHeight = 19.sp, color = Color(0xFFD7CDBB))
            }

            Spacer(Modifier.height(20.dp))

            // state hint bar
            Row(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(Color(0xFF1B1712)).border(1.dp, Color(0xFF332B1E), RoundedCornerShape(14.dp)).padding(horizontal = 12.dp, vertical = 11.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(if (offline) Icons.Rounded.Refresh else if (unlocked) Icons.Rounded.CheckCircle else Icons.Rounded.Lock, null, tint = StrictorColors.GoldBright, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(8.dp))
                Text(
                    when {
                        offline -> "После «Свернуть» — проверка через ${request.recheckDelaySeconds} с"
                        unlocked -> "Можно свернуть"
                        else -> "Кнопка активна через $remaining с"
                    },
                    fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, color = StrictorColors.GoldBright, modifier = Modifier.weight(1f),
                )
            }
            Spacer(Modifier.height(10.dp))

            OverlayActionButton(
                text = "Свернуть", enabled = unlocked, modifier = Modifier.fillMaxWidth(),
                onClick = { if (unlocked) onAction("minimize") },
            )
            Spacer(Modifier.height(10.dp))
            Text(
                (if (offline) "Офлайн-блокировка" else "Нарушение зафиксировано") + " · ${TimeUtil.localDt(request.verdict.ts.takeIf { it > 0 } ?: TimeUtil.epochNow()).format(java.time.format.DateTimeFormatter.ofPattern("dd.MM.yyyy HH:mm"))} · Strictor",
                fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 10.5.sp, color = StrictorColors.OverlayDim, modifier = Modifier.fillMaxWidth(), textAlign = TextAlign.Start,
            )
        }
    }
}

@Composable
private fun OverlayActionButton(text: String, enabled: Boolean, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(20.dp)
    val bg = if (enabled) StrictorColors.GoldBright else Color(0xFF2A241B)
    val fg = if (enabled) Color(0xFF15120E) else Color(0xFF8A7D64)
    Box(
        modifier.height(56.dp).clip(shape).background(bg).clickable(enabled = enabled, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Text(text, fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 15.sp, color = fg, maxLines = 1, textAlign = TextAlign.Center)
    }
}
