package com.strictor.mobile.ui.screens

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.background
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
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.strictor.mobile.BuildConfig
import com.strictor.mobile.core.*
import com.strictor.mobile.monitor.Access
import com.strictor.mobile.monitor.AccessStatus
import com.strictor.mobile.ui.MainViewModel
import com.strictor.mobile.ui.components.*
import com.strictor.mobile.ui.theme.Manrope
import com.strictor.mobile.ui.theme.StrictorColors
import com.strictor.mobile.ui.theme.Unbounded
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.*
import java.util.Locale

private fun Context.findActivity(): Activity? {
    var c: Context? = this
    while (c is ContextWrapper) {
        if (c is Activity) return c
        c = c.baseContext
    }
    return null
}

// =========================================================================== MODE & CONTROL
@Composable
fun ModeScreen(vm: MainViewModel, onBack: () -> Unit, onOpenPending: () -> Unit) {
    val state = vm.state
    val enabled = state.runtime.enabled
    val strict = state.runtime.mode == "strict"
    var pendingResult by remember { mutableStateOf<ActionResult?>(null) }

    fun handle(res: ActionResult) {
        if (res.outcome == "pending") onOpenPending() else pendingResult = res
    }

    Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().navigationBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
        ScreenHeader("Режим и контроль", onBack = onBack, fontSize = 23.sp)
        Spacer(Modifier.height(6.dp))

        when {
            !enabled -> StrictorCard(Modifier.fillMaxWidth().height(150.dp), corner = 30.dp) {
                Column(Modifier.padding(20.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        StatusChip("Контроль выключен", StrictorColors.RedSoft, StrictorColors.RedText, dotColor = StrictorColors.Red)
                        Spacer(Modifier.weight(1f))
                        Icon(Icons.Rounded.PowerSettingsNew, null, tint = StrictorColors.Ink300)
                    }
                    Spacer(Modifier.height(10.dp))
                    Text("Страж отдыхает", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 25.sp, color = StrictorColors.Ink)
                    Text("Мониторинг остановлен. Правила и лимиты сохранены.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.sp, color = StrictorColors.Ink500)
                }
            }
            strict -> DarkHero(Modifier.fillMaxWidth().height(150.dp)) {
                Column(Modifier.padding(20.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        StatusChip("Контроль включён", Color(0xFF1E2718), StrictorColors.Lime, dotColor = StrictorColors.Lime)
                        Spacer(Modifier.weight(1f))
                        StatusChip("СТРОГИЙ", StrictorColors.Lime, StrictorColors.Ink)
                    }
                    Spacer(Modifier.height(10.dp))
                    Text("Строгий режим", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 25.sp, color = StrictorColors.White)
                    Text("Послабления — через Стража, охлаждение и подтверждение.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.sp, color = Color(0xFFC9D4C1))
                }
            }
            else -> LimeHero(Modifier.fillMaxWidth().height(150.dp)) {
                Column(Modifier.padding(20.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        StatusChip("Контроль включён", StrictorColors.White.copy(alpha = 0.72f), StrictorColors.Ink, dotColor = StrictorColors.Ink)
                        Spacer(Modifier.weight(1f))
                        StatusChip("МЯГКИЙ", StrictorColors.Ink, StrictorColors.Lime)
                    }
                    Spacer(Modifier.height(10.dp))
                    Text("Мягкий режим", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 25.sp, color = StrictorColors.Ink)
                    Text("Изменения правил применяются сразу, без паузы и подтверждения.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.sp, color = Color(0xFF27301B))
                }
            }
        }
        Spacer(Modifier.height(14.dp))
        SectionLabel("Режимы")
        ModeInfoCard(
            title = "Мягкий режим", icon = Icons.Rounded.Bolt,
            points = listOf("Изменения из чата и экранов применяются сразу", "Охлаждение и подтверждение не требуются", "Можно свободно настроить правила"),
            active = enabled && !strict, dark = false,
        )
        Spacer(Modifier.height(10.dp))
        ModeInfoCard(
            title = "Строгий режим", icon = Icons.Rounded.Shield,
            points = listOf("Послабления проверяет Страж и откладывает на охлаждение", "Применение — только после подтверждения", "Ужесточения применяются сразу"),
            active = enabled && strict, dark = true,
        )
        Spacer(Modifier.height(16.dp))
        if (state.pending != null) {
            InfoNote("Есть отложенное изменение: «${state.pending.summary}». Сначала завершите или отмените его.", icon = Icons.Rounded.HourglassBottom)
            Spacer(Modifier.height(10.dp))
            StrictorButton("Открыть отложенное изменение", onClick = onOpenPending, variant = ButtonVariant.Secondary, icon = Icons.Rounded.HourglassBottom, centered = true, height = 48.dp, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(10.dp))
        }
        if (enabled && strict) {
            StrictorButton("Вернуться в мягкий режим", onClick = { handle(vm.setMode("demo")) }, icon = Icons.Rounded.LockOpen, centered = true, height = 52.dp, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(10.dp))
            StrictorButton("Выключить контроль", onClick = { handle(vm.controlOff()) }, variant = ButtonVariant.DangerSoft, icon = Icons.Rounded.PowerSettingsNew, centered = true, height = 48.dp, enabled = state.pending == null, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(10.dp))
            InfoNote("Послабление ждёт ${state.config.cooldowns.hours} ч и подтверждения.", icon = Icons.Rounded.Info)
        } else if (enabled && !strict) {
            StrictorButton("Включить строгий режим", onClick = { handle(vm.setMode("strict")) }, variant = ButtonVariant.Primary, icon = Icons.Rounded.Shield, centered = true, height = 54.dp, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(10.dp))
            StrictorButton("Выключить контроль", onClick = { handle(vm.controlOff()) }, variant = ButtonVariant.DangerSoft, icon = Icons.Rounded.PowerSettingsNew, centered = true, height = 46.dp, enabled = state.pending == null, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(10.dp))
            InfoNote("Переход в строгий режим — ужесточение: применяется сразу, без паузы. В мягком режиме контроль можно выключить сразу.", icon = Icons.Rounded.Info, bg = StrictorColors.Paper2, fg = StrictorColors.Ink500)
        } else {
            StrictorButton("Включить контроль", onClick = { handle(vm.controlOn()) }, variant = ButtonVariant.Lime, icon = Icons.Rounded.PowerSettingsNew, centered = true, height = 54.dp, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(10.dp))
            InfoNote("Включение всегда возвращает мягкий режим с прежними правилами и лимитами.", icon = Icons.Rounded.Info, bg = StrictorColors.Paper2, fg = StrictorColors.Ink500)
        }
        if (pendingResult != null && pendingResult!!.message.isNotBlank()) {
            Spacer(Modifier.height(12.dp))
            InfoNote(pendingResult!!.message, icon = if (pendingResult!!.ok) Icons.Rounded.CheckCircle else Icons.Rounded.Error, bg = if (pendingResult!!.ok) StrictorColors.GreenSoft else StrictorColors.RedSoft, fg = if (pendingResult!!.ok) StrictorColors.GreenText else StrictorColors.RedText)
        }
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
private fun ModeInfoCard(title: String, icon: ImageVector, points: List<String>, active: Boolean, dark: Boolean) {
    StrictorCard(
        Modifier.fillMaxWidth(), corner = 26.dp, elevation = if (active) 2.dp else 1.dp,
        background = if (dark) StrictorColors.Ink else StrictorColors.White,
        border = if (active && !dark) StrictorColors.Ink else null,
    ) {
        Column(Modifier.padding(18.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconTile(icon, if (dark) Color(0xFF1E2718) else StrictorColors.LimeSoft, if (dark) StrictorColors.Lime else StrictorColors.Ink, size = 40.dp, iconSize = 21.dp)
                Spacer(Modifier.width(11.dp))
                Text(title, fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 17.sp, color = if (dark) StrictorColors.White else StrictorColors.Ink, modifier = Modifier.weight(1f))
                if (active) StatusChip("АКТИВЕН", if (dark) StrictorColors.Lime else StrictorColors.Lime, StrictorColors.Ink, height = 24.dp, fontSize = 10.sp)
            }
            Spacer(Modifier.height(10.dp))
            points.forEach { p ->
                Row(Modifier.padding(bottom = 5.dp), verticalAlignment = Alignment.Top) {
                    Icon(Icons.Rounded.Check, null, tint = if (dark) StrictorColors.Lime else StrictorColors.Ink500, modifier = Modifier.padding(top = 2.dp).size(14.dp))
                    Spacer(Modifier.width(7.dp))
                    Text(p, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, lineHeight = 17.sp, color = if (dark) Color(0xFFD5DED0) else StrictorColors.Ink700)
                }
            }
        }
    }
}

// =========================================================================== MORE HUB
@Composable
fun MoreScreen(
    vm: MainViewModel,
    onOpenMode: () -> Unit,
    onOpenAccess: () -> Unit,
    onOpenDiagnostics: () -> Unit,
    onOpenApiKey: () -> Unit,
    onOpenConfig: () -> Unit,
    onOpenTrusted: () -> Unit,
    onOpenCooldowns: () -> Unit,
    onOpenCategories: () -> Unit,
    onOpenHours: () -> Unit,
    onOpenPending: () -> Unit,
    onOpenAbout: () -> Unit,
) {
    val state = vm.state
    val key = vm.keyCheck
    val access = vm.access
    val now = rememberNow(5000)
    val events = remember(state, now.toLong() / 5) { vm.usage.recentEvents(limit = 40) }
    Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
        Spacer(Modifier.height(10.dp))
        Text("Ещё", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 28.sp, color = StrictorColors.Ink)
        Spacer(Modifier.height(12.dp))
        StrictorCard(Modifier.fillMaxWidth(), corner = 28.dp) {
            Row(Modifier.padding(18.dp), verticalAlignment = Alignment.CenterVertically) {
                LogoMark(size = 52.dp, radius = 17.dp, fontSize = 24.sp)
                Spacer(Modifier.width(14.dp))
                Column(Modifier.weight(1f)) {
                    Text("STRICTOR", fontFamily = Unbounded, fontWeight = FontWeight.ExtraBold, fontSize = 17.sp, color = StrictorColors.Ink)
                    Text("Версия ${BuildConfig.VERSION_NAME} · ${Texts.describeMode(state.runtime)}", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, color = StrictorColors.Ink500)
                }
                if (state.runtime.enabled) StatusChip("ON", StrictorColors.Lime, StrictorColors.Ink, height = 26.dp) else StatusChip("OFF", StrictorColors.RedSoft, StrictorColors.RedText, height = 26.dp)
            }
        }

        if (state.pending != null) {
            Spacer(Modifier.height(12.dp))
            StrictorCard(Modifier.fillMaxWidth().clickable { onOpenPending() }, corner = 24.dp, background = StrictorColors.AmberSoft, elevation = 0.dp, border = Color(0xFFF3DCA8)) {
                Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                    IconTile(Icons.Rounded.HourglassBottom, StrictorColors.White, StrictorColors.AmberText, size = 38.dp, corner = 12.dp, iconSize = 21.dp)
                    Spacer(Modifier.width(10.dp))
                    Column(Modifier.weight(1f)) {
                        Text("Отложенное изменение", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 13.5.sp, color = StrictorColors.Ink)
                        Text(state.pending.summary, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink700, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                    Icon(Icons.Rounded.ChevronRight, null, tint = StrictorColors.Ink500)
                }
            }
        }

        SectionLabel("Управление")
        StrictorCard(Modifier.fillMaxWidth(), corner = 26.dp) {
            Column(Modifier.padding(vertical = 4.dp)) {
                MoreRow(Icons.Rounded.Tune, StrictorColors.LimeSoft, StrictorColors.Ink, "Режим и контроль", Texts.describeMode(state.runtime), onClick = onOpenMode)
                DividerLine()
                MoreRow(
                    Icons.Rounded.PhoneAndroid,
                    if (access.accessibility && access.overlay) StrictorColors.LimeSoft else StrictorColors.AmberSoft,
                    StrictorColors.Ink,
                    "Доступы Android",
                    when {
                        !(access.accessibility && access.overlay) -> "Нужно настроить доступы"
                        !access.notificationListener -> "Экран и оверлей разрешены · фоновое медиа не учитывается"
                        else -> "Экран, оверлей и учёт медиа разрешены"
                    },
                    onClick = onOpenAccess,
                    badge = if (access.accessibility && access.overlay) null else "!",
                )
                DividerLine()
                MoreRow(Icons.Rounded.MonitorHeart, StrictorColors.Paper2, StrictorColors.Ink500, "Диагностика", if (vm.graph.serviceRunning.collectAsState().value) "Мониторинг работает" else "Мониторинг остановлен", onClick = onOpenDiagnostics)
            }
        }

        SectionLabel("Подключение и правила")
        StrictorCard(Modifier.fillMaxWidth(), corner = 26.dp) {
            Column(Modifier.padding(vertical = 4.dp)) {
                MoreRow(Icons.Rounded.VpnKey, StrictorColors.LilacSoft, StrictorColors.LilacText, "API-ключ и баланс", when {
                    key == null -> "Проверка…"
                    key.ok -> "DeepSeek доступен · ${key.balance} ${key.currency}".trim()
                    else -> key.error ?: "Ключ не прошёл проверку"
                }, onClick = onOpenApiKey, badge = if (key?.ok == false) "!" else null)
                DividerLine()
                MoreRow(Icons.Rounded.Settings, StrictorColors.Paper2, StrictorColors.Ink500, "Параметры", "Тайминги и поведение", onClick = onOpenConfig)
                DividerLine()
                MoreRow(Icons.Rounded.Category, StrictorColors.Paper2, StrictorColors.Ink500, "Категории", "${state.policy.categories.size} · ИИ выбирает только из них", onClick = onOpenCategories)
                DividerLine()
                MoreRow(Icons.Rounded.VerifiedUser, StrictorColors.Paper2, StrictorColors.Ink500, "Доверенные приложения", "${state.config.monitor.trustedPackages.count { !isIgnoredTrustedPackage(it) }} пакетов", onClick = onOpenTrusted)
                DividerLine()
                MoreRow(Icons.Rounded.HourglassBottom, StrictorColors.Paper2, StrictorColors.Ink500, "Охлаждение", "${state.config.cooldowns.hours} ч", onClick = onOpenCooldowns)
                DividerLine()
                MoreRow(Icons.Rounded.Schedule, StrictorColors.Paper2, StrictorColors.Ink500, "Защищённые часы", TimeUtil.formatSchedule(state.policy.protectedHours), onClick = onOpenHours)
            }
        }

        SectionLabel("Журнал событий", action = "${events.size}")
        if (events.isEmpty()) {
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
                    events.forEachIndexed { i, ev ->
                        EventRow(ev, state.policy, vm::appLabel)
                        if (i < events.size - 1) Box(Modifier.fillMaxWidth().padding(start = 60.dp).height(1.dp).background(StrictorColors.LineSoft))
                    }
                }
            }
        }

        SectionLabel("О приложении")
        StrictorCard(Modifier.fillMaxWidth(), corner = 26.dp) {
            Column(Modifier.padding(vertical = 4.dp)) {
                MoreRow(Icons.Rounded.Update, StrictorColors.Paper2, StrictorColors.Ink500, "Обновления и о приложении", "Версия ${BuildConfig.VERSION_NAME}", onClick = onOpenAbout)
            }
        }
        Spacer(Modifier.height(16.dp))
        CenteredNote("Strictor · локальный страж дисциплины\nПравила, статистика и ключи хранятся только на устройстве")
        Spacer(Modifier.height(108.dp))
    }
}

@Composable
private fun DividerLine() {
    Box(Modifier.fillMaxWidth().padding(start = 64.dp, end = 14.dp).height(1.dp).background(StrictorColors.LineSoft))
}

@Composable
private fun MoreRow(icon: ImageVector, tileBg: Color, tileFg: Color, title: String, subtitle: String, onClick: () -> Unit, badge: String? = null) {
    Row(Modifier.fillMaxWidth().clickable { onClick() }.padding(horizontal = 14.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        IconTile(icon, tileBg, tileFg, size = 40.dp, corner = 13.dp, iconSize = 21.dp)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(title, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.5.sp, color = StrictorColors.Ink)
            Text(subtitle, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink500, maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
        if (badge != null) {
            Box(Modifier.size(22.dp).clip(CircleShape).background(StrictorColors.AmberSoft), contentAlignment = Alignment.Center) {
                Text(badge, fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 12.sp, color = StrictorColors.AmberText)
            }
            Spacer(Modifier.width(6.dp))
        }
        Icon(Icons.Rounded.ChevronRight, null, tint = StrictorColors.Ink300)
    }
}

// =========================================================================== ACCESS
@Composable
fun AccessScreen(vm: MainViewModel, onBack: () -> Unit) {
    val context = LocalContext.current
    val access = vm.access
    val activity = context.findActivity()
    Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().navigationBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
        ScreenHeader("Доступы Android", onBack = onBack, fontSize = 23.sp, trailingIcon = Icons.Rounded.Refresh, onTrailingClick = { vm.refreshAccess(context) })
        Spacer(Modifier.height(4.dp))
        InfoNote("Страж работает полностью на устройстве: видит активное приложение и экран, чтобы проверять, чем вы заняты, и показывает экран «Момент ясности» поверх других окон.", icon = Icons.Rounded.Shield, bg = StrictorColors.LimeWash, fg = StrictorColors.Ink, border = Color(0xFFD9EAA0))
        Spacer(Modifier.height(14.dp))

        AccessCard(
            title = "Специальные возможности", required = true, granted = access.accessibility,
            description = "Определяет активное приложение и видит экран для проверки (Android 11+).",
            hint = "Настройки → Специальные возможности → Strictor → Включить.",
            actionLabel = if (access.accessibility) "Открыть настройки" else "Включить доступ",
            onAction = { Access.openAccessibilitySettings(context) },
        )
        Spacer(Modifier.height(10.dp))
        AccessCard(
            title = "Показ поверх других окон", required = true, granted = access.overlay,
            description = "Нужен для полноэкранного оверлея «Момент ясности» с блокировкой кнопок.",
            hint = "Разрешите «Поверх других приложений» для Strictor.",
            actionLabel = if (access.overlay) "Открыть настройки" else "Разрешить оверлей",
            onAction = { Access.openOverlaySettings(context) },
        )
        Spacer(Modifier.height(10.dp))
        AccessCard(
            title = "Уведомления", required = false, granted = access.notifications,
            description = "Постоянное уведомление, пока Страж следит за экраном.",
            hint = "Разрешите уведомления, чтобы видеть, что Страж на посту.",
            actionLabel = "Открыть настройки",
            onAction = { Access.openNotificationSettings(context) },
        )
        Spacer(Modifier.height(10.dp))
        AccessCard(
            title = "Доступ к уведомлениям", required = true, granted = access.notificationListener,
            description = "Учитывает музыку и видео, играющие в фоне и в картинке в картинке, а при блокировке сразу ставит их на паузу.",
            hint = "Настройки → Доступ к уведомлениям → Strictor → Разрешить. Приложение не читает уведомления — доступ нужен для медиа-сессий: учёта фонового воспроизведения и паузы.",
            actionLabel = if (access.notificationListener) "Открыть настройки" else "Разрешить доступ",
            onAction = { Access.openNotificationListenerSettings(context) },
        )
        Spacer(Modifier.height(10.dp))
        AccessCard(
            title = "Батарея без ограничений", required = false, granted = access.batteryUnrestricted,
            description = "Не даёт системе усыплять Strictor в фоне.",
            hint = "Разрешите работу в фоне, чтобы мониторинг не прерывался.",
            actionLabel = if (access.batteryUnrestricted) "Открыть настройки" else "Разрешить фон",
            onAction = {
                if (activity != null) Access.requestIgnoreBatteryOptimizations(activity) else {
                    runCatching { context.startActivity(Intent(android.provider.Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
                }
            },
        )
        Spacer(Modifier.height(14.dp))
        InfoNote("После включения специальных возможностей вернитесь в приложение — статусы обновятся автоматически.", icon = Icons.Rounded.Info, bg = StrictorColors.Paper2, fg = StrictorColors.Ink500)
        Spacer(Modifier.height(16.dp))
        StrictorButton("Обновить статусы", onClick = { vm.refreshAccess(context) }, variant = ButtonVariant.Secondary, icon = Icons.Rounded.Refresh, centered = true, height = 48.dp, modifier = Modifier.fillMaxWidth())
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
private fun AccessCard(title: String, required: Boolean, granted: Boolean, description: String, hint: String, actionLabel: String, onAction: () -> Unit) {
    StrictorCard(Modifier.fillMaxWidth(), corner = 26.dp) {
        Column(Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconTile(
                    if (granted) Icons.Rounded.CheckCircle else Icons.Rounded.Warning,
                    if (granted) StrictorColors.GreenSoft else if (required) StrictorColors.RedSoft else StrictorColors.AmberSoft,
                    if (granted) StrictorColors.GreenText else if (required) StrictorColors.RedText else StrictorColors.AmberText,
                    size = 40.dp, iconSize = 22.dp,
                )
                Spacer(Modifier.width(11.dp))
                Column(Modifier.weight(1f)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(title, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 15.sp, color = StrictorColors.Ink)
                        Spacer(Modifier.width(8.dp))
                        if (required) Text("ОБЯЗАТЕЛЬНО", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 9.5.sp, letterSpacing = 0.3.sp, color = StrictorColors.Ink400)
                    }
                    Spacer(Modifier.height(4.dp))
                    Text(description, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, lineHeight = 17.sp, color = StrictorColors.Ink500)
                }
            }
            Spacer(Modifier.height(10.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                StatusChip(if (granted) "Разрешено" else if (required) "Не выдано" else "Не выдано", if (granted) StrictorColors.GreenSoft else if (required) StrictorColors.RedSoft else StrictorColors.AmberSoft, if (granted) StrictorColors.GreenText else if (required) StrictorColors.RedText else StrictorColors.AmberText, height = 26.dp, fontSize = 11.sp)
                Spacer(Modifier.weight(1f))
                SurfacePillButton(actionLabel, if (granted) Icons.Rounded.OpenInNew else Icons.Rounded.ArrowForward, if (granted) StrictorColors.Paper2 else StrictorColors.Ink, if (granted) StrictorColors.Ink700 else StrictorColors.White, iconTint = if (granted) StrictorColors.Ink700 else StrictorColors.Lime, onClick = onAction)
            }
            if (!granted) {
                Spacer(Modifier.height(8.dp))
                Text(hint, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 11.5.sp, lineHeight = 16.sp, color = StrictorColors.Ink400)
            }
        }
    }
}

// =========================================================================== DIAGNOSTICS
@Composable
fun DiagnosticsScreen(vm: MainViewModel, onBack: () -> Unit, onOpenAccess: () -> Unit) {
    val context = LocalContext.current
    val state = vm.state
    val access = vm.access
    val key = vm.keyCheck
    val monitor by vm.graph.monitorStatus.collectAsState()
    val running by vm.graph.serviceRunning.collectAsState()
    var now by remember { mutableStateOf(TimeUtil.epochNow()) }
    LaunchedEffect(Unit) { while (true) { now = TimeUtil.epochNow(); kotlinx.coroutines.delay(2000) } }
    val lastBlock = remember(state, now.toLong() / 2) { vm.lastDecisionEvent() }

    Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().navigationBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
        ScreenHeader("Диагностика", onBack = onBack, fontSize = 23.sp, trailingIcon = Icons.Rounded.Refresh, onTrailingClick = { vm.refreshAccess(context); vm.checkKeyNow() })
        Spacer(Modifier.height(4.dp))
        SectionLabel("Разрешения")
        StrictorCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(vertical = 4.dp)) {
                DiagRow("Специальные возможности", "Нужны, чтобы видеть активное приложение и экран", access.accessibility, access.accessibility)
                DividerLine()
                DiagRow("Показ поверх окон", "Нужен для оверлея «Момент ясности»", access.overlay, access.overlay)
                DividerLine()
                DiagRow("Уведомления", "Постоянное уведомление, пока Страж следит за экраном", access.notifications, true)
                DividerLine()
                DiagRow("Доступ к уведомлениям", "Учёт фонового медиа и пауза при блокировке", access.notificationListener, true)
                DividerLine()
                DiagRow("Батарея без ограничений", "Фоновая работа без усыпления", access.batteryUnrestricted, true)
                DividerLine()
                DiagRow("Мониторинг", if (running) "Работает" else "Остановлен (запустится при включённом контроле)", running, false)
            }
        }

        SectionLabel("DeepSeek")
        StrictorCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconTile(if (key?.ok == true) Icons.Rounded.CheckCircle else if (key == null) Icons.Rounded.Sync else Icons.Rounded.Error, if (key?.ok == true) StrictorColors.GreenSoft else if (key == null) StrictorColors.Paper2 else StrictorColors.RedSoft, if (key?.ok == true) StrictorColors.GreenText else if (key == null) StrictorColors.Ink400 else StrictorColors.RedText, size = 40.dp, iconSize = 22.dp)
                    Spacer(Modifier.width(11.dp))
                    Column(Modifier.weight(1f)) {
                        Text(if (key?.ok == true) "Ключ действителен" else if (key == null) "Проверка…" else "Ключ не прошёл проверку", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 15.sp, color = StrictorColors.Ink)
                        Text(
                            when {
                                key == null -> "Проверка ключа…"
                                key.ok -> "Баланс: ${key.balance} ${key.currency}".trim() + if (key.available) " · доступен" else " · недостаточно средств"
                                else -> key.error ?: "Ошибка"
                            },
                            fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, color = StrictorColors.Ink500,
                        )
                    }
                }
                Spacer(Modifier.height(12.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    SurfacePillButton(if (vm.keyCheckBusy) "Проверяем…" else "Проверить ключ", Icons.Rounded.Refresh, StrictorColors.Ink, StrictorColors.White, iconTint = StrictorColors.Lime) {
                        if (!vm.keyCheckBusy) vm.checkKeyNow()
                    }
                    SurfacePillButton("Доступы", Icons.Rounded.PhoneAndroid, StrictorColors.White, StrictorColors.Ink) { onOpenAccess() }
                }
            }
        }

        SectionLabel("Мониторинг")
        StrictorCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp)) {
                Text("СОСТОЯНИЕ СЛУЖБЫ", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 10.5.sp, letterSpacing = 0.4.sp, color = StrictorColors.Ink400)
                Spacer(Modifier.height(6.dp))
                val monText = when (monitor.state) {
                    "off" -> "Выключен"
                    "no_access" -> "Нет доступа к экрану"
                    "own_ui" -> "Открыт Strictor"
                    "monitoring" -> if (monitor.source == "trusted") "Доверенное приложение" else "Наблюдение"
                    "blocked" -> "Нарушение заблокировано"
                    "grace" -> "Повторная проверка"
                    "idle" -> "Ожидание"
                    "starting" -> "Запуск"
                    else -> monitor.state
                }
                Text(monText, fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 18.sp, color = StrictorColors.Ink)
                Spacer(Modifier.height(8.dp))
                KeyValue("Приложение", monitor.process.ifBlank { "—" })
                KeyValue("Окно", monitor.title.ifBlank { "—" })
                KeyValue("Категория", monitor.category.takeIf { it.isNotBlank() }?.let { Texts.category(state.policy, it) } ?: "—")
                KeyValue("Решение", if (monitor.decision.isBlank()) "—" else if (monitor.decision == "allow") "Разрешено" else "Заблокировано")
                KeyValue("Причина", Texts.decisionReason(Decision(monitor.decision == "allow", monitor.reasonCode, monitor.category, monitor.reasonParams)).ifBlank { "—" })
                if (monitor.apiError != null) KeyValue("Ошибка связи", monitor.apiError ?: "")
                KeyValue("Проверено", if (monitor.updatedTs > 0.0) TimeUtil.formatTs(monitor.updatedTs) else "—")
            }
        }

        if (lastBlock != null) {
            SectionLabel("Последняя блокировка")
            StrictorCard(Modifier.fillMaxWidth(), corner = 24.dp, elevation = 1.dp) {
                Column(Modifier.padding(16.dp)) {
                    KeyValue("Время", TimeUtil.formatTs(lastBlock.ts))
                    KeyValue("Приложение", listOfNotNull(lastBlock.app, lastBlock.title).filter { it.isNotBlank() }.joinToString(" · ").ifBlank { "—" })
                    KeyValue("Категория", lastBlock.category?.let { Texts.category(state.policy, it) } ?: "—")
                    KeyValue("Причина", lastBlock.reason?.ifBlank { null } ?: (if (lastBlock.kind == "offline_block") "DeepSeek API недоступен" else "—"))
                }
            }
        }
        Spacer(Modifier.height(16.dp))
        InfoNote("Если проверка не проходит, проверьте интернет, ключ и баланс. Без интернета доверенные приложения работают, остальные блокируются.", icon = Icons.Rounded.Info, bg = StrictorColors.Paper2, fg = StrictorColors.Ink500)
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
private fun DiagRow(title: String, subtitle: String, ok: Boolean, warnOnly: Boolean) {
    val tint = if (ok) StrictorColors.Green else if (warnOnly) StrictorColors.Amber else StrictorColors.Red
    Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(10.dp).clip(CircleShape).background(tint))
        Spacer(Modifier.width(11.dp))
        Column(Modifier.weight(1f)) {
            Text(title, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 13.5.sp, color = StrictorColors.Ink)
            Text(subtitle, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 11.5.sp, lineHeight = 15.sp, color = StrictorColors.Ink500)
        }
        Icon(if (ok) Icons.Rounded.CheckCircle else if (warnOnly) Icons.Rounded.Warning else Icons.Rounded.Error, null, tint = tint, modifier = Modifier.size(19.dp))
    }
}

