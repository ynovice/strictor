package com.strictor.mobile.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Category
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.Info
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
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
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

@Composable
fun CategoriesScreen(vm: MainViewModel, onBack: () -> Unit, onOpenPending: () -> Unit) {
    val state = vm.state
    val policy = state.policy
    var name by remember { mutableStateOf("") }
    var kind by remember { mutableStateOf(Categories.KIND_LEISURE) }

    fun apply(op: kotlinx.serialization.json.JsonObject) {
        val res = vm.applyOps(listOf(op))
        if (res.outcome == "pending") onOpenPending()
        if (res.message.isNotBlank()) vm.actionMessage = res.message
    }

    val trimmed = name.trim().replace(Regex("\\s+"), " ")
    val duplicate = policy.categories.any { it.name.trim().lowercase() == trimmed.lowercase() }
    val canAdd = trimmed.isNotEmpty() && trimmed.length <= Categories.MAX_NAME_LENGTH && !duplicate &&
        policy.categories.size < Categories.MAX_CATEGORIES

    Column(
        Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().navigationBarsPadding()
            .verticalScroll(rememberScrollState()).padding(horizontal = 20.dp),
    ) {
        ScreenHeader("Категории", onBack = onBack, fontSize = 23.sp)
        Spacer(Modifier.height(6.dp))
        LimeHero(Modifier.fillMaxWidth().height(118.dp)) {
            Column(Modifier.padding(20.dp)) {
                Text("Категории классификатора", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 21.sp, color = StrictorColors.Ink)
                Spacer(Modifier.height(4.dp))
                Text(
                    "Нейросеть выбирает только из этого списка. «Нейтральное» удалить нельзя.",
                    fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, lineHeight = 17.sp, color = Color(0xFF27301B),
                )
            }
        }
        Spacer(Modifier.height(12.dp))
        InfoNote(
            "Контролируемые категории блокируются без разрешения и в защищённые часы. Всегда разрешённые не ограничиваются. Удаление категории убирает её разрешение и запреты.",
            icon = Icons.Rounded.Info, bg = StrictorColors.Paper2, fg = StrictorColors.Ink500,
        )
        Spacer(Modifier.height(14.dp))
        SectionLabel("Все категории", action = policy.categories.size.toString())
        StrictorCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(vertical = 4.dp)) {
                policy.categories.forEachIndexed { idx, c ->
                    val leisure = c.kind == Categories.KIND_LEISURE
                    Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 11.dp), verticalAlignment = Alignment.CenterVertically) {
                        IconTile(
                            if (c.id == "neutral") Icons.Rounded.Category else categoryIcon(c.id),
                            if (leisure) StrictorColors.LimeSoft else StrictorColors.Paper2,
                            if (leisure) StrictorColors.Ink else StrictorColors.Ink500,
                            size = 40.dp, corner = 13.dp, iconSize = 21.dp,
                        )
                        Spacer(Modifier.width(11.dp))
                        Column(Modifier.weight(1f)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(c.name, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.5.sp, color = StrictorColors.Ink)
                                if (c.id == Categories.FIXED_ID) {
                                    Spacer(Modifier.width(6.dp))
                                    StatusChip("НЕ УДАЛЯЕТСЯ", StrictorColors.Paper2, StrictorColors.Ink400, height = 20.dp, fontSize = 9.sp)
                                }
                            }
                            Text(
                                (if (leisure) "Контролируемая" else "Всегда разрешена") + " · ${c.id}",
                                fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 11.5.sp, color = StrictorColors.Ink500,
                            )
                        }
                        if (c.id == Categories.FIXED_ID) {
                            Icon(Icons.Rounded.Lock, null, tint = StrictorColors.Ink300, modifier = Modifier.size(20.dp))
                        } else {
                            CircleIconButton(Icons.Rounded.Delete, onClick = {
                                apply(buildJsonObject { put("op", "remove_category"); put("id", c.id) })
                            }, size = 36.dp, border = null, fg = StrictorColors.Ink400)
                        }
                    }
                    if (idx < policy.categories.size - 1) {
                        Box(Modifier.fillMaxWidth().padding(start = 64.dp, end = 14.dp).height(1.dp).background(StrictorColors.LineSoft))
                    }
                }
            }
        }
        Spacer(Modifier.height(16.dp))
        SectionLabel("Новая категория")
        StrictorCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp)) {
                OutlinedTextField(
                    name, { if (it.length <= Categories.MAX_NAME_LENGTH) name = it }, singleLine = true,
                    placeholder = { Text("Например, Спорт", fontFamily = Manrope, fontSize = 13.sp, color = StrictorColors.Ink400) },
                    shape = RoundedCornerShape(16.dp), modifier = Modifier.fillMaxWidth(),
                    colors = OutlinedTextFieldDefaults.colors(
                        focusedBorderColor = StrictorColors.Ink, unfocusedBorderColor = StrictorColors.Line,
                        focusedContainerColor = StrictorColors.White, unfocusedContainerColor = StrictorColors.White,
                    ),
                )
                Spacer(Modifier.height(10.dp))
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    KindChoiceChip("Контролируемая", kind == Categories.KIND_LEISURE, { kind = Categories.KIND_LEISURE }, Modifier.weight(1f))
                    KindChoiceChip("Всегда разрешена", kind == Categories.KIND_ALLOWED, { kind = Categories.KIND_ALLOWED }, Modifier.weight(1f))
                }
                Spacer(Modifier.height(8.dp))
                Text(
                    if (kind == Categories.KIND_LEISURE) "Блокируется без разрешения и в защищённые часы; для неё можно настроить разрешение и запреты."
                    else "Не блокируется и не требует разрешения; ИИ сможет выбирать её как безопасную.",
                    fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 11.5.sp, lineHeight = 15.sp, color = StrictorColors.Ink500,
                )
                if (duplicate && trimmed.isNotEmpty()) {
                    Spacer(Modifier.height(6.dp))
                    Text("Категория с таким названием уже существует.", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 11.5.sp, color = StrictorColors.RedText)
                }
                Spacer(Modifier.height(12.dp))
                StrictorButton("Добавить категорию", onClick = {
                    apply(buildJsonObject { put("op", "add_category"); put("name", trimmed); put("kind", kind) })
                    name = ""
                }, enabled = canAdd, height = 50.dp, modifier = Modifier.fillMaxWidth())
            }
        }
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
private fun KindChoiceChip(text: String, selected: Boolean, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(14.dp)
    Box(
        modifier.clip(shape)
            .background(if (selected) StrictorColors.Ink else StrictorColors.Paper)
            .border(1.dp, if (selected) StrictorColors.Ink else StrictorColors.Line, shape)
            .clickable { onClick() }.padding(vertical = 11.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 12.5.sp,
            color = if (selected) StrictorColors.White else StrictorColors.Ink700,
        )
    }
}
