package com.strictor.mobile.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.strictor.mobile.core.*
import com.strictor.mobile.ui.MainViewModel
import com.strictor.mobile.ui.components.*
import com.strictor.mobile.ui.theme.Manrope
import com.strictor.mobile.ui.theme.StrictorColors
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlin.math.roundToInt

fun categoryIcon(cat: String): ImageVector = when (cat) {
    "gaming" -> Icons.Rounded.SportsEsports
    "entertainment" -> Icons.Rounded.SmartDisplay
    "music" -> Icons.Rounded.MusicNote
    "communication" -> Icons.Rounded.ChatBubbleOutline
    else -> Icons.Rounded.Star
}

data class CategoryPalette(val tileBg: Color, val tileFg: Color, val accent: Color)

fun categoryPalette(cat: String, enabled: Boolean): CategoryPalette = when (cat) {
    "gaming" -> CategoryPalette(
        if (enabled) StrictorColors.LimeSoft else StrictorColors.Paper2,
        if (enabled) StrictorColors.Ink else StrictorColors.Ink500,
        StrictorColors.Ink,
    )
    "entertainment" -> CategoryPalette(
        if (enabled) StrictorColors.LilacSoft else StrictorColors.Paper2,
        if (enabled) StrictorColors.LilacText else StrictorColors.Ink500,
        StrictorColors.LilacText,
    )
    "music" -> CategoryPalette(
        if (enabled) StrictorColors.AmberSoft else StrictorColors.Paper2,
        if (enabled) StrictorColors.AmberText else StrictorColors.Ink500,
        StrictorColors.AmberText,
    )
    else -> CategoryPalette(
        if (enabled) StrictorColors.LimeWash else StrictorColors.Paper2,
        if (enabled) StrictorColors.Ink else StrictorColors.Ink500,
        StrictorColors.Ink,
    )
}

fun allowanceToSetOp(cat: String, a: Allowance): JsonObject = buildJsonObject {
    put("op", "set_allowance")
    put("category", cat)
    put("daily_minutes", a.dailyMinutes)
    put("weekly_minutes", a.weeklyMinutes?.let { JsonPrimitive(it) } ?: kotlinx.serialization.json.JsonNull)
    put("session_minutes", a.sessionMinutes?.let { JsonPrimitive(it) } ?: kotlinx.serialization.json.JsonNull)
    put("max_days_per_week", a.maxDaysPerWeek?.let { JsonPrimitive(it) } ?: kotlinx.serialization.json.JsonNull)
    put("rest_days_between", a.restDaysBetween?.let { JsonPrimitive(it) } ?: kotlinx.serialization.json.JsonNull)
    put("allowed_days", a.allowedDays?.let { days -> JsonArray(days.map { JsonPrimitive(it) }) } ?: kotlinx.serialization.json.JsonNull)
    put("window", a.window?.let { AppJson.encodeToJsonElement(WindowInterval.serializer(), it) } ?: kotlinx.serialization.json.JsonNull)
    put("note", a.note)
}