@Composable
private fun KeyValue(key: String, value: String) {
    Row(Modifier.fillMaxWidth().padding(vertical = 3.dp), verticalAlignment = Alignment.Top) {
        Text(key, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.sp, color = StrictorColors.Ink400, modifier = Modifier.width(132.dp))
        Text(value, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, lineHeight = 17.sp, color = StrictorColors.Ink, modifier = Modifier.weight(1f))
    }
}

// =========================================================================== API KEY
@Composable
fun ApiKeyScreen(vm: MainViewModel, onBack: () -> Unit) {
    val context = LocalContext.current
    val key = vm.keyCheck
    val currentKey = remember(vm.state) { runCatching { vm.core.apiKey() }.getOrDefault("") }
    val masked = remember(currentKey) {
        if (currentKey.length <= 8) "••••••••" else currentKey.take(3) + "••••••••" + currentKey.takeLast(4)
    }
    var newKey by remember { mutableStateOf("") }
    var showKey by remember { mutableStateOf(false) }
    var saving by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<KeyCheckResult?>(null) }

    Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().navigationBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
        ScreenHeader("API-ключ и баланс", onBack = onBack, fontSize = 23.sp)
        Spacer(Modifier.height(6.dp))
        DarkHero(Modifier.fillMaxWidth().height(170.dp)) {
            Column(Modifier.padding(20.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("DEEPSEEK API", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 10.5.sp, letterSpacing = 0.4.sp, color = Color(0xFFA9B5A2), modifier = Modifier.weight(1f))
                    StatusChip(if (key?.ok == true) "Активен" else if (key == null) "Проверка" else "Ошибка", if (key?.ok == true) Color(0xFF1E2718) else if (key == null) Color(0xFF2A2A24) else Color(0xFF3A1B1F), if (key?.ok == true) StrictorColors.Lime else if (key == null) Color(0xFFC9D4C1) else Color(0xFFFF97A5), height = 26.dp)
                }
                Spacer(Modifier.height(10.dp))
                Text("Баланс", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, color = Color(0xFFC9D4C1))
                Spacer(Modifier.height(2.dp))
                Text(if (key?.ok == true) "${key.balance} ${key.currency}".trim() else "—", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 34.sp, color = StrictorColors.White)
                Spacer(Modifier.height(4.dp))
                Text(key?.error ?: if (key?.ok == true) (if (key.available) "Ключ проверен, запросы разрешены" else "На балансе недостаточно средств") else "Нажмите «Проверить ключ»", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.sp, color = if (key?.ok == false) Color(0xFFFF97A5) else StrictorColors.Lime)
            }
        }
        Spacer(Modifier.height(12.dp))
        StrictorCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp)) {
                Text("ТЕКУЩИЙ КЛЮЧ", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 10.5.sp, letterSpacing = 0.4.sp, color = StrictorColors.Ink400)
                Spacer(Modifier.height(5.dp))
                Text(masked, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 16.sp, color = StrictorColors.Ink)
                Spacer(Modifier.height(4.dp))
                Text("Ключ хранится только на этом устройстве и используется для запросов к DeepSeek.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, lineHeight = 16.sp, color = StrictorColors.Ink500)
                Spacer(Modifier.height(12.dp))
                SurfacePillButton(if (vm.keyCheckBusy) "Проверяем…" else "Проверить ключ", Icons.Rounded.Refresh, StrictorColors.Ink, StrictorColors.White, iconTint = StrictorColors.Lime) {
                    if (!vm.keyCheckBusy) vm.checkKeyNow()
                }
            }
        }
        SectionLabel("Заменить ключ")
        StrictorCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp)) {
                OutlinedTextField(
                    value = newKey, onValueChange = { newKey = it.trim() }, singleLine = true,
                    placeholder = { Text("sk-…", fontFamily = Manrope, fontSize = 14.sp, color = StrictorColors.Ink400) },
                    visualTransformation = if (showKey) VisualTransformation.None else PasswordVisualTransformation(),
                    trailingIcon = {
                        IconButtonSafe(if (showKey) Icons.Rounded.VisibilityOff else Icons.Rounded.Visibility) { showKey = !showKey }
                    },
                    shape = RoundedCornerShape(18.dp), modifier = Modifier.fillMaxWidth(),
                    colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = StrictorColors.Ink, unfocusedBorderColor = StrictorColors.Line, focusedContainerColor = StrictorColors.White, unfocusedContainerColor = StrictorColors.White),
                )
                Spacer(Modifier.height(8.dp))
                Text("Новый ключ сначала проверяется запросом баланса и сохраняется только после успешной проверки. Старый ключ остаётся до этого момента.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, lineHeight = 16.sp, color = StrictorColors.Ink500)
                if (result != null) {
                    Spacer(Modifier.height(10.dp))
                    InfoNote(
                        if (result!!.ok) "Ключ проверен и сохранён · баланс ${result!!.balance} ${result!!.currency}".trim() else (result!!.error ?: "Ключ не прошёл проверку"),
                        icon = if (result!!.ok) Icons.Rounded.CheckCircle else Icons.Rounded.Error,
                        bg = if (result!!.ok) StrictorColors.GreenSoft else StrictorColors.RedSoft,
                        fg = if (result!!.ok) StrictorColors.GreenText else StrictorColors.RedText,
                    )
                }
                Spacer(Modifier.height(12.dp))
                StrictorButton(if (saving) "Проверяем…" else "Сохранить и проверить", onClick = {
                    if (newKey.isBlank() || saving) return@StrictorButton
                    saving = true
                    vm.replaceApiKey(newKey) { r ->
                        result = r
                        saving = false
                        if (r.ok) newKey = ""
                    }
                }, enabled = newKey.isNotBlank() && !saving, variant = ButtonVariant.Primary, icon = Icons.Rounded.Key, centered = true, height = 52.dp, modifier = Modifier.fillMaxWidth())
            }
        }
        Spacer(Modifier.height(12.dp))
        StrictorButton("Открыть platform.deepseek.com", onClick = {
            runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://platform.deepseek.com/api_keys")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
        }, variant = ButtonVariant.Secondary, icon = Icons.Rounded.OpenInNew, centered = true, height = 46.dp, modifier = Modifier.fillMaxWidth())
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
private fun IconButtonSafe(icon: ImageVector, onClick: () -> Unit) {
    Box(Modifier.size(40.dp).clip(CircleShape).clickable { onClick() }, contentAlignment = Alignment.Center) {
        Icon(icon, null, tint = StrictorColors.Ink400, modifier = Modifier.size(20.dp))
    }
}

