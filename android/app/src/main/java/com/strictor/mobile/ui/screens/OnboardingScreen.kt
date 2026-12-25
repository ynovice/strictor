package com.strictor.mobile.ui.screens

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.strictor.mobile.BuildConfig
import com.strictor.mobile.R
import com.strictor.mobile.core.*
import com.strictor.mobile.ui.MainViewModel
import com.strictor.mobile.ui.components.*
import com.strictor.mobile.ui.theme.Manrope
import com.strictor.mobile.ui.theme.StrictorColors
import com.strictor.mobile.ui.theme.Unbounded
import kotlinx.coroutines.launch

@Composable
fun OnboardingScreen(vm: MainViewModel) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var step by remember { mutableStateOf(0) }
    var apiKey by remember { mutableStateOf("") }
    var keyVisible by remember { mutableStateOf(false) }
    var keyResult by remember { mutableStateOf<KeyCheckResult?>(null) }
    var keyChecking by remember { mutableStateOf(false) }
    val cfg = remember { mutableStateOf(StrictorConfig()) }
    val days = remember { mutableStateListOf(0, 1, 2, 3, 4) }
    val intervals = remember { mutableStateListOf(ScheduleInterval(listOf(0, 1, 2, 3, 4), "09:00", "18:00")) }
    var intervalStart by remember { mutableStateOf("09:00") }
    var intervalEnd by remember { mutableStateOf("18:00") }
    var schedule by remember { mutableStateOf(defaultProtectedHours()) }
    val starterOn = remember { mutableStateMapOf<String, Boolean>() }
    val starterCats = remember { Categories.defaultCategories().filter { it.kind == Categories.KIND_LEISURE } }

    Column(
        Modifier.fillMaxSize().background(StrictorColors.Paper).systemBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp),
    ) {
        when (step) {
            0 -> WelcomeStep(onStart = { step = 1 })
            1 -> WizardStep(
                step = 1, onBack = { step = 0 },
                title = "Подключите DeepSeek",
                lead = "Ключ нужен, чтобы Страж понимал, что происходит на экране. Проверим его сразу.",
            ) {
                Column {
                    Text("API-КЛЮЧ", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, color = StrictorColors.Ink500, modifier = Modifier.padding(bottom = 8.dp))
                    OutlinedTextField(
                        value = apiKey, onValueChange = { apiKey = it.take(200); keyResult = null },
                        modifier = Modifier.fillMaxWidth(), singleLine = true,
                        placeholder = { Text("sk-…", color = StrictorColors.Ink400, fontFamily = Manrope) },
                        visualTransformation = if (keyVisible) VisualTransformation.None else PasswordVisualTransformation(),
                        trailingIcon = {
                            IconButtonNoRipple(onClick = { keyVisible = !keyVisible }) {
                                Icon(if (keyVisible) Icons.Rounded.VisibilityOff else Icons.Rounded.Visibility, null, tint = StrictorColors.Ink500)
                            }
                        },
                        shape = RoundedCornerShape(20.dp),
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = StrictorColors.Ink, unfocusedBorderColor = StrictorColors.Line,
                            focusedContainerColor = StrictorColors.White, unfocusedContainerColor = StrictorColors.White,
                            focusedTextColor = StrictorColors.Ink, unfocusedTextColor = StrictorColors.Ink,
                            cursorColor = StrictorColors.Ink,
                        ),
                    )
                    Spacer(Modifier.height(12.dp))
                    when {
                        keyChecking -> Row(verticalAlignment = Alignment.CenterVertically) {
                            Icon(Icons.Rounded.Refresh, null, tint = StrictorColors.Ink500, modifier = Modifier.size(18.dp))
                            Spacer(Modifier.width(6.dp)); Text("Проверяем ключ…", fontFamily = Manrope, fontSize = 13.sp, color = StrictorColors.Ink500)
                        }
                        keyResult?.ok == true -> StrictorCard(Modifier.fillMaxWidth(), corner = 26.dp, background = Color(0xFFF1FBF6), border = Color(0xFFC8EBD9), elevation = 0.dp) {
                            Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                                IconTile(Icons.Rounded.VerifiedUser, StrictorColors.White, StrictorColors.Green, size = 46.dp, corner = 15.dp, iconSize = 24.dp)
                                Spacer(Modifier.width(12.dp))
                                Column(Modifier.weight(1f)) {
                                    Text("Ключ действителен", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 15.sp, color = StrictorColors.Ink)
                                    Text("DeepSeek API отвечает", fontFamily = Manrope, fontSize = 12.5.sp, color = StrictorColors.Ink500)
                                }
                                Column(horizontalAlignment = Alignment.End) {
                                    Text(keyResult?.balance ?: "—", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 19.sp, color = StrictorColors.Ink)
                                    Text("${keyResult?.currency ?: ""} · баланс".trim(), fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 11.5.sp, color = StrictorColors.Ink500)
                                }
                            }
                        }
                        keyResult?.ok == false -> InfoNote(keyResult?.error ?: "Ключ не прошёл проверку", icon = Icons.Rounded.Error, bg = StrictorColors.RedSoft, fg = StrictorColors.RedText)
                    }
                    Spacer(Modifier.height(14.dp))
                    StrictorButton(
                        text = if (keyChecking) "Проверяем…" else "Проверить ключ", onClick = {
                            if (apiKey.isNotBlank() && !keyChecking) {
                                keyChecking = true
                                scope.launch {
                                    keyResult = vm.validateKeyForSetup(apiKey)
                                    keyChecking = false
                                }
                            }
                        }, variant = if (keyResult?.ok == true) ButtonVariant.Secondary else ButtonVariant.Primary,
                        icon = Icons.Rounded.Key, centered = true, height = 50.dp, enabled = apiKey.isNotBlank() && !keyChecking,
                    )
                    Spacer(Modifier.height(12.dp))
                    CardRow(icon = Icons.Rounded.OpenInNew, title = "Где взять ключ?", subtitle = "platform.deepseek.com → API keys", tileBg = StrictorColors.LimeSoft) {
                        runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://platform.deepseek.com/api_keys"))) }
                    }
                    Spacer(Modifier.height(12.dp))
                    InfoNote("Ключ хранится только на этом устройстве.", icon = Icons.Rounded.Lock, bg = StrictorColors.Paper2, fg = StrictorColors.Ink500)
                }
                Spacer(Modifier.height(20.dp))
                StrictorButton(
                    "Продолжить", onClick = { step = 2 },
                    enabled = keyResult?.ok == true, modifier = Modifier.fillMaxWidth(),
                )
                if (BuildConfig.DEBUG) {
                    Spacer(Modifier.height(6.dp))
                    Text(
                        "Продолжить без проверки (debug)", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, color = StrictorColors.Ink400,
                        textAlign = TextAlign.Center, modifier = Modifier.fillMaxWidth().clickable {
                            if (apiKey.isBlank()) apiKey = "sk-debug-local-key"
                            keyResult = KeyCheckResult(ok = true, available = true, balance = "—", currency = "")
                            step = 2
                        }.padding(10.dp),
                    )
                }
                Spacer(Modifier.height(20.dp))
            }
            2 -> WizardStep(
                step = 2, onBack = { step = 1 },
                title = "Когда работать\nособенно важно",
                lead = "В защищённые часы контролируемые категории (игры, развлечения, музыка) запрещены — даже с разрешением.",
            ) {
                Column {
                    StrictorCard(Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(18.dp)) {
                            Text("ДНИ НЕДЕЛИ", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, color = StrictorColors.Ink400)
                            Spacer(Modifier.height(12.dp))
                            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                WEEKDAY_SHORT.forEachIndexed { idx, d ->
                                    val active = idx in days
                                    Box(
                                        Modifier.size(width = 38.dp, height = 50.dp).clip(RoundedCornerShape(14.dp))
                                            .background(if (active) StrictorColors.Ink else StrictorColors.Paper)
                                            .clickable { if (active) days.remove(idx) else { days.add(idx); days.sort() } },
                                        contentAlignment = Alignment.Center,
                                    ) { Text(d, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 13.sp, color = if (active) StrictorColors.White else StrictorColors.Ink500) }
                                }
                            }
                            Spacer(Modifier.height(12.dp))
                            Text("${days.size} активных дней · ${if (intervals.isEmpty()) "0" else "${intervals.size * 9} ч"} под защитой", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, color = StrictorColors.Ink500)
                        }
                    }
                    Spacer(Modifier.height(12.dp))
                    intervals.forEachIndexed { i, iv ->
                        StrictorCard(Modifier.fillMaxWidth().padding(bottom = 8.dp), corner = 24.dp, elevation = 1.dp) {
                            Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                                IconTile(Icons.Rounded.Schedule, StrictorColors.LimeSoft, StrictorColors.Ink, size = 42.dp, iconSize = 22.dp)
                                Spacer(Modifier.width(12.dp))
                                Column(Modifier.weight(1f)) {
                                    Text("Интервал", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, color = StrictorColors.Ink400)
                                    Text("${iv.start} — ${iv.end}", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 18.sp, color = StrictorColors.Ink)
                                }
                                CircleIconButton(Icons.Rounded.Delete, onClick = { intervals.removeAt(i) }, size = 38.dp, border = null, fg = StrictorColors.Ink400)
                            }
                        }
                    }
                    if (days.isNotEmpty()) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Box(Modifier.weight(1f)) {
                                OutlinedTextField(intervalStart, { intervalStart = it.take(5) }, singleLine = true, label = { Text("Начало", fontFamily = Manrope, fontSize = 11.sp) }, shape = RoundedCornerShape(16.dp),
                                    colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = StrictorColors.Ink, unfocusedBorderColor = StrictorColors.Line, focusedContainerColor = StrictorColors.White, unfocusedContainerColor = StrictorColors.White))
                            }
                            Box(Modifier.weight(1f)) {
                                OutlinedTextField(intervalEnd, { intervalEnd = it.take(5) }, singleLine = true, label = { Text("Конец", fontFamily = Manrope, fontSize = 11.sp) }, shape = RoundedCornerShape(16.dp),
                                    colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = StrictorColors.Ink, unfocusedBorderColor = StrictorColors.Line, focusedContainerColor = StrictorColors.White, unfocusedContainerColor = StrictorColors.White))
                            }
                            CircleIconButton(Icons.Rounded.Add, onClick = {
                                runCatching {
                                    val iv = TimeUtil.validateSchedule(listOf(ScheduleInterval(days.toList(), intervalStart, intervalEnd))).first()
                                    intervals.add(ScheduleInterval(days.toList(), iv.start, iv.end))
                                }.onFailure { vm.actionMessage = "Формат времени — ЧЧ:ММ (например, 19:00)" }
                            }, size = 46.dp, bg = StrictorColors.LimeSoft, fg = StrictorColors.Ink, border = null)
                        }
                    }
                    Spacer(Modifier.height(10.dp))
                    InfoNote("Сокращение или сдвиг интервала — послабление: пауза ${cfg.value.cooldowns.hours} ч и подтверждение.", icon = Icons.Rounded.HourglassTop)
                }
                Spacer(Modifier.height(18.dp))
                StrictorButton("Продолжить", onClick = {
                    val newSched = intervals.mapNotNull { iv ->
                        val ds = if (days.isNotEmpty()) days.toList() else iv.days
                        if (ds.isEmpty()) null else iv.copy(days = ds)
                    }
                    schedule = newSched
                    step = 3
                }, modifier = Modifier.fillMaxWidth())
                Spacer(Modifier.height(20.dp))
            }
            3 -> WizardStep(
                step = 3, onBack = { step = 2 },
                title = "Пауза перед\nпослаблением",
                lead = "Ужесточения действуют сразу. Любое послабление ждёт охлаждения и подтверждения.",
            ) {
                Column {
                    StrictorCard(Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(horizontal = 16.dp, vertical = 12.dp)) {
                            CooldownStepperRow(
                                "Охлаждение",
                                "Длительность паузы",
                                Icons.Rounded.HourglassBottom,
                                cfg.value.cooldowns.hours,
                                divider = false,
                            ) { v -> cfg.value = cfg.value.copy(cooldowns = CooldownsConfig(hours = v)) }
                        }
                    }
                    Spacer(Modifier.height(12.dp))
                    InfoNote("Одновременно — только одно изменение. Уменьшение охлаждения — тоже послабление: пауза по старому значению.", icon = Icons.Rounded.Info, bg = StrictorColors.LimeWash, fg = StrictorColors.Ink, border = Color(0xFFD9EAA0))
                }
                Spacer(Modifier.height(18.dp))
                StrictorButton("Продолжить", onClick = { step = 4 }, modifier = Modifier.fillMaxWidth())
                Spacer(Modifier.height(20.dp))
            }
            4 -> WizardStep(
                step = 4, onBack = { step = 3 },
                title = "С чего начнём?",
                lead = "Стартовые разрешения для игр, развлечений и музыки — позже их можно изменить.",
            ) {
                Column {
                    starterCats.forEachIndexed { idx, c ->
                        if (idx > 0) Spacer(Modifier.height(12.dp))
                        val pal = categoryPalette(c.id, enabled = true)
                        val subtitle = when (c.id) {
                            "gaming" -> "Запрещены без разрешения"
                            "entertainment" -> "Видео, соцсети, стриминг"
                            "music" -> "Музыка, плееры, плейлисты"
                            else -> "Запрещены без разрешения"
                        }
                        PermissionToggleCard(c.name, subtitle, categoryIcon(c.id), pal.tileBg, pal.tileFg, starterOn[c.id] == true) { starterOn[c.id] = it }
                    }
                    Spacer(Modifier.height(12.dp))
                    InfoNote("Все запреты — рекомендуемый старт. Разрешить можно в любой момент. Если включить — стартовый лимит 60 мин/день.", icon = Icons.Rounded.Info, bg = StrictorColors.Paper2, fg = StrictorColors.Ink500)
                    Spacer(Modifier.height(12.dp))
                    StrictorCard(Modifier.fillMaxWidth(), corner = 26.dp, background = StrictorColors.Ink, elevation = 2.dp) {
                        Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                            IconTile(Icons.Rounded.Bolt, StrictorColors.Lime, StrictorColors.Ink, size = 36.dp, corner = 12.dp, iconSize = 20.dp)
                            Spacer(Modifier.width(12.dp))
                            Column {
                                Text("Запуск в мягком режиме", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 15.sp, color = StrictorColors.White)
                                Spacer(Modifier.height(2.dp))
                                Text("Изменения применяются сразу — без охлаждения и подтверждения. Строгий режим можно включить позже. Понадобятся доступ к экрану и разрешение оверлея.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, lineHeight = 16.sp, color = Color(0xFFC6CEC5))
                            }
                        }
                    }
                }
                Spacer(Modifier.height(18.dp))
                StrictorButton("Запустить в мягком режиме", onClick = {
                    val starterAllowances = starterCats.fold(Allowances()) { acc, c ->
                        if (starterOn[c.id] == true) acc.with(c.id, Allowance(60, sessionMinutes = 60, note = "Стартовое разрешение")) else acc
                    }
                    val policy = Policy(protectedHours = schedule, allowances = starterAllowances)
                    vm.completeSetup(apiKey.trim(), cfg.value, policy)
                }, variant = ButtonVariant.Lime, modifier = Modifier.fillMaxWidth())
                Spacer(Modifier.height(24.dp))
            }
        }
    }
}


