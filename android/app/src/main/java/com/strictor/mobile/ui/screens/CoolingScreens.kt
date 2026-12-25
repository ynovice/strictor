package com.strictor.mobile.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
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
import kotlin.math.max

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PendingChangeScreen(vm: MainViewModel, onBack: () -> Unit, onOpenConfirm: () -> Unit) {
    val state = vm.state
    val pending = state.pending
    val now = rememberNow(1000)
    var showCancelSheet by remember { mutableStateOf(false) }

    if (pending == null) {
        Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().padding(horizontal = 20.dp)) {
            ScreenHeader("Отложенное изменение", onBack = onBack, fontSize = 23.sp)
            Spacer(Modifier.height(30.dp))
            CenteredNote("Отложенных изменений нет.")
        }
        return
    }

    val remaining = max(0.0, pending.notBeforeTs - now)
    val ready = remaining <= 0.0
    val visibleEffects = pending.effects.filter { it.kind != "noop" }

    Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().navigationBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
        ScreenHeader("Отложенное изменение", onBack = onBack, fontSize = 23.sp)
        Spacer(Modifier.height(6.dp))
        DarkHero(Modifier.fillMaxWidth().height(190.dp)) {
            Column(Modifier.padding(20.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("ОЖИДАНИЕ ОХЛАЖДЕНИЯ ${TimeUtil.formatCooldownHours(pending.cooldownHours).uppercase()}", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 10.5.sp, letterSpacing = 0.4.sp, color = Color(0xFFA9B5A2), modifier = Modifier.weight(1f))
                    Icon(Icons.Rounded.HourglassBottom, null, tint = StrictorColors.Lime, modifier = Modifier.size(20.dp))
                }
                Spacer(Modifier.height(10.dp))
                Text(
                    if (ready) "00:00:00" else TimeUtil.formatRemaining(remaining),
                    fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 38.sp, lineHeight = 42.sp,
                    color = if (ready) StrictorColors.Lime else StrictorColors.White,
                )
                Spacer(Modifier.height(4.dp))
                Text(if (ready) "Охлаждение завершено — можно подтвердить цитатой" else "До возможности подтвердить: ${TimeUtil.formatTs(pending.notBeforeTs)}", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, color = if (ready) StrictorColors.Lime else Color(0xFFC9D4C1))
                Spacer(Modifier.height(10.dp))
                StrictorProgress(
                    progress = if (pending.notBeforeTs > pending.createdTs) (1f - (remaining / (pending.notBeforeTs - pending.createdTs)).toFloat()).coerceIn(0f, 1f) else 1f,
                    modifier = Modifier.fillMaxWidth(), color = StrictorColors.Lime, track = Color(0xFF2A3524), height = 7.dp,
                )
            }
        }
        Spacer(Modifier.height(14.dp))
        StrictorCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(18.dp)) {
                Text("ЧТО ИЗМЕНИТСЯ", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 10.5.sp, letterSpacing = 0.4.sp, color = StrictorColors.Ink400)
                Spacer(Modifier.height(6.dp))
                Text(pending.summary.ifBlank { "Изменение правил" }, fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 19.sp, lineHeight = 24.sp, color = StrictorColors.Ink)
                if (pending.guardianNote.isNotBlank()) {
                    Spacer(Modifier.height(8.dp))
                    Row(verticalAlignment = Alignment.Top) {
                        Icon(Icons.Rounded.VerifiedUser, null, tint = StrictorColors.Green, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(7.dp))
                        Text("Страж одобрил: ${pending.guardianNote}", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, lineHeight = 17.sp, color = StrictorColors.Ink500)
                    }
                }
            }
        }
        Spacer(Modifier.height(12.dp))
        StrictorCard(Modifier.fillMaxWidth(), corner = 24.dp, elevation = 1.dp) {
            Column(Modifier.padding(vertical = 4.dp)) {
                visibleEffects.forEachIndexed { i, effect ->
                    val isRelax = effect.kind == "relax"
                    val isTighten = effect.kind == "tighten"
                    Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 12.dp), verticalAlignment = Alignment.Top) {
                        IconTile(
                            if (isRelax) Icons.Rounded.TrendingUp else if (isTighten) Icons.Rounded.TrendingDown else Icons.Rounded.Tune,
                            if (isRelax) StrictorColors.AmberSoft else if (isTighten) StrictorColors.GreenSoft else StrictorColors.Paper2,
                            if (isRelax) StrictorColors.AmberText else if (isTighten) StrictorColors.GreenText else StrictorColors.Ink500,
                            size = 34.dp, corner = 11.dp, iconSize = 18.dp,
                        )
                        Spacer(Modifier.width(11.dp))
                        Column(Modifier.weight(1f)) {
                            Text(Texts.kindLabel(effect.kind).uppercase(), fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 10.sp, letterSpacing = 0.3.sp, color = if (isRelax) StrictorColors.AmberText else if (isTighten) StrictorColors.GreenText else StrictorColors.Ink400)
                            Spacer(Modifier.height(2.dp))
                            Text(Texts.effectText(effect), fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 13.5.sp, lineHeight = 18.sp, color = StrictorColors.Ink)
                        }
                    }
                    if (i < visibleEffects.size - 1) Box(Modifier.fillMaxWidth().padding(start = 59.dp).height(1.dp).background(StrictorColors.LineSoft))
                }
            }
        }
        Spacer(Modifier.height(12.dp))
        InfoNote(
            "После охлаждения нужно ввести цитату стоиков (попыток: ${state.config.confirmation.maxAttempts}). Изменение не применится само — только по вашему подтверждению.",
            icon = Icons.Rounded.Info, bg = StrictorColors.Paper2, fg = StrictorColors.Ink500,
        )
        Spacer(Modifier.height(18.dp))
        StrictorButton(
            if (ready) "Подтвердить цитатой" else "Ждём ${TimeUtil.formatRemaining(remaining).take(5)}",
            onClick = onOpenConfirm, enabled = ready, icon = Icons.Rounded.Key, modifier = Modifier.fillMaxWidth(), height = 56.dp,
        )
        Spacer(Modifier.height(10.dp))
        StrictorButton("Отменить изменение", onClick = { showCancelSheet = true }, variant = ButtonVariant.DangerSoft, icon = Icons.Rounded.Close, centered = true, height = 48.dp, modifier = Modifier.fillMaxWidth())
        Spacer(Modifier.height(24.dp))
    }

    if (showCancelSheet) {
        ModalBottomSheet(onDismissRequest = { showCancelSheet = false }, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = StrictorColors.White) {
            Column(Modifier.padding(horizontal = 24.dp).padding(bottom = 28.dp)) {
                Text("Отменить отложенное изменение?", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 22.sp, lineHeight = 27.sp, color = StrictorColors.Ink)
                Spacer(Modifier.height(8.dp))
                Text("«${pending.summary}» будет удалено из ожидания. Действующие правила не изменятся.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.5.sp, lineHeight = 19.sp, color = StrictorColors.Ink500)
                Spacer(Modifier.height(18.dp))
                StrictorButton("Отменить изменение", onClick = {
                    showCancelSheet = false
                    vm.cancelPending()
                    onBack()
                }, variant = ButtonVariant.Danger, icon = Icons.Rounded.Close, centered = true, height = 52.dp, modifier = Modifier.fillMaxWidth())
                Spacer(Modifier.height(10.dp))
                StrictorButton("Оставить в ожидании", onClick = { showCancelSheet = false }, variant = ButtonVariant.Secondary, icon = null, centered = true, height = 48.dp, modifier = Modifier.fillMaxWidth())
            }
        }
    }
}

