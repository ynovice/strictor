package com.strictor.mobile.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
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
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.strictor.mobile.core.*
import com.strictor.mobile.ui.ChatCard
import com.strictor.mobile.ui.ChatCardKind
import com.strictor.mobile.ui.ChatMessage
import com.strictor.mobile.ui.MainViewModel
import com.strictor.mobile.ui.components.*
import com.strictor.mobile.ui.theme.Manrope
import com.strictor.mobile.ui.theme.StrictorColors
import com.strictor.mobile.ui.theme.Unbounded

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ChatScreen(vm: MainViewModel, onOpenPending: () -> Unit, onOpenMode: () -> Unit, onOpenAccess: () -> Unit) {
    val state = vm.state
    val messages = vm.messages
    val busy = vm.chatBusy
    var input by remember { mutableStateOf("") }
    var showCommands by remember { mutableStateOf(false) }
    val listState = rememberLazyListState()
    val now = rememberNow(1000)
    val pending = state.pending

    LaunchedEffect(messages.size, busy) {
        if (messages.isNotEmpty()) runCatching { listState.animateScrollToItem(messages.size + if (busy) 1 else 0) }
    }

    Column(Modifier.fillMaxSize().background(StrictorColors.Paper).imePadding()) {
        // header
        Column(Modifier.fillMaxWidth().background(StrictorColors.Paper).padding(horizontal = 20.dp).statusBarsPadding().padding(top = 10.dp, bottom = 8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Чат со Стражем", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 24.sp, color = StrictorColors.Ink, modifier = Modifier.weight(1f))
                CircleIconButton(Icons.Rounded.Refresh, onClick = { vm.clearChat() })
            }
            Spacer(Modifier.height(8.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (state.runtime.mode == "strict") StatusChip("СТРОГИЙ", StrictorColors.Ink, StrictorColors.Lime, height = 24.dp, fontSize = 10.5.sp)
                else StatusChip("МЯГКИЙ", StrictorColors.AmberSoft, StrictorColors.AmberText, height = 24.dp, fontSize = 10.5.sp)
                Spacer(Modifier.width(10.dp))
                Box(Modifier.size(6.dp).clip(CircleShape).background(if (vm.keyCheck?.ok == true) StrictorColors.Green else StrictorColors.Ink300))
                Spacer(Modifier.width(6.dp))
                val status = when {
                    vm.keyCheckBusy -> "Проверяем DeepSeek…"
                    vm.keyCheck?.ok == true -> "DeepSeek · онлайн"
                    vm.keyCheck?.ok == false -> "DeepSeek · недоступен"
                    else -> "DeepSeek"
                }
                Text(status, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.sp, color = StrictorColors.Ink500)
                Spacer(Modifier.weight(1f))
                if (vm.keyCheck?.ok == false) {
                    Text("Проверить доступы", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.sp, color = StrictorColors.AmberText, modifier = Modifier.clickable { onOpenAccess() })
                }
            }
        }

        LazyColumn(
            state = listState, modifier = Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            if (messages.isEmpty()) {
                item(key = "empty") { ChatEmptyState(onPrompt = { vm.sendChat(it) }, onCommand = { cmd ->
                    when (cmd) {
                        "/pending" -> if (pending != null) onOpenPending() else vm.addSystemNote("Отложенных изменений нет.")
                        "/confirm" -> if (pending != null) onOpenPending() else vm.addSystemNote("Отложенных изменений нет.")
                        "/cancel" -> vm.sendChat("/cancel")
                        else -> onOpenMode()
                    }
                }) }
            }
            items(messages, key = { it.id }) { msg -> ChatMessageItem(msg, onOpenPending = onOpenPending) }
            if (busy) {
                item(key = "typing") {
                    Row(verticalAlignment = Alignment.Top) {
                        Box(Modifier.size(30.dp).clip(RoundedCornerShape(10.dp)).background(StrictorColors.Ink), contentAlignment = Alignment.Center) {
                            Text("S", fontFamily = Unbounded, fontWeight = FontWeight.ExtraBold, fontSize = 12.sp, color = StrictorColors.Lime)
                        }
                        Spacer(Modifier.width(8.dp))
                        Box(Modifier.clip(RoundedCornerShape(22.dp)).background(StrictorColors.White).padding(horizontal = 16.dp, vertical = 12.dp)) {
                            Text("Страж думает…", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.5.sp, color = StrictorColors.Ink500)
                        }
                    }
                }
            }
            item { Spacer(Modifier.height(4.dp)) }
        }

        // input bar
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Row(
                Modifier.weight(1f).height(54.dp).clip(RoundedCornerShape(27.dp)).background(StrictorColors.White)
                    .border(1.dp, StrictorColors.Line, RoundedCornerShape(27.dp)).padding(start = 6.dp, end = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(
                    Modifier.size(36.dp).clip(CircleShape).background(StrictorColors.Paper).clickable { showCommands = true },
                    contentAlignment = Alignment.Center,
                ) { Icon(Icons.Rounded.Bolt, null, tint = StrictorColors.Ink, modifier = Modifier.size(19.dp)) }
                Spacer(Modifier.width(6.dp))
                BasicTextField(
                    value = input, onValueChange = { input = it.take(1500) },
                    modifier = Modifier.weight(1f), maxLines = 4, enabled = !busy,
                    textStyle = androidx.compose.ui.text.TextStyle(fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 14.sp, color = StrictorColors.Ink),
                    cursorBrush = SolidColor(StrictorColors.Ink),
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                    keyboardActions = KeyboardActions(onSend = {
                        if (input.isNotBlank() && !busy) { vm.sendChat(input); input = "" }
                    }),
                    decorationBox = { inner ->
                        if (input.isEmpty()) Text("Опишите изменение…", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.5.sp, color = StrictorColors.Ink400)
                        inner()
                    },
                )
                Box(
                    Modifier.size(40.dp).clip(CircleShape).background(if (busy) StrictorColors.Paper2 else StrictorColors.Lime).clickable(enabled = !busy && input.isNotBlank()) {
                        val text = input
                        input = ""
                        vm.sendChat(text)
                    },
                    contentAlignment = Alignment.Center,
                ) { Icon(Icons.Rounded.ArrowUpward, null, tint = StrictorColors.Ink, modifier = Modifier.size(21.dp)) }
            }
        }
    }

    if (showCommands) {
        ModalBottomSheet(onDismissRequest = { showCommands = false }, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = StrictorColors.White) {
            Column(Modifier.padding(horizontal = 24.dp).padding(bottom = 28.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("Быстрые команды", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 24.sp, color = StrictorColors.Ink)
                        Text("Локально — без обращения к ИИ и без токенов.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.sp, color = StrictorColors.Ink500)
                    }
                    CircleIconButton(Icons.Rounded.Close, onClick = { showCommands = false }, bg = StrictorColors.Paper, border = null, size = 36.dp)
                }
                Spacer(Modifier.height(16.dp))
                CommandRow(Icons.Rounded.HourglassBottom, StrictorColors.AmberSoft, StrictorColors.AmberText, "/pending", "Отложенное изменение", if (pending != null) TimeUtil.formatRemaining(pending.notBeforeTs - now) else null, StrictorColors.AmberText) {
                    showCommands = false
                    if (pending != null) onOpenPending() else vm.addSystemNote("Отложенных изменений нет.")
                }
                Spacer(Modifier.height(8.dp))
                CommandRow(Icons.Rounded.CheckCircle, StrictorColors.GreenSoft, StrictorColors.Green, "/confirm", "Подтвердить цитатой", if (pending == null) "Нет ожидающих" else if (now < pending.notBeforeTs) "После паузы" else "Готово", StrictorColors.Ink400, enabled = pending != null) {
                    showCommands = false
                    onOpenPending()
                }
                Spacer(Modifier.height(8.dp))
                CommandRow(Icons.Rounded.Cancel, StrictorColors.RedSoft, StrictorColors.Red, "/cancel", "Отменить изменение", null, null, enabled = pending != null) {
                    showCommands = false
                    vm.cancelPending()
                }
                Spacer(Modifier.height(8.dp))
                CommandRow(Icons.Rounded.Shield, StrictorColors.LimeSoft, StrictorColors.Ink, "/mode", "Режим и контроль", null, null) {
                    showCommands = false
                    onOpenMode()
                }
                Spacer(Modifier.height(12.dp))
                Text("Работают офлайн и не расходуют токены.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink500)
            }
        }
    }
}

@Composable
private fun CommandRow(icon: androidx.compose.ui.graphics.vector.ImageVector, tileBg: Color, tileFg: Color, cmd: String, desc: String, right: String?, rightColor: Color?, enabled: Boolean = true, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(20.dp)).background(if (enabled) StrictorColors.White else StrictorColors.Paper)
            .border(1.dp, StrictorColors.Line, RoundedCornerShape(20.dp)).clickable(enabled = enabled) { onClick() }.padding(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        IconTile(icon, tileBg, tileFg, size = 40.dp, corner = 13.dp, iconSize = 22.dp)
        Spacer(Modifier.width(10.dp))
        Column(Modifier.weight(1f)) {
            Text(cmd, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.5.sp, color = if (enabled) StrictorColors.Ink else StrictorColors.Ink500)
            Text(desc, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, color = StrictorColors.Ink500)
        }
        if (right != null) Text(right, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 12.sp, color = rightColor ?: StrictorColors.Ink500)
        else if (enabled) Icon(Icons.Rounded.ChevronRight, null, tint = StrictorColors.Ink300)
    }
}

@Composable
private fun ChatEmptyState(onPrompt: (String) -> Unit, onCommand: (String) -> Unit) {
    Column(Modifier.fillMaxWidth()) {
        Row(verticalAlignment = Alignment.Top) {
            Box(Modifier.size(30.dp).clip(RoundedCornerShape(10.dp)).background(StrictorColors.Ink), contentAlignment = Alignment.Center) {
                Text("S", fontFamily = Unbounded, fontWeight = FontWeight.ExtraBold, fontSize = 12.sp, color = StrictorColors.Lime)
            }
            Spacer(Modifier.width(8.dp))
            Box(Modifier.weight(1f).clip(RoundedCornerShape(22.dp)).background(StrictorColors.White).padding(horizontal = 14.dp, vertical = 12.dp)) {
                Text("Привет! Я помогу настроить правила словами. Напишите, что изменить, — проверю последствия и подготовлю изменение.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.5.sp, lineHeight = 19.sp, color = StrictorColors.Ink)
            }
        }
        Spacer(Modifier.height(16.dp))
        Text("ПОПРОБУЙТЕ СПРОСИТЬ", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, letterSpacing = 0.4.sp, color = StrictorColors.Ink400)
        Spacer(Modifier.height(8.dp))
        val prompts = listOf(
            Triple("Разреши игры 2 часа раз в два дня", Icons.Rounded.SportsEsports, Pair(StrictorColors.LimeSoft, StrictorColors.Ink)),
            Triple("Запрети шортсы по утрам", Icons.Rounded.Block, Pair(StrictorColors.RedSoft, StrictorColors.RedText)),
            Triple("Увеличь охлаждение до 48 часов", Icons.Rounded.HourglassTop, Pair(StrictorColors.AmberSoft, StrictorColors.AmberText)),
            Triple("Сделай интервал проверки 0,5 с", Icons.Rounded.Speed, Pair(StrictorColors.LilacSoft, StrictorColors.LilacText)),
        )
        prompts.forEach { (text, icon, colors) ->
            Row(
                Modifier.fillMaxWidth().padding(bottom = 8.dp).clip(RoundedCornerShape(18.dp)).background(StrictorColors.White).clickable { onPrompt(text) }.padding(horizontal = 10.dp, vertical = 9.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconTile(icon, colors.first, colors.second, size = 30.dp, corner = 10.dp, iconSize = 17.dp)
                Spacer(Modifier.width(10.dp))
                Text(text, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 13.5.sp, color = StrictorColors.Ink, modifier = Modifier.weight(1f))
                Icon(Icons.Rounded.ArrowForward, null, tint = StrictorColors.Ink300, modifier = Modifier.size(17.dp))
            }
        }
        Spacer(Modifier.height(10.dp))
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text("ЛОКАЛЬНЫЕ КОМАНДЫ", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, letterSpacing = 0.4.sp, color = StrictorColors.Ink400, modifier = Modifier.weight(1f))
            Text("без токенов", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 11.5.sp, color = StrictorColors.Ink400)
        }
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(7.dp)) {
            StatusChip("/pending", StrictorColors.Paper2, StrictorColors.Ink, height = 31.dp, fontSize = 12.sp, modifier = Modifier.clickable { onCommand("/pending") })
            StatusChip("/confirm", StrictorColors.LimeSoft, StrictorColors.Ink, height = 31.dp, fontSize = 12.sp, modifier = Modifier.clickable { onCommand("/confirm") })
            StatusChip("/cancel", StrictorColors.RedSoft, StrictorColors.RedText, height = 31.dp, fontSize = 12.sp, modifier = Modifier.clickable { onCommand("/cancel") })
            StatusChip("/mode", StrictorColors.Paper2, StrictorColors.Ink, height = 31.dp, fontSize = 12.sp, modifier = Modifier.clickable { onCommand("/mode") })
        }
    }
}

@Composable
private fun ChatMessageItem(msg: ChatMessage, onOpenPending: () -> Unit) {
    if (msg.role == "user") {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            Box(
                Modifier.widthIn(max = 286.dp).clip(RoundedCornerShape(22.dp)).background(StrictorColors.Ink).padding(horizontal = 15.dp, vertical = 11.dp)
            ) {
                Text(msg.text, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 13.5.sp, lineHeight = 19.sp, color = StrictorColors.White)
            }
        }
    } else {
        Row(verticalAlignment = Alignment.Top) {
            Box(Modifier.size(30.dp).clip(RoundedCornerShape(10.dp)).background(StrictorColors.Ink), contentAlignment = Alignment.Center) {
                Text("S", fontFamily = Unbounded, fontWeight = FontWeight.ExtraBold, fontSize = 12.sp, color = StrictorColors.Lime)
            }
            Spacer(Modifier.width(8.dp))
            Column(Modifier.weight(1f)) {
                if (msg.text.isNotBlank()) {
                    Box(
                        Modifier.clip(RoundedCornerShape(22.dp)).background(if (msg.isError) StrictorColors.RedSoft else StrictorColors.White)
                            .padding(horizontal = 14.dp, vertical = 11.dp)
                    ) {
                        Text(msg.text, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.5.sp, lineHeight = 19.sp, color = if (msg.isError) StrictorColors.RedText else StrictorColors.Ink)
                    }
                }
                msg.card?.let { card ->
                    Spacer(Modifier.height(8.dp))
                    ChatCardView(card, onOpenPending)
                }
            }
        }
    }
}