@Composable
fun RulesScreen(
    vm: MainViewModel,
    onOpenRule: (String) -> Unit,
    onOpenHours: () -> Unit,
    onOpenCooldowns: () -> Unit,
    onOpenTrusted: () -> Unit,
    onOpenCategories: () -> Unit,
    onOpenChat: () -> Unit,
    onOpenPending: () -> Unit,
) {
    val state = vm.state
    val now = rememberNow(5000)
    val quota = remember(state, now.toLong() / 5) { vm.quota(now) }
    Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
        Spacer(Modifier.height(10.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Правила", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 28.sp, color = StrictorColors.Ink, modifier = Modifier.weight(1f))
            CircleIconButton(Icons.Rounded.AutoAwesome, onClick = onOpenChat)
        }
        Spacer(Modifier.height(8.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (state.runtime.mode == "strict") StatusChip("СТРОГИЙ", StrictorColors.Ink, StrictorColors.Lime, height = 24.dp, fontSize = 10.5.sp)
            else StatusChip("МЯГКИЙ", StrictorColors.AmberSoft, StrictorColors.AmberText, height = 24.dp, fontSize = 10.5.sp)
            Spacer(Modifier.weight(1f))
            Text(if (state.runtime.enabled) "Действуют сейчас" else "Контроль выключен", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.sp, color = StrictorColors.Ink500)
        }
        Spacer(Modifier.height(12.dp))

        StrictorCard(Modifier.fillMaxWidth().clickable { onOpenHours() }, corner = 26.dp) {
            Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                IconTile(Icons.Rounded.Schedule, StrictorColors.LimeSoft, StrictorColors.Ink, size = 44.dp, iconSize = 24.dp)
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text("Защищённые часы", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.sp, color = StrictorColors.Ink500)
                    Text(TimeUtil.formatSchedule(state.policy.protectedHours), fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 16.sp, color = StrictorColors.Ink)
                }
                Icon(Icons.Rounded.ChevronRight, null, tint = StrictorColors.Ink300)
            }
        }

        val leisure = Categories.leisure(state.policy)
        SectionLabel("Разрешения", action = leisure.size.toString())
        leisure.forEachIndexed { idx, c ->
            if (idx > 0) Spacer(Modifier.height(10.dp))
            AllowanceListCard(vm, c.id, quota, onClick = { onOpenRule(c.id) })
        }

        SectionLabel("Категории", action = "Изменить", onAction = onOpenCategories)
        StrictorCard(Modifier.fillMaxWidth().clickable { onOpenCategories() }, corner = 26.dp) {
            Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                IconTile(Icons.Rounded.Category, StrictorColors.LimeSoft, StrictorColors.Ink, size = 44.dp, iconSize = 24.dp)
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text("Категории", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 15.sp, color = StrictorColors.Ink)
                    Text(
                        state.policy.categories.joinToString(", ") { it.name },
                        fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, lineHeight = 16.sp, color = StrictorColors.Ink500, maxLines = 2,
                    )
                }
                Spacer(Modifier.width(8.dp))
                Text("${state.policy.categories.size}", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 18.sp, color = StrictorColors.Ink)
                Icon(Icons.Rounded.ChevronRight, null, tint = StrictorColors.Ink300, modifier = Modifier.size(20.dp))
            }
        }

        SectionLabel("Запреты", action = state.policy.denyRules.size.toString())
        if (state.policy.denyRules.isEmpty()) {
            StrictorCard(Modifier.fillMaxWidth(), corner = 24.dp, elevation = 1.dp) {
                Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                    IconTile(Icons.Rounded.Block, StrictorColors.Paper2, StrictorColors.Ink400, size = 40.dp, corner = 13.dp, iconSize = 21.dp)
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text("Правил запрета нет", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.sp, color = StrictorColors.Ink)
                        Text("Добавьте через ИИ-чат, например: «Запрети шортсы по утрам»", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink500)
                    }
                }
            }
        } else {
            state.policy.denyRules.forEach { rule ->
                StrictorCard(Modifier.fillMaxWidth().padding(bottom = 8.dp), corner = 24.dp, elevation = 1.dp) {
                    Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                        IconTile(Icons.Rounded.Block, StrictorColors.RedSoft, StrictorColors.Red, size = 42.dp, iconSize = 22.dp)
                        Spacer(Modifier.width(10.dp))
                        Column(Modifier.weight(1f)) {
                            Text(rule.text, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.5.sp, color = StrictorColors.Ink)
                            val whenText = listOfNotNull(rule.days?.let { TimeUtil.formatDays(it) }, rule.window?.let { "${it.start}–${it.end}" }, rule.contentHint.takeIf { it.isNotBlank() }?.let { "контент: $it" }).joinToString(" · ")
                            Text("${rule.id}${if (whenText.isNotEmpty()) " · $whenText" else ""}", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 11.5.sp, color = StrictorColors.Ink500)
                        }
                        CircleIconButton(Icons.Rounded.Delete, onClick = {
                            val res = vm.applyOps(listOf(buildJsonObject { put("op", "remove_deny"); put("id", rule.id) }))
                            if (res.outcome == "pending") onOpenPending()
                            if (res.message.isNotBlank()) vm.actionMessage = res.message
                        }, size = 36.dp, border = null, fg = StrictorColors.Ink400)
                    }
                }
            }
        }

        SectionLabel("Охлаждение", action = "Изменить", onAction = onOpenCooldowns)
        StrictorCard(Modifier.fillMaxWidth().clickable { onOpenCooldowns() }, corner = 26.dp) {
            Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                IconTile(Icons.Rounded.HourglassBottom, StrictorColors.LimeSoft, StrictorColors.Ink, size = 44.dp, iconSize = 24.dp)
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text("Охлаждение", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 15.5.sp, color = StrictorColors.Ink)
                    Text("Пауза перед послаблением", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, lineHeight = 16.sp, color = StrictorColors.Ink500)
                }
                Spacer(Modifier.width(8.dp))
                Text("${state.config.cooldowns.hours} ч", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 20.sp, color = StrictorColors.Ink)
                Icon(Icons.Rounded.ChevronRight, null, tint = StrictorColors.Ink300, modifier = Modifier.size(20.dp))
            }
        }
        SectionLabel("Доверенные приложения")
        StrictorCard(Modifier.fillMaxWidth().clickable { onOpenTrusted() }, corner = 24.dp, elevation = 1.dp) {
            Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                IconTile(Icons.Rounded.VerifiedUser, StrictorColors.LimeSoft, StrictorColors.Ink, size = 42.dp, iconSize = 22.dp)
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text("Системные окна Android", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.5.sp, color = StrictorColors.Ink)
                    Text("${state.config.monitor.trustedPackages.count { !isIgnoredTrustedPackage(it) }} пакетов не отправляются на проверку", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink500)
                }
                Icon(Icons.Rounded.ChevronRight, null, tint = StrictorColors.Ink300)
            }
        }
        Spacer(Modifier.height(108.dp))
    }
}