// =========================================================================== CONFIRM QUOTE
@Composable
fun ConfirmQuoteScreen(vm: MainViewModel, onBack: () -> Unit, onDone: () -> Unit) {
    val state = vm.state
    val pending = state.pending
    val cfg = state.config.confirmation
    val quote = remember(pending?.id, cfg.quoteMinChars, cfg.quoteMaxChars) { Quotes.pick(cfg.quoteMinChars, cfg.quoteMaxChars) }
    var typed by remember { mutableStateOf("") }
    var attemptsLeft by remember(pending?.id) { mutableIntStateOf(cfg.maxAttempts) }
    var error by remember { mutableStateOf<String?>(null) }
    var applied by remember { mutableStateOf(false) }
    var appliedMessage by remember { mutableStateOf("") }

    if (pending == null && !applied) {
        Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().padding(horizontal = 20.dp)) {
            ScreenHeader("Подтверждение", onBack = onBack, fontSize = 23.sp)
            Spacer(Modifier.height(30.dp))
            CenteredNote("Отложенных изменений нет.")
        }
        return
    }

    val exhausted = attemptsLeft <= 0

    Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().navigationBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
        ScreenHeader("Подтверждение", onBack = if (applied) onDone else onBack, fontSize = 23.sp)
        Spacer(Modifier.height(6.dp))
        if (applied) {
            LimeHero(Modifier.fillMaxWidth().height(210.dp)) {
                Column(Modifier.padding(20.dp)) {
                    Box(Modifier.size(52.dp).clip(RoundedCornerShape(18.dp)).background(StrictorColors.Ink), contentAlignment = Alignment.Center) {
                        Icon(Icons.Rounded.Check, null, tint = StrictorColors.Lime, modifier = Modifier.size(30.dp))
                    }
                    Spacer(Modifier.height(14.dp))
                    Text("Изменение применено", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 26.sp, color = StrictorColors.Ink)
                    Spacer(Modifier.height(6.dp))
                    Text(appliedMessage.ifBlank { pending?.summary ?: "" }, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 14.sp, lineHeight = 19.sp, color = Color(0xFF27301B))
                }
            }
            Spacer(Modifier.height(12.dp))
            (pending?.effects?.filter { it.kind != "noop" } ?: emptyList()).forEach { effect ->
                StrictorCard(Modifier.fillMaxWidth().padding(bottom = 8.dp), corner = 22.dp, elevation = 1.dp) {
                    Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                        IconTile(Icons.Rounded.Check, StrictorColors.GreenSoft, StrictorColors.GreenText, size = 36.dp, corner = 12.dp, iconSize = 19.dp)
                        Spacer(Modifier.width(10.dp))
                        Text(Texts.effectText(effect), fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 13.5.sp, lineHeight = 18.sp, color = StrictorColors.Ink)
                    }
                }
            }
            Spacer(Modifier.height(14.dp))
            StrictorButton("Готово", onClick = onDone, modifier = Modifier.fillMaxWidth(), height = 54.dp)
            Spacer(Modifier.height(24.dp))
            return@Column
        }

        Text("Момент ясности", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 28.sp, color = StrictorColors.Ink)
        Spacer(Modifier.height(4.dp))
        Text("Чтобы применить «${pending?.summary ?: "изменение"}», перепечатайте цитату без ошибок в словах.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.5.sp, lineHeight = 19.sp, color = StrictorColors.Ink500)
        Spacer(Modifier.height(12.dp))
        QuoteCard(quote = quote, statueRes = com.strictor.mobile.R.drawable.statue_augustus, kicker = "ЦИТАТА ДЛЯ ПОДТВЕРЖДЕНИЯ")
        Spacer(Modifier.height(12.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            StatusChip("Попыток: $attemptsLeft из ${cfg.maxAttempts}", if (attemptsLeft <= 1) StrictorColors.RedSoft else StrictorColors.Paper2, if (attemptsLeft <= 1) StrictorColors.RedText else StrictorColors.Ink500, height = 28.dp)
            Spacer(Modifier.weight(1f))
            Text("${quote.text.length} символов", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 11.5.sp, color = StrictorColors.Ink400)
        }
        Spacer(Modifier.height(10.dp))
        OutlinedTextField(
            value = typed, onValueChange = { if (!exhausted) { typed = it.take(400); error = null } },
            enabled = !exhausted, modifier = Modifier.fillMaxWidth(), minLines = 3, maxLines = 5,
            placeholder = { Text("Введите цитату…", fontFamily = Manrope, fontSize = 14.sp, color = StrictorColors.Ink400) },
            shape = RoundedCornerShape(20.dp),
            colors = OutlinedTextFieldDefaults.colors(
                focusedBorderColor = StrictorColors.Ink, unfocusedBorderColor = StrictorColors.Line,
                focusedContainerColor = StrictorColors.White, unfocusedContainerColor = StrictorColors.White,
                disabledContainerColor = StrictorColors.Paper2, disabledBorderColor = StrictorColors.Line,
                focusedTextColor = StrictorColors.Ink, unfocusedTextColor = StrictorColors.Ink,
            ),
        )
        Spacer(Modifier.height(6.dp))
        Text("Регистр, знаки препинания и разница «е/ё» не важны.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 11.5.sp, color = StrictorColors.Ink400)
        if (error != null) {
            Spacer(Modifier.height(10.dp))
            InfoNote(error!!, icon = Icons.Rounded.Error, bg = StrictorColors.RedSoft, fg = StrictorColors.RedText)
        }
        Spacer(Modifier.height(16.dp))
        StrictorButton(
            if (exhausted) "Попытки исчерпаны" else "Подтвердить",
            onClick = {
                val p = pending ?: return@StrictorButton
                when {
                    Quotes.matches(typed, quote) -> {
                        val res = vm.confirmPending()
                        if (res.ok) {
                            applied = true
                            appliedMessage = res.message
                            vm.actionMessage = res.message
                        } else {
                            error = res.message.ifBlank { "Не удалось применить изменение" }
                            if (res.outcome == "cooldown") {
                                error = "Пауза ещё не закончилась. Вернитесь на экран ожидания."
                            }
                        }
                    }
                    Quotes.normalize(typed).isEmpty() -> error = "Введите цитату — пустое поле не принимается."
                    else -> {
                        attemptsLeft -= 1
                        error = if (attemptsLeft <= 0) "Попытки исчерпаны. Изменение остаётся отложенным — вернитесь на экран ожидания." else "Цитата не совпадает. Проверьте текст и попробуйте ещё раз."
                    }
                }
            },
            enabled = !exhausted && typed.isNotBlank(), icon = Icons.Rounded.Check, centered = true,
            modifier = Modifier.fillMaxWidth(), height = 54.dp,
        )
        Spacer(Modifier.height(10.dp))
        StrictorButton("Вернуться к ожиданию", onClick = onBack, variant = ButtonVariant.Secondary, icon = Icons.Rounded.ArrowBack, centered = true, height = 48.dp, modifier = Modifier.fillMaxWidth())
        Spacer(Modifier.height(10.dp))
        StrictorButton("Отменить изменение", onClick = {
            vm.cancelPending()
            onDone()
        }, variant = ButtonVariant.DangerSoft, icon = Icons.Rounded.Close, centered = true, height = 48.dp, modifier = Modifier.fillMaxWidth())
        Spacer(Modifier.height(24.dp))
    }
}
