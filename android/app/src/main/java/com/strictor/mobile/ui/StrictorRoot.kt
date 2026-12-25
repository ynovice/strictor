package com.strictor.mobile.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Error
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.strictor.mobile.core.Texts
import com.strictor.mobile.ui.components.BottomDock
import com.strictor.mobile.ui.components.LimeHero
import com.strictor.mobile.ui.components.StatusChip
import com.strictor.mobile.ui.components.StrictorButton
import com.strictor.mobile.ui.screens.*
import com.strictor.mobile.ui.theme.Manrope
import com.strictor.mobile.ui.theme.StrictorColors
import kotlinx.coroutines.delay

sealed interface Route {
    data class RuleDetail(val category: String) : Route
    data object Hours : Route
    data object Cooldowns : Route
    data object Trusted : Route
    data object Categories : Route
    data object Pending : Route
    data object ConfirmQuote : Route
    data object Mode : Route
    data object Access : Route
    data object Diagnostics : Route
    data object ApiKey : Route
    data object Config : Route
    data object About : Route
}

@Composable
fun StrictorRoot(vm: MainViewModel) {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val configured = vm.configured
    val integrityError = vm.integrityError

    DisposableEffect(lifecycleOwner) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) {
                vm.refreshAccess(context)
                if (vm.configured && vm.state.runtime.enabled && vm.integrityError == null) {
                    vm.graph.startMonitor(context)
                }
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
    }

    // Keep the foreground monitor in sync with the enabled flag.
    LaunchedEffect(configured, integrityError, vm.state.runtime.enabled) {
        if (!configured || integrityError != null) return@LaunchedEffect
        if (vm.state.runtime.enabled) vm.graph.startMonitor(context) else vm.graph.stopMonitor(context)
    }

    when {
        integrityError != null -> IntegrityErrorScreen(integrityError!!)
        !configured -> OnboardingScreen(vm)
        else -> MainNavigator(vm)
    }
}