@Composable
private fun IconButtonNoRipple(onClick: () -> Unit, content: @Composable () -> Unit) {
    Box(Modifier.size(42.dp).clip(RoundedCornerShape(12.dp)).clickable { onClick() }, contentAlignment = Alignment.Center) { content() }
}

@Composable
private fun WelcomeStep(onStart: () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(top = 20.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            LogoMark(size = 36.dp, fontSize = 17.sp)
            Spacer(Modifier.width(10.dp))
            BrandWordmark(fontSize = 16.sp)
            Spacer(Modifier.weight(1f))
            StatusChip("v1.0", StrictorColors.White, StrictorColors.Ink500, height = 26.dp, fontSize = 11.sp)
        }
        Spacer(Modifier.height(26.dp))
        StatusChip("СТРАЖ ДИСЦИПЛИНЫ", StrictorColors.LimeSoft, StrictorColors.Ink, icon = Icons.Rounded.Shield, height = 30.dp, fontSize = 11.5.sp)
        Spacer(Modifier.height(14.dp))
        Text("Дисциплина\nбез лишних слов.", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 35.sp, lineHeight = 41.sp, letterSpacing = (-0.8).sp, color = StrictorColors.Ink)
        Spacer(Modifier.height(12.dp))
        Text("Strictor следит за тем, что происходит на экране, и возвращает к работе, когда вы теряете фокус.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 14.5.sp, lineHeight = 20.sp, color = StrictorColors.Ink500)
        Spacer(Modifier.height(20.dp))
        LimeHero(Modifier.fillMaxWidth().height(256.dp)) {
            Image(
                painter = painterResource(R.drawable.statue_discobolus_ink), contentDescription = null,
                contentScale = ContentScale.Fit, modifier = Modifier.align(Alignment.CenterEnd).padding(end = 6.dp, top = 4.dp, bottom = 4.dp).width(158.dp).height(246.dp),
            )
            Column(Modifier.padding(18.dp)) {
                StatusChip("DeepSeek Vision", StrictorColors.White, StrictorColors.Ink, icon = Icons.Rounded.AutoAwesome, height = 30.dp, fontSize = 11.5.sp)
                Spacer(Modifier.height(8.dp))
                StatusChip("Пауза и подтверждение", StrictorColors.White, StrictorColors.Ink, icon = Icons.Rounded.Lock, height = 30.dp, fontSize = 11.5.sp)
                Spacer(Modifier.weight(1f))
                StrictorCard(Modifier.width(170.dp), corner = 18.dp, elevation = 1.dp) {
                    Row(Modifier.padding(10.dp), verticalAlignment = Alignment.CenterVertically) {
                        IconTile(Icons.Rounded.Bolt, StrictorColors.Ink, StrictorColors.Lime, size = 30.dp, corner = 10.dp, iconSize = 17.dp)
                        Spacer(Modifier.width(8.dp))
                        Column {
                            Text("Ты решаешь.", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 12.5.sp, color = StrictorColors.Ink)
                            Text("Страж напоминает.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 11.sp, color = StrictorColors.Ink500)
                        }
                    }
                }
            }
        }
        Spacer(Modifier.height(14.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            StatusChip("Правила локально", StrictorColors.LimeSoft, StrictorColors.Ink, height = 28.dp, fontSize = 10.5.sp)
            StatusChip("ИИ-проверка", StrictorColors.White, StrictorColors.Ink, height = 28.dp, fontSize = 10.5.sp)
            StatusChip("Строгий режим", StrictorColors.Ink, StrictorColors.Lime, height = 28.dp, fontSize = 10.5.sp)
        }
        Spacer(Modifier.height(22.dp))
        StrictorButton("Настроить за 2 минуты", onClick = onStart, modifier = Modifier.fillMaxWidth())
        Spacer(Modifier.height(8.dp))
        Text("У меня уже есть ключ", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 13.5.sp, color = StrictorColors.Ink500, textAlign = TextAlign.Center, modifier = Modifier.fillMaxWidth().clickable { onStart() }.padding(10.dp))
        Spacer(Modifier.height(16.dp))
    }
}

@Composable
private fun WizardStep(step: Int, onBack: () -> Unit, title: String, lead: String, content: @Composable () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(top = 14.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            CircleIconButton(Icons.Rounded.ArrowBack, onBack, border = null)
            Spacer(Modifier.width(12.dp))
            Text("Шаг $step из 4", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.sp, color = StrictorColors.Ink, modifier = Modifier.weight(1f))
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                repeat(4) { i ->
                    Box(Modifier.width(28.dp).height(6.dp).clip(RoundedCornerShape(3.dp)).background(if (i < step) StrictorColors.Lime else Color(0xFFE0E3DB)))
                }
            }
        }
        Spacer(Modifier.height(18.dp))
        Text(title, fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 28.sp, lineHeight = 33.sp, letterSpacing = (-0.4).sp, color = StrictorColors.Ink)
        Spacer(Modifier.height(10.dp))
        Text(lead, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 14.5.sp, lineHeight = 20.sp, color = StrictorColors.Ink500)
        Spacer(Modifier.height(20.dp))
        content()
    }
}