// =========================================================================== CONFIG
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ConfigScreen(vm: MainViewModel, onBack: () -> Unit, onOpenPending: () -> Unit) {
    val state = vm.state
    var edits by remember { mutableStateOf<Map<String, JsonElement>>(emptyMap()) }
    var editingKey by remember { mutableStateOf<String?>(null) }
    val configKeys = remember {
        ConfigSchema.editableSpecs().filter {
            it.key != "monitor.trusted_packages" && !it.key.startsWith("cooldowns.") &&
                // Android overlay has a single action ("Свернуть"), so desktop's default-kill toggle does not apply.
                it.key != "overlay.terminate_by_default"
        }
    }

    val ops = remember(edits) { edits.map { (k, v) -> buildJsonObject { put("op", "set_config"); put("key", k); put("value", v) } } }
    val preview = remember(ops, state) { if (ops.isEmpty()) null else vm.previewOps(ops) }

    Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().navigationBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
        ScreenHeader("Параметры", onBack = onBack, fontSize = 23.sp)
        Spacer(Modifier.height(4.dp))
        InfoNote("Послабления в строгом режиме ждут охлаждения и подтверждения. Доверенные приложения, категории и охлаждение — на отдельных экранах.", icon = Icons.Rounded.Settings, bg = StrictorColors.Paper2, fg = StrictorColors.Ink500)
        Spacer(Modifier.height(10.dp))

        val groups = configKeys.groupBy { it.key.substringBefore(".") }
        for ((section, specs) in groups) {
            SectionLabel(sectionLabel(section))
            StrictorCard(Modifier.fillMaxWidth(), corner = 26.dp) {
                Column(Modifier.padding(vertical = 4.dp)) {
                    specs.forEachIndexed { i, spec ->
                        val current = edits[spec.key] ?: ConfigAccess.get(state.config, spec.key)
                        val edited = edits.containsKey(spec.key)
                        Row(Modifier.fillMaxWidth().clickable { editingKey = spec.key }.padding(horizontal = 14.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f)) {
                                Text(spec.label, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 13.5.sp, color = StrictorColors.Ink)
                            }
                            Text(
                                ConfigAccess.formatValue(spec.key, current) + if (spec.unit.isNotEmpty()) " ${spec.unit}" else "",
                                fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 13.5.sp,
                                color = if (edited) StrictorColors.AmberText else StrictorColors.Ink,
                                modifier = Modifier.padding(end = 6.dp),
                            )
                            Icon(Icons.Rounded.ChevronRight, null, tint = StrictorColors.Ink300, modifier = Modifier.size(20.dp))
                        }
                        if (i < specs.size - 1) DividerLine()
                    }
                }
            }
        }

        if (preview != null) {
            Spacer(Modifier.height(14.dp))
            SectionLabel("Изменения (${edits.size})", action = "Сбросить", onAction = { edits = emptyMap() })
            StrictorCard(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp)) {
                    if (!preview.valid) {
                        InfoNote(preview.issues.joinToString("; ") { Texts.issueText(it) }, icon = Icons.Rounded.Error, bg = StrictorColors.RedSoft, fg = StrictorColors.RedText)
                    } else {
                        preview.effects.forEach { eff ->
                            val isRelax = eff.kind == "relax"
                            val isTighten = eff.kind == "tighten"
                            Row(Modifier.padding(vertical = 5.dp), verticalAlignment = Alignment.Top) {
                                Icon(if (isRelax) Icons.Rounded.TrendingUp else if (isTighten) Icons.Rounded.TrendingDown else Icons.Rounded.Tune, null, tint = if (isRelax) StrictorColors.AmberText else if (isTighten) StrictorColors.GreenText else StrictorColors.Ink400, modifier = Modifier.padding(top = 2.dp).size(17.dp))
                                Spacer(Modifier.width(8.dp))
                                Column {
                                    Text(Texts.kindLabel(eff.kind), fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 10.5.sp, letterSpacing = 0.3.sp, color = if (isRelax) StrictorColors.AmberText else if (isTighten) StrictorColors.GreenText else StrictorColors.Ink400)
                                    Text(Texts.effectText(eff), fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, lineHeight = 17.sp, color = StrictorColors.Ink)
                                }
                            }
                        }
                        if (preview.requiresCooling && state.runtime.mode == "strict") {
                            Spacer(Modifier.height(8.dp))
                            InfoNote("Есть послабление. В строгом режиме — охлаждение ${TimeUtil.formatCooldownHours(preview.cooldownHours)} и подтверждение.", icon = Icons.Rounded.HourglassBottom)
                        } else if (preview.hasRelaxation && state.runtime.mode == "demo") {
                            Spacer(Modifier.height(8.dp))
                            InfoNote("Послабление применится сразу: сейчас мягкий режим.", icon = Icons.Rounded.Bolt, bg = StrictorColors.LimeWash, fg = StrictorColors.Ink, border = Color(0xFFD9EAA0))
                        }
                        Spacer(Modifier.height(12.dp))
                        StrictorButton("Применить изменения", onClick = {
                            if (preview.hasChanges) {
                                val res = vm.applyConfigChanges(edits)
                                if (res.outcome == "pending") {
                                    edits = emptyMap()
                                    onOpenPending()
                                } else if (res.ok) {
                                    edits = emptyMap()
                                    vm.actionMessage = res.message
                                } else {
                                    vm.actionMessage = res.message
                                }
                            }
                        }, enabled = preview.hasChanges, icon = Icons.Rounded.Check, centered = true, height = 50.dp, modifier = Modifier.fillMaxWidth())
                    }
                }
            }
        }
        Spacer(Modifier.height(24.dp))
    }

    val key = editingKey
    if (key != null) {
        val spec = ConfigSchema.byKey[key] ?: return
        val initial = edits[key] ?: ConfigAccess.get(state.config, key)
        ConfigEditSheet(spec = spec, initial = initial, onDismiss = { editingKey = null }, onValue = { value ->
            val normalized = runCatching { ConfigAccess.normalize(key, value) }.getOrNull()
            val original = ConfigAccess.get(state.config, key)
            edits = if (normalized == null) edits else if (normalized.toString() == original.toString()) edits - key else edits + (key to normalized)
            editingKey = null
        })
    }
}