@Composable
private fun MainNavigator(vm: MainViewModel) {
    var tab by remember { mutableStateOf(0) }
    var stack by remember { mutableStateOf<List<Route>>(emptyList()) }
    val push: (Route) -> Unit = { route -> stack = stack + route }
    val pop: () -> Unit = { stack = stack.dropLast(1) }
    val goHome: () -> Unit = { stack = emptyList(); tab = 0 }

    BackHandler(enabled = stack.isNotEmpty() || tab != 0) {
        if (stack.isNotEmpty()) pop() else tab = 0
    }

    // Auto-dismiss transient messages.
    LaunchedEffect(vm.actionMessage) {
        val msg = vm.actionMessage ?: return@LaunchedEffect
        delay(3600)
        if (vm.actionMessage == msg) vm.dismissActionMessage()
    }

    Box(Modifier.fillMaxSize().background(StrictorColors.Paper)) {
        val current = stack.lastOrNull()
        if (current == null) {
            Column(Modifier.fillMaxSize()) {
                Box(Modifier.weight(1f).fillMaxWidth()) {
                    when (tab) {
                        0 -> HomeScreen(
                            vm = vm,
                            onOpenChat = { tab = 1 },
                            onOpenRules = { tab = 2 },
                            onOpenRule = { push(Route.RuleDetail(it)) },
                            onOpenPending = { push(Route.Pending) },
                            onOpenAccess = { push(Route.Access) },
                        )
                        1 -> ChatScreen(
                            vm = vm,
                            onOpenPending = { push(Route.Pending) },
                            onOpenMode = { push(Route.Mode) },
                            onOpenAccess = { push(Route.Access) },
                        )
                        2 -> RulesScreen(
                            vm = vm,
                            onOpenRule = { push(Route.RuleDetail(it)) },
                            onOpenHours = { push(Route.Hours) },
                            onOpenCooldowns = { push(Route.Cooldowns) },
                            onOpenTrusted = { push(Route.Trusted) },
                            onOpenCategories = { push(Route.Categories) },
                            onOpenChat = { tab = 1 },
                            onOpenPending = { push(Route.Pending) },
                        )
                        3 -> StatsScreen(vm = vm, onOpenChat = { tab = 1 })
                        else -> MoreScreen(
                            vm = vm,
                            onOpenMode = { push(Route.Mode) },
                            onOpenAccess = { push(Route.Access) },
                            onOpenDiagnostics = { push(Route.Diagnostics) },
                            onOpenApiKey = { push(Route.ApiKey) },
                            onOpenConfig = { push(Route.Config) },
                            onOpenTrusted = { push(Route.Trusted) },
                            onOpenCooldowns = { push(Route.Cooldowns) },
                            onOpenCategories = { push(Route.Categories) },
                            onOpenHours = { push(Route.Hours) },
                            onOpenPending = { push(Route.Pending) },
                            onOpenAbout = { push(Route.About) },
                        )
                    }
                }
                BottomDock(active = tab, onSelect = { tab = it })
            }
        } else {
            Box(Modifier.fillMaxSize()) {
                when (current) {
                    is Route.RuleDetail -> RuleDetailScreen(vm, current.category, onBack = pop, onOpenPending = { push(Route.Pending) })
                    Route.Hours -> HoursScreen(vm, onBack = pop, onOpenPending = { push(Route.Pending) })
                    Route.Cooldowns -> CooldownsScreen(vm, onBack = pop, onOpenPending = { push(Route.Pending) })
                    Route.Trusted -> TrustedPackagesScreen(vm, onBack = pop, onOpenPending = { push(Route.Pending) })
                    Route.Categories -> CategoriesScreen(vm, onBack = pop, onOpenPending = { push(Route.Pending) })
                    Route.Pending -> PendingChangeScreen(vm, onBack = pop, onOpenConfirm = { push(Route.ConfirmQuote) })
                    Route.ConfirmQuote -> ConfirmQuoteScreen(vm, onBack = pop, onDone = goHome)
                    Route.Mode -> ModeScreen(vm, onBack = pop, onOpenPending = { push(Route.Pending) })
                    Route.Access -> AccessScreen(vm, onBack = pop)
                    Route.Diagnostics -> DiagnosticsScreen(vm, onBack = pop, onOpenAccess = { push(Route.Access) })
                    Route.ApiKey -> ApiKeyScreen(vm, onBack = pop)
                    Route.Config -> ConfigScreen(vm, onBack = pop, onOpenPending = { push(Route.Pending) })
                    Route.About -> AboutScreen(vm, onBack = pop)
                }
            }
        }

        val message = vm.actionMessage
        if (message != null) {
            Surface(
                modifier = Modifier.align(Alignment.BottomCenter)
                    .navigationBarsPadding()
                    .padding(horizontal = 20.dp)
                    .padding(bottom = if (current == null) 88.dp else 18.dp),
                shape = RoundedCornerShape(20.dp),
                color = StrictorColors.Ink,
                shadowElevation = 10.dp,
            ) {
                Row(Modifier.padding(start = 16.dp, end = 8.dp, top = 10.dp, bottom = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(message, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, lineHeight = 18.sp, color = StrictorColors.White, modifier = Modifier.weight(1f, fill = false))
                    Spacer(Modifier.width(8.dp))
                    Box(Modifier.size(28.dp).clip(CircleShape).clickable { vm.dismissActionMessage() }, contentAlignment = Alignment.Center) {
                        Icon(Icons.Rounded.Close, null, tint = StrictorColors.Lime, modifier = Modifier.size(17.dp))
                    }
                }
            }
        }
    }
}

@Composable
private fun IntegrityErrorScreen(message: String) {
    Column(
        Modifier.fillMaxSize().background(StrictorColors.Paper).systemBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp),
    ) {
        Spacer(Modifier.height(24.dp))
        LimeHero(Modifier.fillMaxWidth(), corner = 30.dp) {
            Column(Modifier.padding(22.dp)) {
                StatusChip("ОШИБКА", StrictorColors.RedSoft, StrictorColors.RedText, dotColor = StrictorColors.Red)
                Spacer(Modifier.height(12.dp))
                Text("Файлы состояния повреждены", fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 27.sp, lineHeight = 32.sp, color = StrictorColors.Ink)
                Spacer(Modifier.height(6.dp))
                Text("Strictor не может безопасно продолжить работу с повреждёнными файлами правил и настроек.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 13.5.sp, lineHeight = 19.sp, color = Color(0xFF27301B))
            }
        }
        Spacer(Modifier.height(14.dp))
        Surface(shape = RoundedCornerShape(24.dp), color = StrictorColors.White, shadowElevation = 1.dp, modifier = Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Rounded.Error, null, tint = StrictorColors.Red, modifier = Modifier.size(20.dp))
                    Spacer(Modifier.width(8.dp))
                    Text("Что случилось", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.sp, color = StrictorColors.Ink)
                }
                Spacer(Modifier.height(6.dp))
                Text("Файлы правил или настроек повреждены либо были изменены.", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, lineHeight = 18.sp, color = StrictorColors.Ink500)
            }
        }
        Spacer(Modifier.height(12.dp))
        Surface(shape = RoundedCornerShape(24.dp), color = StrictorColors.White, shadowElevation = 1.dp, modifier = Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp)) {
                Text("Что делать", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.sp, color = StrictorColors.Ink)
                Spacer(Modifier.height(6.dp))
                Text(
                    "Чтобы начать заново, очистите данные приложения в настройках Android и пройдите мастер настройки — это удалит локальные правила, статистику и сохранённый ключ API.",
                    fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, lineHeight = 18.sp, color = StrictorColors.Ink500,
                )
            }
        }
        Spacer(Modifier.height(16.dp))
        val context = LocalContext.current
        StrictorButton("Открыть настройки приложения", onClick = {
            runCatching {
                context.startActivity(
                    android.content.Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS, android.net.Uri.parse("package:${context.packageName}"))
                        .addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK)
                )
            }
        }, variant = com.strictor.mobile.ui.components.ButtonVariant.Secondary, centered = true, modifier = Modifier.fillMaxWidth())
        Spacer(Modifier.height(10.dp))
        Text("Strictor · правила и статистика только на устройстве", fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = StrictorColors.Ink400, modifier = Modifier.fillMaxWidth(), textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        Spacer(Modifier.height(24.dp))
    }
}
