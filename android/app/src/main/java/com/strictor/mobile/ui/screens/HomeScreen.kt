package com.strictor.mobile.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.strictor.mobile.core.*
import com.strictor.mobile.ui.MainViewModel
import com.strictor.mobile.ui.components.*
import com.strictor.mobile.ui.theme.Manrope
import com.strictor.mobile.ui.theme.StrictorColors
import kotlinx.coroutines.delay

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HomeScreen(
    vm: MainViewModel,
    onOpenChat: () -> Unit,
    onOpenRules: () -> Unit,
    onOpenRule: (String) -> Unit,
    onOpenPending: () -> Unit,
    onOpenAccess: () -> Unit,
) {
    val state = vm.state
    val now = rememberNow(periodMs = 1000)
    val quota = remember(state, now.toLong() / 2) { vm.quota(now) }
    val monitor by vm.graph.monitorStatus.collectAsState()
    val allBlocks = remember(state, now.toLong() / 5) { vm.usage.recentEvents(limit = 1, kinds = listOf("blocked", "offline_block")) }
    var selectedEvent by remember { mutableStateOf<UsageEvent?>(null) }

    Column(
        Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding()
            .verticalScroll(rememberScrollState()).padding(horizontal = 20.dp),
    ) {
        Spacer(Modifier.height(10.dp))
        // Header
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Обзор", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 25.sp, letterSpacing = (-0.4).sp, color = StrictorColors.Ink, modifier = Modifier.weight(1f))
        }
        Spacer(Modifier.height(14.dp))

        if (!vm.access.accessibility || !vm.access.overlay) {
            StrictorCard(Modifier.fillMaxWidth().clickable { onOpenAccess() }, corner = 22.dp, background = StrictorColors.AmberSoft, elevation = 0.dp, border = Color(0xFFF3DCA8)) {
                Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                    IconTile(Icons.Rounded.PhoneAndroid, StrictorColors.White, StrictorColors.AmberText, size = 38.dp, corner = 12.dp, iconSize = 21.dp)
                    Spacer(Modifier.width(10.dp))
                    Column(Modifier.weight(1f)) {
                        Text("Настройте доступы Android", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 13.5.sp, color = StrictorColors.Ink)
                        Text(
                            "Нужны специальные возможности${if (!vm.access.overlay) " и показ поверх окон" else ""}, чтобы Страж видел экран.",
                            fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, lineHeight = 16.sp, color = StrictorColors.Ink700,
                        )
                    }
                    Icon(Icons.Rounded.ChevronRight, null, tint = StrictorColors.Ink500)
                }
            }
            Spacer(Modifier.height(12.dp))
        }

        val balance = vm.keyCheck?.let { if (it.ok) "${it.balance} ${it.currency}".trim() else "—" } ?: "—"

        if (!state.runtime.enabled) {
            StrictorCard(Modifier.fillMaxWidth().height(214.dp), corner = 32.dp) {
                Column(Modifier.padding(20.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        StatusChip("Контроль выключен", StrictorColors.RedSoft, StrictorColors.RedText, dotColor = StrictorColors.Red)
                        Spacer(Modifier.weight(1f))
                        StatusChip("МЯГКИЙ", StrictorColors.Paper2, StrictorColors.Ink500)
                    }
                    Spacer(Modifier.height(12.dp))
                    Text("Страж отдыхает", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 29.sp, color = StrictorColors.Ink)
                    Spacer(Modifier.height(4.dp))
                    Text("Мониторинг остановлен. Правила и лимиты сохранены.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.5.sp, color = StrictorColors.Ink500)
                    Spacer(Modifier.weight(1f))
                    SurfacePillButton(text = "Включить контроль", icon = Icons.Rounded.PowerSettingsNew, bg = StrictorColors.Lime, fg = StrictorColors.Ink) { vm.controlOn() }
                }
            }
        } else if (state.runtime.mode == "strict") {
            DarkHero(Modifier.fillMaxWidth().height(200.dp)) {
                Column(Modifier.padding(20.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        StatusChip("Контроль включён", Color(0xFF1E2718), StrictorColors.Lime, dotColor = StrictorColors.Lime)
                        Spacer(Modifier.weight(1f))
                        StatusChip("СТРОГИЙ", StrictorColors.Lime, StrictorColors.Ink)
                    }
                    Spacer(Modifier.height(12.dp))
                    Text("Строгий режим", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 29.sp, color = StrictorColors.White)
                    Spacer(Modifier.height(2.dp))
                    Text("Послабления — через паузу, Стража и подтверждение.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.5.sp, color = Color(0xFFC9D4C1))
                    Spacer(Modifier.weight(1f))
                    Column {
                        Text("Баланс DeepSeek", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 11.sp, color = Color(0xFFAFBCA6))
                        Text(balance, fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 18.sp, color = StrictorColors.White)
                    }
                }
            }
        } else {
            LimeHero(Modifier.fillMaxWidth().height(206.dp)) {
                Column(Modifier.padding(20.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        StatusChip("Контроль включён", StrictorColors.White, StrictorColors.Ink, dotColor = StrictorColors.Green)
                        Spacer(Modifier.weight(1f))
                        StatusChip("МЯГКИЙ", StrictorColors.Ink, StrictorColors.Lime)
                    }
                    Spacer(Modifier.height(12.dp))
                    Text("Страж на посту", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 29.sp, color = StrictorColors.Ink)
                    Spacer(Modifier.height(2.dp))
                    Text("Следит за экраном и бережёт ваше время.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.5.sp, color = Color(0xFF27301B))
                    Spacer(Modifier.weight(1f))
                    Column {
                        Text("Баланс DeepSeek", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 11.sp, color = Color(0xFF35411F))
                        Text(balance, fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 18.sp, color = StrictorColors.Ink)
                    }
                }
            }
        }

        if (state.runtime.mode == "strict" && state.pending != null) {
            val p = state.pending!!
            Spacer(Modifier.height(10.dp))
            Row(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(24.dp)).background(StrictorColors.AmberSoft).clickable { onOpenPending() }.padding(12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconTile(Icons.Rounded.HourglassBottom, Color(0xFFFFE2A6), StrictorColors.AmberText, size = 38.dp, corner = 12.dp, iconSize = 21.dp)
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text("Отложено: ${p.summary}", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 13.sp, color = StrictorColors.Ink, maxLines = 1)
                    Text("До подтверждения ${TimeUtil.formatRemaining(p.notBeforeTs - now)} · ${TimeUtil.formatTs(p.notBeforeTs)}", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 11.5.sp, color = StrictorColors.AmberText)
                }
                Icon(Icons.Rounded.ChevronRight, null, tint = StrictorColors.AmberText)
            }
        }

        Spacer(Modifier.height(12.dp))
        // Limits card
        StrictorCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(18.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Лимиты на сегодня", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 16.sp, color = StrictorColors.Ink, modifier = Modifier.weight(1f))
                    Text("Все правила", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, color = StrictorColors.Ink500, modifier = Modifier.clickable { onOpenRules() })
                    Icon(Icons.Rounded.ChevronRight, null, tint = StrictorColors.Ink300, modifier = Modifier.size(18.dp))
                }
                Spacer(Modifier.height(10.dp))
                val leisure = Categories.leisure(state.policy)
                if (leisure.isEmpty()) {
                    Text(
                        "Контролируемых категорий нет — добавьте их в «Правилах».",
                        fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, color = StrictorColors.Ink500,
                    )
                }
                leisure.forEachIndexed { idx, c ->
                    if (idx > 0) {
                        Spacer(Modifier.height(10.dp))
                        Box(Modifier.fillMaxWidth().padding(start = 52.dp).height(1.dp).background(StrictorColors.LineSoft))
                        Spacer(Modifier.height(10.dp))
                    }
                    val pal = categoryPalette(c.id, state.runtime.enabled)
                    LimitRow(
                        title = c.name, icon = categoryIcon(c.id),
                        tileBg = pal.tileBg, tileFg = pal.tileFg,
                        usedSec = quota.categories[c.id]?.dailyUsedSec ?: 0.0,
                        limitSec = quota.categories[c.id]?.dailyLimitSec ?: 0.0,
                        enabled = state.runtime.enabled,
                        onClick = { onOpenRule(c.id) },
                    )
                }
            }
        }

        Spacer(Modifier.height(12.dp))
        // Last check
        val lastBlock = allBlocks.firstOrNull()
        val lastAllow = monitor.takeIf { it.state == "monitoring" && it.decision == "allow" && it.category.isNotBlank() && it.source in listOf("api", "cache", "stale", "trusted") }
        StrictorCard(Modifier.fillMaxWidth().clickable { selectedEvent = lastBlock }, corner = 26.dp) {
            if (lastBlock != null) {
                Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                    val offline = lastBlock.kind == "offline_block"
                    IconTile(if (offline) Icons.Rounded.CloudOff else Icons.Rounded.SmartDisplay, if (offline) StrictorColors.AmberSoft else StrictorColors.RedSoft, if (offline) StrictorColors.AmberText else StrictorColors.Red, size = 46.dp, corner = 15.dp, iconSize = 24.dp)
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(lastBlock.title?.takeIf { it.isNotBlank() } ?: lastBlock.app ?: "Нарушение", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.5.sp, color = StrictorColors.Ink, maxLines = 1, modifier = Modifier.weight(1f))
                            StatusChip(if (offline) "Офлайн" else "Запрещено", if (offline) StrictorColors.AmberSoft else StrictorColors.RedSoft, if (offline) StrictorColors.AmberText else StrictorColors.RedText, height = 24.dp, fontSize = 10.5.sp)
                        }
                        Spacer(Modifier.height(3.dp))
                        val reason = Texts.blockReason(lastBlock.reason).ifBlank { "Нарушение" }
                        Text("$reason · ${TimeUtil.formatTime(lastBlock.ts)}", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink500)
                    }
                }
            } else if (lastAllow != null) {
                Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                    IconTile(Icons.Rounded.VerifiedUser, StrictorColors.LimeSoft, StrictorColors.Ink, size = 46.dp, corner = 15.dp, iconSize = 24.dp)
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text(lastAllow.process.ifBlank { "Активное приложение" }, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.5.sp, color = StrictorColors.Ink, maxLines = 1)
                        Spacer(Modifier.height(3.dp))
                        Text("${Texts.category(state.policy, lastAllow.category)} · разрешено · ${TimeUtil.formatTime(lastAllow.updatedTs)}", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink500)
                    }
                    StatusChip("Разрешено", StrictorColors.GreenSoft, StrictorColors.GreenText, height = 24.dp, fontSize = 10.5.sp)
                }
            } else {
                Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                    IconTile(Icons.Rounded.Shield, StrictorColors.LimeSoft, StrictorColors.Ink, size = 46.dp, corner = 15.dp, iconSize = 24.dp)
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text("Последняя проверка", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.5.sp, color = StrictorColors.Ink)
                        Spacer(Modifier.height(3.dp))
                        Text(
                            if (!vm.access.accessibility) "Ожидает доступа к экрану" else if (!state.runtime.enabled) "Контроль выключен" else "Проверок пока не было",
                            fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink500,
                        )
                    }
                }
            }
        }

        if (state.runtime.enabled) {
            Spacer(Modifier.height(12.dp))
            Row(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(24.dp)).background(Color(0xFFF3FAD8)).clickable { onOpenChat() }.padding(12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconTile(Icons.Rounded.AutoAwesome, StrictorColors.Lime, StrictorColors.Ink, size = 36.dp, corner = 12.dp, iconSize = 20.dp)
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text("Хотите изменить лимит?", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 13.5.sp, color = StrictorColors.Ink)
                    Text("Скажите об этом в чате", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink500)
                }
                Icon(Icons.Rounded.ChevronRight, null, tint = StrictorColors.Ink500)
            }
        }
        Spacer(Modifier.height(108.dp))
    }

    if (selectedEvent != null) {
        val ev = selectedEvent!!
        ModalBottomSheet(onDismissRequest = { selectedEvent = null }, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = StrictorColors.White) {
            Column(Modifier.padding(horizontal = 24.dp).padding(bottom = 28.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconTile(Icons.Rounded.Block, StrictorColors.RedSoft, StrictorColors.Red, size = 46.dp, corner = 15.dp, iconSize = 24.dp)
                    Spacer(Modifier.width(12.dp))
                    Column {
                        Text(if (ev.kind == "offline_block") "Офлайн-блокировка" else "Запрещено", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 21.sp, color = StrictorColors.Ink)
                        Text(TimeUtil.formatTs(ev.ts), fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, color = StrictorColors.Ink500)
                    }
                }
                Spacer(Modifier.height(16.dp))
                DetailLine("Приложение", vm.appLabel(ev.app))
                DetailLine("Окно", ev.title?.takeIf { it.isNotBlank() } ?: "—")
                DetailLine("Категория", ev.category?.let { Texts.category(state.policy, it) } ?: "—")
                DetailLine("Причина", ev.reason ?: "—")
                if (!ev.details.isNullOrBlank()) DetailLine("Пояснение", ev.details)
            }
        }
    }
}

