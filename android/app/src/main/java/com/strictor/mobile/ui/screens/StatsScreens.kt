package com.strictor.mobile.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.strictor.mobile.core.*
import com.strictor.mobile.ui.MainViewModel
import com.strictor.mobile.ui.components.*
import com.strictor.mobile.ui.theme.Manrope
import com.strictor.mobile.ui.theme.StrictorColors
import java.time.LocalDate

@Composable
fun StatsScreen(vm: MainViewModel, onOpenChat: () -> Unit) {
    val state = vm.state
    val now = rememberNow(5000)
    var periodIdx by remember { mutableStateOf(0) }
    val period = listOf("today", "7d", "all")[periodIdx]
    val data = remember(state, period, now.toLong() / 5) { vm.statsFor(period, now) }
    val scrollState = rememberScrollState()

    Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().verticalScroll(scrollState).padding(horizontal = 20.dp)) {
        Spacer(Modifier.height(10.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Статистика", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 28.sp, color = StrictorColors.Ink)
                Text("Экранное время, блокировки и расход ИИ", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, color = StrictorColors.Ink500)
            }
            CircleIconButton(Icons.Rounded.Refresh, onClick = { vm.actionMessage = null }, bg = StrictorColors.White, border = StrictorColors.Line, fg = StrictorColors.Ink500)
        }
        Spacer(Modifier.height(14.dp))
        SegmentedControl(listOf("Сегодня", "7 дней", "Всё время"), periodIdx, { periodIdx = it })
        Spacer(Modifier.height(14.dp))

        val leisure = Categories.leisure(state.policy)
        val palette = listOf(StrictorColors.Ink, StrictorColors.Lilac, StrictorColors.LimeDeep, StrictorColors.AmberText, StrictorColors.Green, StrictorColors.Red)
        fun colorFor(idx: Int) = palette[idx % palette.size]
        val totalLeisure = leisure.sumOf { data.categories[it.id] ?: 0.0 }
        StrictorCard(Modifier.fillMaxWidth(), corner = 28.dp) {
            Row(Modifier.padding(18.dp), verticalAlignment = Alignment.CenterVertically) {
                val segments = leisure.mapIndexedNotNull { i, c ->
                    val sec = data.categories[c.id] ?: 0.0
                    if (sec > 0) sec.toFloat() to colorFor(i) else null
                }.ifEmpty { listOf(0f to Color(0xFFEDF0E8)) }
                DonutChart(
                    segments = segments,
                    modifier = Modifier.size(128.dp),
                    strokeWidth = 15.dp,
                    track = Color(0xFFEDF0E8),
                ) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(if (totalLeisure < 60) "${totalLeisure.toInt()} с" else TimeUtil.formatHoursMinutes(totalLeisure), fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 19.sp, color = StrictorColors.Ink)
                        Text("досуг", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 11.sp, color = StrictorColors.Ink500)
                    }
                }
                Spacer(Modifier.width(18.dp))
                Column(Modifier.weight(1f)) {
                    Text(if (period == "today") "СЕГОДНЯ" else if (period == "7d") "ЗА 7 ДНЕЙ" else "ЗА ВСЁ ВРЕМЯ", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 10.5.sp, letterSpacing = 0.4.sp, color = StrictorColors.Ink400)
                    Spacer(Modifier.height(8.dp))
                    if (leisure.isEmpty()) {
                        Text("Контролируемых категорий нет", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink500)
                    }
                    leisure.forEachIndexed { i, c ->
                        if (i > 0) Spacer(Modifier.height(6.dp))
                        LegendRow(colorFor(i), c.name, TimeUtil.formatHoursMinutes(data.categories[c.id] ?: 0.0))
                    }
                    Spacer(Modifier.height(10.dp))
                    val quota = vm.quota(now)
                    val limits = leisure.map { quota.categories[it.id]?.dailyLimitSec ?: 0.0 }
                    if (period == "today") {
                        if (limits.all { it <= 0.0 }) {
                            Text("Разрешений на контролируемые категории нет", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.sp, color = StrictorColors.Ink500)
                        } else {
                            val left = limits.sum() - totalLeisure
                            Text(if (left > 0) "Осталось ${TimeUtil.formatHoursMinutes(left)} по лимитам" else "Дневные лимиты исчерпаны", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.sp, color = if (left > 0) StrictorColors.Ink500 else StrictorColors.RedText)
                        }
                    }
                }
            }
        }
        Spacer(Modifier.height(12.dp))

        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            StatTile(Modifier.weight(1f), "Блокировки", data.blocks.toString(), if (data.offlineBlocks > 0) "из них офлайн: ${data.offlineBlocks}" else "срабатываний правил", Icons.Rounded.Block, StrictorColors.RedSoft, StrictorColors.RedText)
            StatTile(Modifier.weight(1f), "Вызовы ИИ", data.api.calls.toString(), vm.formatCost(data.api.costUsd), Icons.Rounded.AutoAwesome, StrictorColors.LimeSoft, StrictorColors.Ink)
        }
        Spacer(Modifier.height(12.dp))

        if (period != "today" && data.dailyTotals.isNotEmpty()) {
            StrictorCard(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(18.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("ПОСЛЕДНИЕ 7 ДНЕЙ", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 10.5.sp, letterSpacing = 0.4.sp, color = StrictorColors.Ink400, modifier = Modifier.weight(1f))
                        Row(Modifier.horizontalScroll(rememberScrollState())) {
                            leisure.forEachIndexed { i, c ->
                                if (i > 0) Spacer(Modifier.width(10.dp))
                                LegendDot(colorFor(i), c.name.lowercase())
                            }
                        }
                    }
                    Spacer(Modifier.height(14.dp))
                    val maxSec = data.dailyTotals.maxOf { (_, day) -> day.values.sum() }.coerceAtLeast(60.0)
                    Row(Modifier.fillMaxWidth().height(128.dp), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.Bottom) {
                        data.dailyTotals.forEach { (label, dayCats) ->
                            val total = dayCats.values.sum()
                            val barH = (108.0 * total / maxSec).coerceAtLeast(if (total > 0) 4.0 else 1.5)
                            Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                                Box(Modifier.height(108.dp), contentAlignment = Alignment.BottomCenter) {
                                    Column(Modifier.width(16.dp).height(barH.dp).clip(RoundedCornerShape(6.dp)).background(Color(0xFFE9ECE4))) {
                                        leisure.forEachIndexed { i, c ->
                                            val v = dayCats[c.id] ?: 0.0
                                            if (v > 0) Box(Modifier.fillMaxWidth().weight(v.toFloat()).background(colorFor(i)))
                                        }
                                    }
                                }
                                Spacer(Modifier.height(6.dp))
                                Text(label, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, color = StrictorColors.Ink500)
                            }
                        }
                    }
                }
            }
            Spacer(Modifier.height(12.dp))
        }

        SectionLabel("Расход DeepSeek")
        StrictorCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp)) {
                Row(Modifier.fillMaxWidth()) {
                    MiniStat(Modifier.weight(1f), "Токенов", data.api.totalTokens.toString())
                    MiniStat(Modifier.weight(1f), "Подсказка", data.api.promptTokens.toString())
                    MiniStat(Modifier.weight(1f), "Ответ", data.api.completionTokens.toString())
                }
                Spacer(Modifier.height(12.dp))
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text("Повторные проверки", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, color = StrictorColors.Ink500, modifier = Modifier.weight(1f))
                    Text("${data.api.cachePercent}%", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 13.sp, color = StrictorColors.Ink)
                }
                Spacer(Modifier.height(6.dp))
                StrictorProgress(progress = data.api.cachePercent / 100f, modifier = Modifier.fillMaxWidth(), color = StrictorColors.LimeDeep, track = Color(0xFFE9ECE4), height = 6.dp)
                Spacer(Modifier.height(12.dp))
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text("Оценка стоимости", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, color = StrictorColors.Ink, modifier = Modifier.weight(1f))
                    Text(vm.formatCost(data.api.costUsd), fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 18.sp, color = StrictorColors.Ink)
                }
            }
        }

        SectionLabel("События", action = "${data.events.size}")
        if (data.events.isEmpty()) {
            StrictorCard(Modifier.fillMaxWidth(), corner = 24.dp, elevation = 1.dp) {
                Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                    IconTile(Icons.Rounded.History, StrictorColors.Paper2, StrictorColors.Ink400, size = 40.dp, corner = 13.dp, iconSize = 21.dp)
                    Spacer(Modifier.width(12.dp))
                    Column {
                        Text("Пока тихо", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.sp, color = StrictorColors.Ink)
                        Text("Блокировки, изменения правил и проверки появятся здесь.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink500)
                    }
                }
            }
        } else {
            StrictorCard(Modifier.fillMaxWidth(), corner = 24.dp, elevation = 1.dp) {
                Column(Modifier.padding(vertical = 4.dp)) {
                    data.events.forEachIndexed { i, ev ->
                        EventRow(ev, state.policy, vm::appLabel)
                        if (i < data.events.size - 1) Box(Modifier.fillMaxWidth().padding(start = 60.dp).height(1.dp).background(StrictorColors.LineSoft))
                    }
                }
            }
        }
        Spacer(Modifier.height(14.dp))
        StrictorButton("Спросить ИИ о статистике", onClick = onOpenChat, variant = ButtonVariant.Secondary, icon = Icons.Rounded.AutoAwesome, centered = true, height = 48.dp, modifier = Modifier.fillMaxWidth())
        Spacer(Modifier.height(108.dp))
    }
}