@Composable
private fun ChatCardView(card: ChatCard, onOpenPending: () -> Unit) {
    val shape = RoundedCornerShape(24.dp)
    when (card.kind) {
        ChatCardKind.APPLIED -> {
            Column(Modifier.fillMaxWidth().clip(shape).background(Color(0xFFF1FBF6)).border(1.dp, Color(0xFFC8EBD9), shape).padding(14.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconTile(Icons.Rounded.CheckCircle, StrictorColors.White, StrictorColors.Green, size = 36.dp, corner = 12.dp, iconSize = 21.dp)
                    Spacer(Modifier.width(10.dp))
                    Column {
                        Text("Применено", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 15.sp, color = StrictorColors.Ink)
                        if (card.note.isNotBlank()) Text(card.note, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink500)
                    }
                }
                Spacer(Modifier.height(10.dp))
                card.effects.filter { it.kind != "noop" }.forEach { e ->
                    Row(Modifier.padding(vertical = 3.dp), verticalAlignment = Alignment.Top) {
                        Icon(Icons.Rounded.Check, null, tint = StrictorColors.Green, modifier = Modifier.padding(top = 2.dp).size(15.dp))
                        Spacer(Modifier.width(7.dp))
                        Text(Texts.effectText(e), fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, lineHeight = 17.sp, color = StrictorColors.Ink700)
                    }
                }
                if (card.effects.any { it.kind == "relax" }) {
                    Spacer(Modifier.height(8.dp))
                    InfoNote("В строгом режиме такое изменение ждёт охлаждения и цитаты.", icon = Icons.Rounded.HourglassBottom)
                }
            }
        }
        ChatCardKind.PENDING -> {
            val p = card.pending
            Column(Modifier.fillMaxWidth().clip(shape).background(StrictorColors.White).border(1.dp, StrictorColors.Line, shape).padding(14.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconTile(Icons.Rounded.SportsEsports, StrictorColors.LimeSoft, StrictorColors.Ink, size = 34.dp, corner = 11.dp, iconSize = 19.dp)
                    Spacer(Modifier.width(10.dp))
                    Column(Modifier.weight(1f)) {
                        Text("Отложенное изменение", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.5.sp, color = StrictorColors.Ink)
                        Text(card.summary, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 11.5.sp, color = StrictorColors.Ink400)
                    }
                    StatusChip("Послабление", StrictorColors.AmberSoft, StrictorColors.AmberText, height = 24.dp, fontSize = 10.5.sp)
                }
                Spacer(Modifier.height(10.dp))
                card.effects.filter { it.kind != "noop" }.forEach { e ->
                    Text("• " + Texts.effectText(e), fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, lineHeight = 18.sp, color = StrictorColors.Ink700, modifier = Modifier.padding(vertical = 2.dp))
                }
                if (p != null) {
                    Spacer(Modifier.height(8.dp))
                    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(StrictorColors.AmberSoft).padding(horizontal = 10.dp, vertical = 7.dp), verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Rounded.HourglassBottom, null, tint = StrictorColors.AmberText, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("Охлаждение ${TimeUtil.formatCooldownHours(p.cooldownHours)} · до ${TimeUtil.formatTs(p.notBeforeTs)}", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 11.5.sp, color = StrictorColors.AmberText)
                    }
                }
                Spacer(Modifier.height(10.dp))
                StrictorButton("К подтверждению", onClick = onOpenPending, height = 46.dp, corner = 18.dp, modifier = Modifier.fillMaxWidth())
            }
        }
        ChatCardKind.REJECTED -> {
            Column(Modifier.fillMaxWidth().clip(shape).background(Color(0xFFFFF7F8)).border(1.dp, Color(0xFFF5C9D0), shape).padding(14.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconTile(Icons.Rounded.Block, StrictorColors.RedSoft, StrictorColors.Red, size = 36.dp, corner = 12.dp, iconSize = 21.dp)
                    Spacer(Modifier.width(10.dp))
                    Column {
                        Text(if (card.issues.isNotEmpty()) "Проверка не пройдена" else "Страж отклонил изменение", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 15.sp, color = StrictorColors.RedText)
                        Text("Послабление не создано", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink500)
                    }
                }
                if (card.guardianReason.isNotBlank()) {
                    Spacer(Modifier.height(10.dp))
                    Text(card.guardianReason, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.5.sp, lineHeight = 19.sp, color = StrictorColors.Ink700)
                }
                if (card.issues.isNotEmpty()) {
                    Spacer(Modifier.height(8.dp))
                    card.issues.take(5).forEach { i -> Text("• " + Texts.issueText(i), fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, lineHeight = 18.sp, color = StrictorColors.Ink700, modifier = Modifier.padding(vertical = 2.dp)) }
                }
                if (card.note.isNotBlank()) {
                    Spacer(Modifier.height(8.dp))
                    Text(card.note, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.sp, color = StrictorColors.Ink500)
                }
            }
        }
    }
}