@Composable
private fun AllowanceListCard(vm: MainViewModel, cat: String, quota: QuotaSnapshot, onClick: () -> Unit) {
    val c = quota.categories[cat]
    val a = c?.allowance
    val enabled = vm.state.runtime.enabled
    val exhausted = a != null && (c?.dailyUsedSec ?: 0.0) >= (c?.dailyLimitSec ?: 1.0)
    val palette = categoryPalette(cat, enabled)
    StrictorCard(Modifier.fillMaxWidth().clickable { onClick() }, corner = 26.dp) {
        Column(Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconTile(categoryIcon(cat), palette.tileBg, palette.tileFg, size = 44.dp, iconSize = 24.dp)
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text(Texts.category(vm.state.policy, cat), fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 15.5.sp, color = StrictorColors.Ink)
                    val summary = if (a == null) "не разрешены · полный запрет"
                    else listOfNotNull(
                        "${a.dailyMinutes} мин/день",
                        a.weeklyMinutes?.let { "$it мин/нед" },
                        a.sessionMinutes?.let { "сессия ≤ $it" },
                        a.window?.let { "${it.start}–${it.end}" },
                    ).joinToString(" · ")
                    Text(summary, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink500, maxLines = 2)
                }
                Column(horizontalAlignment = Alignment.End) {
                    if (a != null) Text("${((c?.dailyUsedSec ?: 0.0) / 60).toInt()} / ${(c?.dailyLimitSec ?: 0.0).toInt() / 60} мин", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 12.5.sp, color = if (exhausted && enabled) StrictorColors.RedText else StrictorColors.Ink)
                    else StatusChip("Запрещено", StrictorColors.RedSoft, StrictorColors.RedText, height = 24.dp, fontSize = 10.5.sp)
                }
            }
            Spacer(Modifier.height(10.dp))
            StrictorProgress(
                progress = if (a == null || !enabled) 0f else ((c?.dailyUsedSec ?: 0.0) / ((c?.dailyLimitSec ?: 1.0).coerceAtLeast(1.0))).toFloat().coerceIn(0f, 1f),
                modifier = Modifier.fillMaxWidth().padding(start = 56.dp),
                color = if (exhausted) StrictorColors.Red else palette.accent,
                track = if (exhausted && enabled) Color(0xFFFBE3E6) else Color(0xFFE9ECE4),
                height = 6.dp,
            )
        }
    }
}