private fun sectionLabel(section: String): String = when (section) {
    "api" -> "DeepSeek API"
    "vision" -> "Проверка экрана"
    "monitor" -> "Мониторинг"
    "overlay" -> "Оверлей"
    "fail_closed" -> "Без интернета"
    "confirmation" -> "Подтверждение"
    "updates" -> "Обновления"
    else -> section
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ConfigEditSheet(spec: ConfigSpec, initial: JsonElement, onDismiss: () -> Unit, onValue: (JsonElement) -> Unit) {
    var text by remember {
        mutableStateOf(when (spec.type) {
            ParamType.BOOL -> if ((initial as? JsonPrimitive)?.content?.toBoolean() == true) "true" else "false"
            else -> ConfigAccess.formatValue(spec.key, initial)
        })
    }
    var error by remember { mutableStateOf<String?>(null) }

    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = StrictorColors.White) {
        Column(Modifier.padding(horizontal = 24.dp).padding(bottom = 28.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(spec.label, fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 22.sp, color = StrictorColors.Ink)
                }
                CircleIconButton(Icons.Rounded.Close, onClick = onDismiss, bg = StrictorColors.Paper, border = null, size = 36.dp)
            }
            Spacer(Modifier.height(14.dp))
            when (spec.type) {
                ParamType.BOOL -> {
                    Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text("Включено", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 15.sp, color = StrictorColors.Ink)
                            Text(
                                spec.direction.let {
                                    when (it) {
                                        Direction.BOOL_TRUE_TIGHT -> "true — строже, false — слабее"
                                        else -> "Переключатель параметра"
                                    }
                                },
                                fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink500,
                            )
                        }
                        StrictorToggle(checked = text == "true", onCheckedChange = { checked ->
                            text = if (checked) "true" else "false"
                            onValue(JsonPrimitive(checked))
                        })
                    }
                }
                ParamType.INT, ParamType.FLOAT -> {
                    val rangeText = "Диапазон: ${trimNum(spec.min)}–${trimNum(spec.max)}${if (spec.unit.isNotEmpty()) " ${spec.unit}" else ""}"
                    Text(rangeText, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, color = StrictorColors.Ink500)
                    Spacer(Modifier.height(6.dp))
                    Text(directionText(spec), fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink400)
                    Spacer(Modifier.height(12.dp))
                    OutlinedTextField(
                        value = text, onValueChange = { text = it.take(20); error = null }, singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = if (spec.type == ParamType.INT) KeyboardType.Number else KeyboardType.Decimal),
                        shape = RoundedCornerShape(18.dp), modifier = Modifier.fillMaxWidth(),
                        colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = StrictorColors.Ink, unfocusedBorderColor = StrictorColors.Line, focusedContainerColor = StrictorColors.White, unfocusedContainerColor = StrictorColors.White),
                    )
                    if (error != null) {
                        Spacer(Modifier.height(8.dp))
                        InfoNote(error!!, icon = Icons.Rounded.Error, bg = StrictorColors.RedSoft, fg = StrictorColors.RedText)
                    }
                    Spacer(Modifier.height(14.dp))
                    StrictorButton("Сохранить", onClick = {
                        val raw = text.trim().replace(',', '.')
                        val element: JsonElement? = when (spec.type) {
                            ParamType.INT -> raw.toIntOrNull()?.let { JsonPrimitive(it) }
                            else -> raw.toDoubleOrNull()?.let { JsonPrimitive(it) }
                        }
                        if (element == null) {
                            error = "Введите ${if (spec.type == ParamType.INT) "целое" else "число"}"
                            return@StrictorButton
                        }
                        try {
                            onValue(ConfigAccess.normalize(spec.key, element))
                        } catch (e: ConfigValidationException) {
                            val issue = e.issues.firstOrNull()
                            error = when (issue?.params?.str("code")) {
                                "int_range", "number_range" -> "Допустимый диапазон: ${trimNum(spec.min)}–${trimNum(spec.max)}"
                                else -> "Некорректное значение"
                            }
                        }
                    }, icon = Icons.Rounded.Check, centered = true, height = 50.dp, modifier = Modifier.fillMaxWidth())
                }
                else -> {
                    OutlinedTextField(
                        value = text, onValueChange = { text = it.take(300); error = null }, singleLine = true,
                        shape = RoundedCornerShape(18.dp), modifier = Modifier.fillMaxWidth(),
                        colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = StrictorColors.Ink, unfocusedBorderColor = StrictorColors.Line, focusedContainerColor = StrictorColors.White, unfocusedContainerColor = StrictorColors.White),
                    )
                    if (error != null) {
                        Spacer(Modifier.height(8.dp))
                        InfoNote(error!!, icon = Icons.Rounded.Error, bg = StrictorColors.RedSoft, fg = StrictorColors.RedText)
                    }
                    Spacer(Modifier.height(14.dp))
                    StrictorButton("Сохранить", onClick = {
                        try {
                            onValue(ConfigAccess.normalize(spec.key, JsonPrimitive(text.trim())))
                        } catch (e: ConfigValidationException) {
                            error = "Некорректное значение"
                        }
                    }, icon = Icons.Rounded.Check, centered = true, height = 50.dp, modifier = Modifier.fillMaxWidth())
                }
            }
            Spacer(Modifier.height(10.dp))
            StrictorButton("Отмена", onClick = onDismiss, variant = ButtonVariant.Secondary, icon = null, centered = true, height = 44.dp, modifier = Modifier.fillMaxWidth())
        }
    }
}