@Composable
private fun DetailLine(label: String, value: String) {
    Row(Modifier.fillMaxWidth().padding(vertical = 6.dp)) {
        Text(label, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, color = StrictorColors.Ink500, modifier = Modifier.width(100.dp))
        Text(value, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 13.5.sp, color = StrictorColors.Ink, modifier = Modifier.weight(1f))
    }
}

@Composable
private fun LimitRow(title: String, icon: androidx.compose.ui.graphics.vector.ImageVector, tileBg: Color, tileFg: Color, usedSec: Double, limitSec: Double, enabled: Boolean, onClick: () -> Unit) {
    val usedMin = (usedSec / 60).toInt()
    val limitMin = (limitSec / 60).toInt()
    val noAllowance = limitMin <= 0
    val exhausted = !noAllowance && usedSec >= limitSec
    val pct = if (noAllowance) 0f else (usedSec / limitSec).toFloat().coerceIn(0f, 1f)
    Row(Modifier.fillMaxWidth().clickable { onClick() }, verticalAlignment = Alignment.CenterVertically) {
        IconTile(icon, tileBg, tileFg, size = 42.dp, corner = 13.dp, iconSize = 22.dp)
        Spacer(Modifier.width(10.dp))
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(title, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.5.sp, color = if (enabled) StrictorColors.Ink else StrictorColors.Ink500, modifier = Modifier.weight(1f))
                Text(
                    when {
                        noAllowance -> "Не разрешено"
                        else -> "$usedMin / $limitMin мин"
                    },
                    fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 13.sp,
                    color = if (!enabled || noAllowance) StrictorColors.Ink500 else if (exhausted) StrictorColors.RedText else StrictorColors.Ink,
                )
            }
            Spacer(Modifier.height(6.dp))
            StrictorProgress(
                progress = if (enabled) pct else 0f,
                modifier = Modifier.fillMaxWidth(),
                color = when {
                    !enabled -> StrictorColors.Ink300
                    exhausted -> StrictorColors.Red
                    else -> StrictorColors.Ink
                },
                track = if (exhausted && enabled) Color(0xFFFBE3E6) else Color(0xFFE9ECE4),
                height = 6.dp,
            )
        }
    }
}

@Composable
fun SurfacePillButton(text: String, icon: androidx.compose.ui.graphics.vector.ImageVector, bg: Color, fg: Color, iconTint: Color = fg, onClick: () -> Unit) {
    Row(
        Modifier.clip(RoundedCornerShape(21.dp)).background(bg).clickable { onClick() }.padding(horizontal = 14.dp, vertical = 11.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(icon, null, tint = iconTint, modifier = Modifier.size(18.dp))
        Spacer(Modifier.width(7.dp))
        Text(text, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 13.sp, color = fg)
    }
}

fun monthName(month: Int): String = listOf(
    "января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"
).getOrElse(month - 1) { "" }

@Composable
fun rememberNow(periodMs: Long = 1000): Double {
    val now by produceState(initialValue = TimeUtil.epochNow()) {
        while (true) {
            value = TimeUtil.epochNow()
            delay(periodMs)
        }
    }
    return now
}