@Composable
private fun LegendRow(color: Color, label: String, value: String) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(9.dp).clip(CircleShape).background(color))
        Spacer(Modifier.width(7.dp))
        Text(label, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, color = StrictorColors.Ink500, modifier = Modifier.weight(1f))
        Text(value, fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 13.sp, color = StrictorColors.Ink)
    }
}

@Composable
private fun LegendDot(color: Color, label: String) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(7.dp).clip(CircleShape).background(color))
        Spacer(Modifier.width(4.dp))
        Text(label, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 10.5.sp, color = StrictorColors.Ink500)
    }
}

@Composable
private fun StatTile(modifier: Modifier, title: String, value: String, subtitle: String, icon: androidx.compose.ui.graphics.vector.ImageVector, tileBg: Color, tileFg: Color) {
    StrictorCard(modifier, corner = 24.dp, elevation = 1.dp) {
        Column(Modifier.padding(14.dp)) {
            IconTile(icon, tileBg, tileFg, size = 36.dp, corner = 12.dp, iconSize = 19.dp)
            Spacer(Modifier.height(10.dp))
            Text(title, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.sp, color = StrictorColors.Ink500)
            Text(value, fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 26.sp, color = StrictorColors.Ink)
            Text(subtitle, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 11.sp, color = StrictorColors.Ink400, maxLines = 1)
        }
    }
}