@Composable
private fun CardRow(icon: ImageVector, title: String, subtitle: String, tileBg: Color, onClick: () -> Unit) {
    StrictorCard(Modifier.fillMaxWidth().clickable { onClick() }, corner = 22.dp, elevation = 1.dp) {
        Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
            IconTile(icon, tileBg, StrictorColors.Ink, size = 38.dp, corner = 12.dp, iconSize = 20.dp)
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(title, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 13.5.sp, color = StrictorColors.Ink)
                Text(subtitle, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, color = StrictorColors.Ink500)
            }
            Icon(Icons.Rounded.ChevronRight, null, tint = StrictorColors.Ink300)
        }
    }
}

@Composable
fun CooldownStepperRow(title: String, subtitle: String, icon: ImageVector, value: Int, divider: Boolean = true, onChange: (Int) -> Unit) {
    Column {
        Row(Modifier.fillMaxWidth().padding(vertical = 11.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(icon, null, tint = StrictorColors.Ink500, modifier = Modifier.size(21.dp))
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text(title, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.sp, color = StrictorColors.Ink)
                Text(subtitle, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 11.5.sp, lineHeight = 15.sp, color = StrictorColors.Ink500)
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(32.dp).clip(RoundedCornerShape(16.dp)).background(StrictorColors.Paper).clickable { onChange((value - 1).coerceAtLeast(0)) }, contentAlignment = Alignment.Center) {
                    Icon(Icons.Rounded.Remove, null, tint = StrictorColors.Ink500, modifier = Modifier.size(17.dp))
                }
                Box(Modifier.padding(horizontal = 6.dp).height(34.dp).widthIn(min = 52.dp).clip(RoundedCornerShape(12.dp)).background(StrictorColors.Paper), contentAlignment = Alignment.Center) {
                    Text("$value ч", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 14.sp, color = StrictorColors.Ink)
                }
                Box(Modifier.size(32.dp).clip(RoundedCornerShape(16.dp)).background(StrictorColors.Paper).clickable { onChange((value + 1).coerceAtMost(720)) }, contentAlignment = Alignment.Center) {
                    Icon(Icons.Rounded.Add, null, tint = StrictorColors.Ink500, modifier = Modifier.size(17.dp))
                }
            }
        }
        if (divider) Box(Modifier.fillMaxWidth().height(1.dp).background(StrictorColors.LineSoft))
    }
}

@Composable
private fun PermissionToggleCard(title: String, subtitle: String, icon: ImageVector, tileBg: Color, tileFg: Color, checked: Boolean, onChange: (Boolean) -> Unit) {
    StrictorCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconTile(icon, tileBg, tileFg, size = 48.dp, corner = 16.dp, iconSize = 26.dp)
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text(title, fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 18.sp, color = StrictorColors.Ink)
                    Text(subtitle, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, color = StrictorColors.Ink500)
                }
                StrictorToggle(checked = checked, onCheckedChange = onChange)
            }
            Spacer(Modifier.height(14.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatusChip(if (checked) "Разрешено" else "Запрещено", if (checked) StrictorColors.GreenSoft else StrictorColors.Paper2, if (checked) StrictorColors.GreenText else StrictorColors.Ink500, height = 28.dp, fontSize = 11.5.sp)
                StatusChip(if (checked) "60 мин/день" else "0 мин/день", StrictorColors.Paper, StrictorColors.Ink500, height = 28.dp, fontSize = 11.5.sp)
            }
        }
    }
}