// =========================================================================== RULE DETAIL
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun RuleDetailScreen(vm: MainViewModel, category: String, onBack: () -> Unit, onOpenPending: () -> Unit) {
    val state = vm.state
    val now = rememberNow(2000)
    val quota = remember(state, now.toLong() / 2) { vm.quota(now) }
    val c = quota.categories[category]
    val allowance = c?.allowance
    val catLabel = Texts.category(state.policy, category)
    val title = "Правило «$catLabel»"
    var showEdit by remember { mutableStateOf(false) }
    val usedMin = ((c?.dailyUsedSec ?: 0.0) / 60).toInt()
    val limitMin = ((c?.dailyLimitSec ?: 0.0) / 60).toInt()

    Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().navigationBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
        ScreenHeader(title, onBack = onBack, trailingIcon = Icons.Rounded.Tune, onTrailingClick = { showEdit = true }, fontSize = 23.sp)
        Spacer(Modifier.height(6.dp))
        DarkHero(Modifier.fillMaxWidth().height(178.dp)) {
            Column(Modifier.padding(20.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("СЕГОДНЯ", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, letterSpacing = 0.4.sp, color = Color(0xFFA9B5A2), modifier = Modifier.weight(1f))
                    if (allowance?.window != null) StatusChip("Окно ${allowance.window.start}–${allowance.window.end}", Color(0xFF1F2918), StrictorColors.Lime, height = 26.dp, fontSize = 11.sp)
                }
                Spacer(Modifier.height(8.dp))
                Row(verticalAlignment = Alignment.Bottom) {
                    Text(if (allowance == null) "0" else usedMin.toString(), fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 44.sp, lineHeight = 46.sp, color = StrictorColors.White)
                    Spacer(Modifier.width(8.dp))
                    Text(if (allowance == null) "/ не разрешено" else "/ $limitMin мин", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 17.sp, color = Color(0xFFC9D4C1), modifier = Modifier.padding(bottom = 6.dp))
                }
                Spacer(Modifier.height(10.dp))
                StrictorProgress(
                    progress = if (allowance == null) 0f else (usedMin.toFloat() / limitMin.coerceAtLeast(1)).coerceIn(0f, 1f),
                    modifier = Modifier.fillMaxWidth(), color = StrictorColors.Lime, track = Color(0xFF2A3524), height = 8.dp,
                )
                Spacer(Modifier.height(10.dp))
                Row {
                    val left = if (allowance == null) "Нет разрешения" else if (usedMin < limitMin) "Осталось ${limitMin - usedMin} мин" else "Лимит исчерпан"
                    Text(left, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, color = if (usedMin >= limitMin && allowance != null) Color(0xFFFF97A5) else StrictorColors.Lime)
                    Spacer(Modifier.weight(1f))
                    if (allowance != null) Text("Сессия ${((c?.sessionElapsedSec ?: 0.0) / 60).toInt()} / ${allowance.sessionMinutes ?: 0} мин", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, color = Color(0xFFC9D4C1))
                }
            }
        }
        Spacer(Modifier.height(14.dp))
        if (allowance == null) {
            StrictorCard(Modifier.fillMaxWidth(), corner = 26.dp) {
                Column(Modifier.padding(18.dp)) {
                    Text("Разрешение не настроено", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 16.sp, color = StrictorColors.Ink)
                    Spacer(Modifier.height(4.dp))
                    Text("Сейчас категория «$catLabel» запрещена всегда, кроме изменения правил через ИИ-чат или быстрого старта.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.sp, color = StrictorColors.Ink500)
                    Spacer(Modifier.height(12.dp))
                    StrictorButton("Разрешить 60 мин/день", onClick = {
                        val res = vm.applyOps(listOf(allowanceToSetOp(category, Allowance(60, sessionMinutes = 60, note = "Быстрое разрешение"))))
                        if (res.outcome == "pending") onOpenPending() else vm.actionMessage = res.message
                    }, height = 48.dp, corner = 18.dp, modifier = Modifier.fillMaxWidth())
                }
            }
        } else {
            SectionLabel("Условия правила")
            val tiles = listOf(
                Triple("Дневной лимит", "${allowance.dailyMinutes} мин/день", Icons.Rounded.Timer),
                Triple("Недельный лимит", allowance.weeklyMinutes?.let { "$it мин" } ?: "Без лимита", Icons.Rounded.DateRange),
                Triple("Лимит сессии", allowance.sessionMinutes?.let { "≤ $it мин" } ?: "Без лимита", Icons.Rounded.HourglassBottom),
                Triple("Дней в неделю", allowance.maxDaysPerWeek?.let { "≤ $it" } ?: "Без ограничения", Icons.Rounded.CalendarMonth),
                Triple("Дни отдыха", allowance.restDaysBetween?.toString() ?: "0", Icons.Rounded.Weekend),
                Triple("Дни недели", allowance.allowedDays?.let { TimeUtil.formatDays(it) } ?: "Любые", Icons.Rounded.Event),
            )
            for (row in tiles.chunked(2)) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    row.forEachIndexed { idx, (label, value, icon) ->
                        val highlight = label == "Дневной лимит"
                        StrictorCard(
                            Modifier.weight(1f).clickable { showEdit = true },
                            corner = 20.dp, elevation = 1.dp,
                            border = if (highlight) StrictorColors.Ink else null,
                        ) {
                            Column(Modifier.padding(14.dp)) {
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    Text(label, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, color = StrictorColors.Ink400, modifier = Modifier.weight(1f))
                                    if (highlight) Icon(Icons.Rounded.Edit, null, tint = StrictorColors.Ink500, modifier = Modifier.size(15.dp))
                                }
                                Spacer(Modifier.height(8.dp))
                                Text(value, fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 15.5.sp, color = StrictorColors.Ink)
                            }
                        }
                    }
                    if (row.size == 1) Spacer(Modifier.weight(1f))
                }
                Spacer(Modifier.height(10.dp))
            }
            StrictorCard(Modifier.fillMaxWidth(), corner = 24.dp, elevation = 1.dp) {
                Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("Окно доступа", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, color = StrictorColors.Ink400)
                        Text(allowance.window?.let { "${it.start}–${it.end}" } ?: "Любое время вне защиты", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.5.sp, color = StrictorColors.Ink)
                    }
                    Box(Modifier.width(1.dp).height(38.dp).background(StrictorColors.LineSoft))
                    Spacer(Modifier.width(14.dp))
                    Column(Modifier.weight(1f)) {
                        Text("Заметка", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, color = StrictorColors.Ink400)
                        Text(allowance.note.ifBlank { "—" }, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 13.5.sp, color = StrictorColors.Ink, maxLines = 2)
                    }
                }
            }
        }
        Spacer(Modifier.height(18.dp))
        if (allowance != null) {
            StrictorButton("Изменить дневной лимит", onClick = { showEdit = true }, modifier = Modifier.fillMaxWidth())
        }
        Spacer(Modifier.height(24.dp))
    }

    if (showEdit) {
        EditAllowanceSheet(vm, category, allowance, onDismiss = { showEdit = false }, onOpenPending = { showEdit = false; onOpenPending() })
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun EditAllowanceSheet(vm: MainViewModel, category: String, allowance: Allowance?, onDismiss: () -> Unit, onOpenPending: () -> Unit) {
    val state = vm.state
    val current = allowance?.dailyMinutes ?: 0
    var value by remember { mutableFloatStateOf(((if (current > 0) current else 60).toFloat())) }
    val target = value.roundToInt()
    val minVal = 30
    val maxVal = 240
    val base = allowance ?: Allowance(60, sessionMinutes = 60, note = "Разрешение")
    val newAllowance = base.copy(dailyMinutes = target, weeklyMinutes = base.weeklyMinutes?.let { maxOf(it, target) }, sessionMinutes = base.sessionMinutes?.let { maxOf(it, minOf(target, 120)) } ?: minOf(target, 120))
    val op = allowanceToSetOp(category, newAllowance)
    val ops = listOf(op)
    val preview = remember(target, state) { vm.previewOps(ops) }
    val effect = preview.effects.firstOrNull()
    val requiresCooling = state.runtime.mode == "strict" && preview.requiresCooling

    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = StrictorColors.White) {
        Column(Modifier.padding(horizontal = 24.dp).padding(bottom = 28.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Дневной лимит", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 24.sp, color = StrictorColors.Ink, modifier = Modifier.weight(1f))
                CircleIconButton(Icons.Rounded.Close, onClick = onDismiss, bg = StrictorColors.Paper, border = null, size = 36.dp)
            }
            Spacer(Modifier.height(16.dp))
            Row(verticalAlignment = Alignment.Bottom) {
                Text("$target", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 46.sp, lineHeight = 48.sp, color = StrictorColors.Ink)
                Spacer(Modifier.width(8.dp))
                Text("мин", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 17.sp, color = StrictorColors.Ink500, modifier = Modifier.padding(bottom = 8.dp))
                Spacer(Modifier.weight(1f))
                StatusChip(if (allowance != null) "Было ${allowance.dailyMinutes} мин" else "Новое разрешение", StrictorColors.Paper2, StrictorColors.Ink500, height = 28.dp)
            }
            Spacer(Modifier.height(12.dp))
            Slider(
                value = value.coerceIn(minVal.toFloat(), maxVal.toFloat()), onValueChange = { value = it },
                valueRange = minVal.toFloat()..maxVal.toFloat(), steps = 13,
                colors = SliderDefaults.colors(thumbColor = StrictorColors.White, activeTrackColor = StrictorColors.Ink, inactiveTrackColor = Color(0xFFE4E7DF), activeTickColor = Color.Transparent, inactiveTickColor = Color.Transparent),
                modifier = Modifier.fillMaxWidth(),
            )
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                listOf("$minVal", "$maxVal").forEach { Text(it, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 11.5.sp, color = StrictorColors.Ink400) }
            }
            Spacer(Modifier.height(12.dp))
            val isRelax = effect?.kind == "relax"
            val isTighten = effect?.kind == "tighten"
            val isNoop = effect == null || effect.kind == "noop"
            val text = when {
                isNoop -> "Лимит не изменился."
                isRelax && state.runtime.mode == "strict" -> "Послабление. В строгом режиме изменение ждёт ${TimeUtil.formatCooldownHours(preview.cooldownHours)} и подтверждения."
                isRelax -> "Послабление. В мягком режиме применится сразу, без паузы и подтверждения."
                isTighten -> "Ужесточение. Применится сразу${if (state.runtime.mode == "strict") " — при желании можно подтвердить" else ""}."
                else -> effect?.let { Texts.effectText(it) } ?: ""
            }
            InfoNote(text, icon = if (isRelax) Icons.Rounded.HourglassBottom else Icons.Rounded.Info, bg = if (isRelax) StrictorColors.AmberSoft else StrictorColors.GreenSoft, fg = if (isRelax) StrictorColors.AmberText else StrictorColors.GreenText, border = if (isRelax) null else Color(0xFFC8EBD9))
            Spacer(Modifier.height(16.dp))
            val cta = when {
                isNoop -> "Нет изменений"
                isRelax && state.runtime.mode == "strict" -> "Отложить на ${TimeUtil.formatCooldownHours(preview.cooldownHours)}"
                else -> "Сохранить лимит"
            }
            StrictorButton(cta, onClick = {
                if (isNoop) return@StrictorButton
                val res = vm.applyOps(ops)
                if (res.outcome == "pending") onOpenPending()
                else {
                    vm.actionMessage = res.message
                    onDismiss()
                }
            }, enabled = !isNoop, modifier = Modifier.fillMaxWidth(), height = 54.dp)
            Spacer(Modifier.height(10.dp))
            StrictorButton("Отмена", onClick = onDismiss, variant = ButtonVariant.Secondary, icon = null, centered = true, height = 44.dp, modifier = Modifier.fillMaxWidth())
        }
    }
}