@Composable
private fun MiniStat(modifier: Modifier, label: String, value: String) {
    Column(modifier) {
        Text(label, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 11.sp, color = StrictorColors.Ink400)
        Text(value, fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 15.sp, color = StrictorColors.Ink)
    }
}

fun eventMeta(kind: String): Triple<String, androidx.compose.ui.graphics.vector.ImageVector, Pair<Color, Color>> = when (kind) {
    "blocked" -> Triple("Блокировка", Icons.Rounded.Block, StrictorColors.RedSoft to StrictorColors.RedText)
    "offline_block" -> Triple("Блокировка офлайн", Icons.Rounded.CloudOff, StrictorColors.AmberSoft to StrictorColors.AmberText)
    "policy_applied_demo" -> Triple("Правило применено (мягкий режим)", Icons.Rounded.Bolt, StrictorColors.LimeSoft to StrictorColors.Ink)
    "policy_applied" -> Triple("Правило применено", Icons.Rounded.VerifiedUser, StrictorColors.GreenSoft to StrictorColors.GreenText)
    "policy_pending" -> Triple("Отложенное изменение", Icons.Rounded.HourglassBottom, StrictorColors.AmberSoft to StrictorColors.AmberText)
    "pending_confirmed" -> Triple("Подтверждено цитатой", Icons.Rounded.Key, StrictorColors.GreenSoft to StrictorColors.GreenText)
    "pending_cancelled" -> Triple("Изменение отменено", Icons.Rounded.Close, StrictorColors.Paper2 to StrictorColors.Ink500)
    "change_rejected" -> Triple("Изменение отклонено", Icons.Rounded.GppBad, StrictorColors.RedSoft to StrictorColors.RedText)
    "mode_changed" -> Triple("Смена режима", Icons.Rounded.Shield, StrictorColors.Ink to StrictorColors.Lime)
    "control_off" -> Triple("Контроль выключен", Icons.Rounded.PowerSettingsNew, StrictorColors.RedSoft to StrictorColors.RedText)
    "control_on" -> Triple("Контроль включён", Icons.Rounded.PowerSettingsNew, StrictorColors.GreenSoft to StrictorColors.GreenText)
    "setup" -> Triple("Настройка завершена", Icons.Rounded.RocketLaunch, StrictorColors.LimeSoft to StrictorColors.Ink)
    else -> Triple(kind, Icons.Rounded.History, StrictorColors.Paper2 to StrictorColors.Ink500)
}

@Composable
private fun EventRow(ev: UsageEvent, policy: Policy, appLabel: (String?) -> String) {
    val (label, icon, colors) = eventMeta(ev.kind)
    Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 11.dp), verticalAlignment = Alignment.Top) {
        IconTile(icon, colors.first, colors.second, size = 36.dp, corner = 12.dp, iconSize = 18.dp)
        Spacer(Modifier.width(10.dp))
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(label, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 13.sp, color = StrictorColors.Ink, modifier = Modifier.weight(1f))
                Text(TimeUtil.formatTs(ev.ts), fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 10.5.sp, color = StrictorColors.Ink400)
            }
            val sub = listOfNotNull(
                ev.app?.takeIf { it.isNotBlank() }?.let { appLabel(it) },
                ev.title?.takeIf { it.isNotBlank() },
                ev.category?.takeIf { it.isNotBlank() }?.let { Texts.category(policy, it) },
                ev.reason?.takeIf { it.isNotBlank() }?.let { Texts.blockReason(it) } ?: ev.activity?.takeIf { it.isNotBlank() },
            ).joinToString(" · ")
            if (sub.isNotBlank()) {
                Spacer(Modifier.height(2.dp))
                Text(sub, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, lineHeight = 16.sp, color = StrictorColors.Ink500, maxLines = 3)
            }
        }
    }
}