private fun trimNum(v: Double?): String {
    if (v == null) return "?"
    return if (v == v.toLong().toDouble()) v.toLong().toString() else v.toString()
}

private fun directionText(spec: ConfigSpec): String = when (spec.direction) {
    Direction.UP_TIGHT -> "Больше — строже, меньше — послабление."
    Direction.DOWN_TIGHT -> "Меньше — строже, больше — послабление."
    Direction.COOLDOWN -> "Больше — строже; меньше — послабление с паузой по старому значению."
    Direction.TRUSTED -> "Добавление пакета — послабление, удаление — ужесточение."
    else -> "Изменение нейтрально по строгости."
}

// =========================================================================== ABOUT & UPDATES
@Composable
fun AboutScreen(vm: MainViewModel, onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val repo = vm.state.config.updates.repo
    var checking by remember { mutableStateOf(false) }
    var updateMessage by remember { mutableStateOf<String?>(null) }
    var updateKind by remember { mutableStateOf("info") } // info | ok | error
    var latestUrl by remember { mutableStateOf<String?>(null) }

    Column(Modifier.fillMaxSize().background(StrictorColors.Paper).statusBarsPadding().navigationBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
        ScreenHeader("О приложении", onBack = onBack, fontSize = 23.sp)
        Spacer(Modifier.height(6.dp))
        DarkHero(Modifier.fillMaxWidth().height(210.dp)) {
            Column(Modifier.padding(20.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    LogoMark(size = 46.dp, tile = StrictorColors.Lime, letter = StrictorColors.Ink, radius = 15.dp, fontSize = 22.sp)
                    Spacer(Modifier.width(12.dp))
                    Text("STRICTOR", fontFamily = Unbounded, fontWeight = FontWeight.ExtraBold, fontSize = 25.sp, letterSpacing = (-0.4).sp, color = StrictorColors.White)
                }
                Spacer(Modifier.height(14.dp))
                Text("Страж дисциплины", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 21.sp, color = StrictorColors.Lime)
                Spacer(Modifier.height(2.dp))
                Text("Версия ${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE}) · Android ${android.os.Build.VERSION.RELEASE}", fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, color = Color(0xFFC9D4C1))
                Spacer(Modifier.height(10.dp))
                Text("Смотрит на экран, спрашивает DeepSeek, что происходит, и мягко возвращает вас к главному. Все правила и статистика — только на устройстве.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, lineHeight = 17.sp, color = Color(0xFFD5DED0))
            }
        }
        Spacer(Modifier.height(12.dp))
        SectionLabel("Возможности")
        StrictorCard(Modifier.fillMaxWidth(), corner = 26.dp) {
            Column(Modifier.padding(16.dp)) {
                listOf(
                    Triple(Icons.Rounded.AutoAwesome, "Классификация экрана", "Страж понимает, что происходит на экране, и относит это к категории."),
                    Triple(Icons.Rounded.Schedule, "Защищённые часы", "Расписание по дням недели, когда контролируемые категории запрещены."),
                    Triple(Icons.Rounded.ChatBubbleOutline, "ИИ-чат со Стражем", "Правила меняются словами; Страж проверяет послабления в строгом режиме."),
                    Triple(Icons.Rounded.HourglassBottom, "Охлаждение и подтверждение", "Послабления ждут паузу и требуют подтверждения."),
                    Triple(Icons.Rounded.CloudOff, "Без интернета", "Если DeepSeek недоступен, доверенные приложения работают, остальные блокируются."),
                    Triple(Icons.Rounded.Block, "Экран «Момент ясности»", "Полноэкранный экран с текстом и кнопкой «Свернуть»."),
                ).forEachIndexed { i, (icon, title, desc) ->
                    Row(Modifier.padding(vertical = 7.dp), verticalAlignment = Alignment.Top) {
                        IconTile(icon, StrictorColors.LimeSoft, StrictorColors.Ink, size = 36.dp, corner = 12.dp, iconSize = 19.dp)
                        Spacer(Modifier.width(11.dp))
                        Column(Modifier.weight(1f)) {
                            Text(title, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 13.5.sp, color = StrictorColors.Ink)
                            Text(desc, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, lineHeight = 16.sp, color = StrictorColors.Ink500)
                        }
                    }
                }
            }
        }
        SectionLabel("Обновления")
        StrictorCard(Modifier.fillMaxWidth(), corner = 26.dp) {
            Column(Modifier.padding(16.dp)) {
                KeyValue("Текущая версия", BuildConfig.VERSION_NAME)
                if (updateMessage != null) {
                    Spacer(Modifier.height(10.dp))
                    InfoNote(
                        updateMessage!!,
                        icon = when (updateKind) { "ok" -> Icons.Rounded.CheckCircle; "error" -> Icons.Rounded.Error; else -> Icons.Rounded.Info },
                        bg = when (updateKind) { "ok" -> StrictorColors.GreenSoft; "error" -> StrictorColors.RedSoft; else -> StrictorColors.Paper2 },
                        fg = when (updateKind) { "ok" -> StrictorColors.GreenText; "error" -> StrictorColors.RedText; else -> StrictorColors.Ink500 },
                    )
                }
                Spacer(Modifier.height(12.dp))
                SurfacePillButton(if (checking) "Проверяем…" else "Проверить обновления", Icons.Rounded.Update, StrictorColors.Ink, StrictorColors.White, iconTint = StrictorColors.Lime) {
                    if (checking) return@SurfacePillButton
                    checking = true
                    updateMessage = null
                    latestUrl = null
                    scope.launch {
                        val res = withContext(Dispatchers.IO) {
                            runCatching {
                                if (repo.contains("your-github-username")) {
                                    Triple("info", "Проверка обновлений пока не настроена.", null)
                                } else {
                                    val client = okhttp3.OkHttpClient.Builder().connectTimeout(10, java.util.concurrent.TimeUnit.SECONDS).readTimeout(10, java.util.concurrent.TimeUnit.SECONDS).build()
                                    val req = okhttp3.Request.Builder().url("https://api.github.com/repos/$repo/releases/latest")
                                        .header("Accept", "application/vnd.github+json").header("User-Agent", "Strictor-Android/${BuildConfig.VERSION_NAME}").build()
                                    client.newCall(req).execute().use { resp ->
                                        val body = resp.body?.string() ?: ""
                                        if (!resp.isSuccessful) {
                                            Triple("error", if (resp.code == 404) "Релизы не найдены (HTTP 404)." else "GitHub ответил HTTP ${resp.code}.", null)
                                        } else {
                                            val json = runCatching { AppJson.parseToJsonElement(body).jsonObject }.getOrNull()
                                            val tag = json?.str("tag_name")?.trim()?.removePrefix("v") ?: ""
                                            val url = json?.str("html_url")
                                            when {
                                                tag.isEmpty() -> Triple("error", "Не удалось разобрать ответ GitHub.", null)
                                                compareVersions(tag, BuildConfig.VERSION_NAME) > 0 -> Triple("ok", "Доступна версия $tag. Скачайте APK на GitHub Releases.", url)
                                                else -> Triple("info", "У вас последняя версия ($tag).", url)
                                            }
                                        }
                                    }
                                }
                            }.getOrElse { Triple("error", "Не удалось проверить обновления: ${it.message ?: "нет сети"}", null) }
                        }
                        checking = false
                        updateKind = res.first
                        updateMessage = res.second
                        latestUrl = res.third
                    }
                }
                if (latestUrl != null) {
                    Spacer(Modifier.height(8.dp))
                    StrictorButton("Открыть релиз", onClick = {
                        runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(latestUrl)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
                    }, variant = ButtonVariant.Secondary, icon = Icons.Rounded.OpenInNew, centered = true, height = 44.dp, modifier = Modifier.fillMaxWidth())
                }
            }
        }
        Spacer(Modifier.height(12.dp))
        InfoNote("Strictor не является медицинским или юридическим сервисом.", icon = Icons.Rounded.Shield, bg = StrictorColors.Paper2, fg = StrictorColors.Ink500)
        Spacer(Modifier.height(24.dp))
    }
}

private fun compareVersions(a: String, b: String): Int {
    val pa = a.split(".", "-").mapNotNull { it.toIntOrNull() }
    val pb = b.split(".", "-").mapNotNull { it.toIntOrNull() }
    for (i in 0 until maxOf(pa.size, pb.size)) {
        val x = pa.getOrElse(i) { 0 }
        val y = pb.getOrElse(i) { 0 }
        if (x != y) return x.compareTo(y)
    }
    return 0
}