// =========================================================================== HOURS
@Composable
fun HoursScreen(vm: MainViewModel, onBack: () -> Unit, onOpenPending: () -> Unit) {
    val state = vm.state
    var intervals by remember { mutableStateOf(state.policy.protectedHours) }
    val selectedDays = remember { mutableStateListOf<Int>().also { it.addAll(listOf(0, 1, 2, 3, 4)) } }
    var start by remember { mutableStateOf("09:00") }
    var end by remember { mutableStateOf("18:00") }
    var error by remember { mutableStateOf<String?>(null) }

    fun weeklyHours(list: List<ScheduleInterval>): Double {
        var total = 0.0
        for (iv in list) {
            val s = runCatching { TimeUtil.parseHhmm(iv.start) }.getOrDefault(0)
            val e = runCatching { TimeUtil.parseHhmm(iv.end) }.getOrDefault(0)
            val mins = ((e - s) % 1440 + 1440) % 1440
            total += mins * iv.days.size
        }
        return total / 60.0
    }
    val totalH = weeklyHours(intervals)

    Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().navigationBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
        ScreenHeader("Защищённые часы", onBack = onBack, fontSize = 23.sp)
        Spacer(Modifier.height(6.dp))
        LimeHero(Modifier.fillMaxWidth().height(126.dp)) {
            Row(Modifier.padding(20.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("ПОД ЗАЩИТОЙ", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, color = Color(0xFF35411F))
                    Spacer(Modifier.height(4.dp))
                    Text("${if (totalH == totalH.toLong().toDouble()) totalH.toInt().toString() else "%.1f".format(totalH)} ч в неделю", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 25.sp, color = StrictorColors.Ink)
                    Text(TimeUtil.formatSchedule(intervals), fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, color = Color(0xFF27301B), maxLines = 1)
                }
                Box(Modifier.size(70.dp).clip(CircleShape).background(StrictorColors.White), contentAlignment = Alignment.Center) {
                    Icon(Icons.Rounded.Schedule, null, tint = StrictorColors.Ink, modifier = Modifier.size(34.dp))
                }
            }
        }
        Spacer(Modifier.height(12.dp))
        StrictorCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp)) {
                Text("ДНИ ДЛЯ НОВОГО ИНТЕРВАЛА", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, color = StrictorColors.Ink400)
                Spacer(Modifier.height(10.dp))
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    WEEKDAY_SHORT.forEachIndexed { idx, d ->
                        val active = idx in selectedDays
                        Box(
                            Modifier.size(width = 38.dp, height = 50.dp).clip(RoundedCornerShape(14.dp)).background(if (active) StrictorColors.Ink else StrictorColors.Paper)
                                .clickable { if (active) selectedDays.remove(idx) else { selectedDays.add(idx); selectedDays.sort() } },
                            contentAlignment = Alignment.Center,
                        ) { Text(d, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 13.sp, color = if (active) StrictorColors.White else StrictorColors.Ink500) }
                    }
                }
            }
        }
        Spacer(Modifier.height(12.dp))
        SectionLabel("Интервалы")
        if (intervals.isEmpty()) {
            InfoNote("Защищённые часы не заданы — свободный график.", icon = Icons.Rounded.Info, bg = StrictorColors.Paper2, fg = StrictorColors.Ink500)
            Spacer(Modifier.height(8.dp))
        }
        intervals.forEachIndexed { i, iv ->
            StrictorCard(Modifier.fillMaxWidth().padding(bottom = 8.dp), corner = 24.dp, elevation = 1.dp) {
                Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                    IconTile(Icons.Rounded.Schedule, StrictorColors.LimeSoft, StrictorColors.Ink, size = 42.dp, iconSize = 22.dp)
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text(TimeUtil.formatDays(iv.days), fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, color = StrictorColors.Ink400)
                        Text("${iv.start} — ${iv.end}", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 18.sp, color = StrictorColors.Ink)
                    }
                    CircleIconButton(Icons.Rounded.Delete, onClick = { intervals = intervals.toMutableList().also { it.removeAt(i) } }, size = 38.dp, border = null, fg = StrictorColors.Ink400)
                }
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(start, { start = it.take(5) }, singleLine = true, label = { Text("Начало", fontFamily = Manrope, fontSize = 11.sp) }, shape = RoundedCornerShape(16.dp), modifier = Modifier.weight(1f),
                colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = StrictorColors.Ink, unfocusedBorderColor = StrictorColors.Line, focusedContainerColor = StrictorColors.White, unfocusedContainerColor = StrictorColors.White))
            OutlinedTextField(end, { end = it.take(5) }, singleLine = true, label = { Text("Конец", fontFamily = Manrope, fontSize = 11.sp) }, shape = RoundedCornerShape(16.dp), modifier = Modifier.weight(1f),
                colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = StrictorColors.Ink, unfocusedBorderColor = StrictorColors.Line, focusedContainerColor = StrictorColors.White, unfocusedContainerColor = StrictorColors.White))
            CircleIconButton(Icons.Rounded.Add, onClick = {
                error = null
                if (selectedDays.isEmpty()) { error = "Выберите хотя бы один день"; return@CircleIconButton }
                runCatching { TimeUtil.validateSchedule(listOf(ScheduleInterval(selectedDays.toList(), start, end))).first() }
                    .onSuccess { intervals = intervals + it }
                    .onFailure { error = "Неверное время. Формат ЧЧ:ММ, начало и конец не совпадают." }
            }, size = 48.dp, bg = StrictorColors.LimeWash, fg = StrictorColors.Ink, border = Color(0xFFD9EAA0))
        }
        if (error != null) {
            Spacer(Modifier.height(8.dp))
            InfoNote(error!!, icon = Icons.Rounded.Error, bg = StrictorColors.RedSoft, fg = StrictorColors.RedText)
        }
        Spacer(Modifier.height(12.dp))
        InfoNote("Сокращение или сдвиг интервала — послабление: пауза ${state.config.cooldowns.hours} ч и подтверждение.", icon = Icons.Rounded.HourglassTop)
        Spacer(Modifier.height(16.dp))
        val preview = remember(intervals, state) {
            vm.previewOps(listOf(buildJsonObject {
                put("op", "set_protected_hours")
                put("schedule", AppJson.encodeToJsonElement(kotlinx.serialization.builtins.ListSerializer(ScheduleInterval.serializer()), intervals))
            }))
        }
        StrictorButton("Сохранить расписание", onClick = {
            val ops = listOf(buildJsonObject {
                put("op", "set_protected_hours")
                put("schedule", AppJson.encodeToJsonElement(kotlinx.serialization.builtins.ListSerializer(ScheduleInterval.serializer()), intervals))
            })
            val res = vm.applyOps(ops)
            if (res.outcome == "pending") onOpenPending()
            else {
                vm.actionMessage = res.message
                onBack()
            }
        }, enabled = preview.valid && preview.hasChanges, modifier = Modifier.fillMaxWidth(), height = 54.dp)
        if (!preview.valid) {
            Spacer(Modifier.height(6.dp))
            Text(preview.issues.joinToString("; ") { Texts.issueText(it) }, fontFamily = Manrope, fontSize = 12.sp, color = StrictorColors.RedText)
        }
        Spacer(Modifier.height(24.dp))
    }
}

// =========================================================================== COOLDOWNS
@Composable
fun CooldownsScreen(vm: MainViewModel, onBack: () -> Unit, onOpenPending: () -> Unit) {
    val state = vm.state
    var hours by remember { mutableStateOf(state.config.cooldowns.hours) }
    val ops = if (hours != state.config.cooldowns.hours) {
        listOf(buildJsonObject { put("op", "set_config"); put("key", "cooldowns.hours"); put("value", hours) })
    } else emptyList()
    val preview = remember(ops, state) { vm.previewOps(ops) }

    Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().navigationBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
        ScreenHeader("Охлаждение", onBack = onBack, fontSize = 23.sp)
        Spacer(Modifier.height(6.dp))
        LimeHero(Modifier.fillMaxWidth().height(116.dp)) {
            Column(Modifier.padding(20.dp)) {
                Text("Охлаждение", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 21.sp, color = StrictorColors.Ink)
                Spacer(Modifier.height(4.dp))
                Text("Ужесточения — сразу. Любое послабление ждёт охлаждения и подтверждения.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, lineHeight = 17.sp, color = Color(0xFF27301B))
            }
        }
        Spacer(Modifier.height(12.dp))
        StrictorCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(horizontal = 16.dp, vertical = 10.dp)) {
                CooldownStepperRow(
                    "Охлаждение",
                    "Пауза перед послаблением",
                    Icons.Rounded.HourglassBottom,
                    hours,
                    divider = false,
                ) { hours = it }
            }
        }
        Spacer(Modifier.height(12.dp))
        InfoNote("Увеличение — ужесточение (сразу). Уменьшение — послабление: пауза по старому значению.", icon = Icons.Rounded.Info, bg = StrictorColors.Paper2, fg = StrictorColors.Ink500)
        if (ops.isNotEmpty() && preview.valid) {
            Spacer(Modifier.height(10.dp))
            val relax = preview.effects.any { it.kind == "relax" }
            InfoNote(
                if (relax) "Послабление: в строгом режиме ждёт ${TimeUtil.formatCooldownHours(preview.cooldownHours)} и подтверждение; в мягком режиме применится сразу."
                else "Ужесточение: применится сразу.",
                icon = if (relax) Icons.Rounded.HourglassBottom else Icons.Rounded.Bolt,
                bg = if (relax) StrictorColors.AmberSoft else StrictorColors.GreenSoft,
                fg = if (relax) StrictorColors.AmberText else StrictorColors.GreenText,
            )
        }
        Spacer(Modifier.height(16.dp))
        StrictorButton("Сохранить", onClick = {
            val res = vm.applyOps(ops)
            if (res.outcome == "pending") onOpenPending()
            else {
                vm.actionMessage = res.message
                onBack()
            }
        }, enabled = ops.isNotEmpty() && preview.valid, modifier = Modifier.fillMaxWidth(), height = 54.dp)
        Spacer(Modifier.height(24.dp))
    }
}

// =========================================================================== TRUSTED PACKAGES
@Composable
fun TrustedPackagesScreen(vm: MainViewModel, onBack: () -> Unit, onOpenPending: () -> Unit) {
    val state = vm.state
    val stored = state.config.monitor.trustedPackages
    val hidden = stored.filter { isIgnoredTrustedPackage(it) }
    var packages by remember { mutableStateOf(stored.filterNot { isIgnoredTrustedPackage(it) }.sorted()) }
    var newPkg by remember { mutableStateOf("") }
    val ops = remember(packages, state) {
        val next = (hidden + packages).distinct().sorted()
        if (next != stored) listOf(buildJsonObject {
            put("op", "set_config"); put("key", "monitor.trusted_packages")
            put("value", JsonArray(next.map { JsonPrimitive(it) }))
        }) else emptyList()
    }
    val preview = remember(ops, state) { vm.previewOps(ops) }
    Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().navigationBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
        ScreenHeader("Доверенные приложения", onBack = onBack, fontSize = 23.sp)
        Spacer(Modifier.height(6.dp))
        InfoNote("Эти пакеты Android не отправляются на классификацию. Системные оболочки, лаунчер, настройки и звонки уже включены; браузеры, Store и медиаплееры намеренно не доверяются.", icon = Icons.Rounded.Shield, bg = StrictorColors.LimeWash, fg = StrictorColors.Ink, border = Color(0xFFD9EAA0))
        Spacer(Modifier.height(12.dp))
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(newPkg, { newPkg = it.take(120) }, singleLine = true, placeholder = { Text("com.example.app", fontFamily = Manrope, fontSize = 13.sp, color = StrictorColors.Ink400) }, shape = RoundedCornerShape(16.dp), modifier = Modifier.weight(1f),
                colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = StrictorColors.Ink, unfocusedBorderColor = StrictorColors.Line, focusedContainerColor = StrictorColors.White, unfocusedContainerColor = StrictorColors.White))
            CircleIconButton(Icons.Rounded.Add, onClick = {
                val p = newPkg.trim().lowercase()
                if (p.isNotEmpty() && p !in packages && !isIgnoredTrustedPackage(p)) { packages = (packages + p).sorted(); newPkg = "" }
            }, size = 48.dp, bg = StrictorColors.Lime, fg = StrictorColors.Ink, border = null)
        }
        Spacer(Modifier.height(12.dp))
        StrictorCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(vertical = 4.dp)) {
                packages.sorted().forEachIndexed { i, pkg ->
                    Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Rounded.VerifiedUser, null, tint = StrictorColors.Ink500, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.width(10.dp))
                        Text(pkg, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, color = StrictorColors.Ink, modifier = Modifier.weight(1f))
                        Icon(Icons.Rounded.Close, null, tint = StrictorColors.Ink400, modifier = Modifier.size(20.dp).clickable {
                            packages = packages.filter { it != pkg }
                        })
                    }
                    if (i < packages.size - 1) Box(Modifier.fillMaxWidth().padding(start = 42.dp).height(1.dp).background(StrictorColors.LineSoft))
                }
            }
        }
        if (ops.isNotEmpty() && preview.valid) {
            Spacer(Modifier.height(12.dp))
            val relax = preview.effects.any { it.kind == "relax" }
            InfoNote(
                if (relax) "Добавление доверенного пакета — послабление: в строгом режиме ждёт ${TimeUtil.formatCooldownHours(preview.cooldownHours)} и подтверждение."
                else "Удаление пакета — ужесточение: применится сразу.",
                icon = if (relax) Icons.Rounded.HourglassBottom else Icons.Rounded.Bolt,
                bg = if (relax) StrictorColors.AmberSoft else StrictorColors.GreenSoft,
                fg = if (relax) StrictorColors.AmberText else StrictorColors.GreenText,
            )
        }
        Spacer(Modifier.height(16.dp))
        StrictorButton("Сохранить", onClick = {
            val res = vm.applyOps(ops)
            if (res.outcome == "pending") onOpenPending()
            else {
                vm.actionMessage = res.message
                onBack()
            }
        }, enabled = ops.isNotEmpty() && preview.valid, modifier = Modifier.fillMaxWidth(), height = 54.dp)
        Spacer(Modifier.height(24.dp))
    }
}
