package com.strictor.mobile.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.ArrowBack
import androidx.compose.material.icons.rounded.ArrowForward
import androidx.compose.material.icons.rounded.BarChart
import androidx.compose.material.icons.rounded.ChatBubbleOutline
import androidx.compose.material.icons.rounded.GridView
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.strictor.mobile.R
import com.strictor.mobile.core.Quote
import com.strictor.mobile.ui.theme.Manrope
import com.strictor.mobile.ui.theme.QuoteSerif
import com.strictor.mobile.ui.theme.StrictorColors
import com.strictor.mobile.ui.theme.Unbounded

enum class ButtonVariant { Primary, Lime, Secondary, Danger, DangerSoft, Disabled }

@Composable
fun StrictorCard(
    modifier: Modifier = Modifier,
    corner: Dp = 28.dp,
    background: Color = StrictorColors.White,
    border: Color? = null,
    elevation: Dp = 2.dp,
    content: @Composable () -> Unit,
) {
    Surface(
        modifier = modifier,
        shape = RoundedCornerShape(corner),
        color = background,
        shadowElevation = elevation,
        tonalElevation = 0.dp,
        border = border?.let { BorderStroke(1.dp, it) },
    ) { content() }
}

@Composable
fun HeroBrush(): Brush = Brush.linearGradient(
    colors = listOf(StrictorColors.Lime, Color(0xFFE5FF86), StrictorColors.Lime, Color(0xFFC5F52A)),
)

/** Lime hero card with soft light blotches, matching the Figma gradient/blur cards. */
@Composable
fun LimeHero(
    modifier: Modifier = Modifier,
    corner: Dp = 32.dp,
    content: @Composable androidx.compose.foundation.layout.BoxScope.() -> Unit,
) {
    Box(
        modifier = modifier
            .shadow(10.dp, RoundedCornerShape(corner), ambientColor = StrictorColors.LimeDeep, spotColor = StrictorColors.LimeDeep)
            .clip(RoundedCornerShape(corner))
            .background(HeroBrush()),
    ) {
        Canvas(Modifier.matchParentSize()) {
            drawCircle(Color(0xFFF6FFBE).copy(alpha = 0.75f), radius = size.width * 0.55f, center = Offset(size.width * 0.95f, size.height * 0.05f))
            drawCircle(StrictorColors.LimeDeep.copy(alpha = 0.35f), radius = size.width * 0.45f, center = Offset(size.width * 0.05f, size.height * 1.05f))
        }
        content()
    }
}

@Composable
fun DarkHero(
    modifier: Modifier = Modifier,
    corner: Dp = 32.dp,
    content: @Composable androidx.compose.foundation.layout.BoxScope.() -> Unit,
) {
    Box(
        modifier = modifier
            .shadow(10.dp, RoundedCornerShape(corner), ambientColor = StrictorColors.LimeDeep, spotColor = StrictorColors.LimeDeep)
            .clip(RoundedCornerShape(corner))
            .background(Color(0xFF0B0E0C)),
    ) {
        Canvas(Modifier.matchParentSize()) {
            drawCircle(Color(0xFFBDF01F).copy(alpha = 0.36f), radius = size.width * 0.52f, center = Offset(size.width * 0.92f, size.height * -0.05f))
            drawCircle(Color(0xFF4E6B13).copy(alpha = 0.45f), radius = size.width * 0.45f, center = Offset(size.width * 0.02f, size.height * 1.05f))
        }
        content()
    }
}

@Composable
fun StrictorButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    variant: ButtonVariant = ButtonVariant.Primary,
    icon: ImageVector? = Icons.Rounded.ArrowForward,
    height: Dp = 56.dp,
    corner: Dp = 21.dp,
    centered: Boolean = false,
    enabled: Boolean = true,
    fontSize: TextUnit = 15.5.sp,
) {
    val v = if (!enabled) ButtonVariant.Disabled else variant
    val bg = when (v) {
        ButtonVariant.Primary -> StrictorColors.Ink
        ButtonVariant.Lime -> StrictorColors.Lime
        ButtonVariant.Secondary -> StrictorColors.White
        ButtonVariant.Danger -> StrictorColors.Red
        ButtonVariant.DangerSoft -> StrictorColors.RedSoft
        ButtonVariant.Disabled -> Color(0xFFE7E9E2)
    }
    val fg = when (v) {
        ButtonVariant.Primary, ButtonVariant.Danger -> StrictorColors.White
        ButtonVariant.Lime -> StrictorColors.Ink
        ButtonVariant.Secondary -> StrictorColors.Ink
        ButtonVariant.DangerSoft -> StrictorColors.RedText
        ButtonVariant.Disabled -> Color(0xFF9AA199)
    }
    val hasCircle = !centered && icon != null && (v == ButtonVariant.Primary || v == ButtonVariant.Lime || v == ButtonVariant.Danger)
    val circleBg = when (v) {
        ButtonVariant.Primary, ButtonVariant.Danger -> StrictorColors.Lime
        ButtonVariant.Lime -> StrictorColors.Ink
        else -> Color.Transparent
    }
    val circleFg = when (v) {
        ButtonVariant.Lime -> StrictorColors.Lime
        else -> StrictorColors.Ink
    }
    Surface(
        modifier = modifier.height(height),
        shape = RoundedCornerShape(corner),
        color = bg,
        shadowElevation = if (v == ButtonVariant.Primary || v == ButtonVariant.Lime || v == ButtonVariant.Danger) 6.dp else 0.dp,
        border = if (v == ButtonVariant.Secondary) BorderStroke(1.dp, StrictorColors.Line) else null,
        onClick = onClick,
        enabled = enabled && v != ButtonVariant.Disabled,
    ) {
        Box(Modifier.fillMaxWidth().height(height).padding(horizontal = 20.dp), contentAlignment = Alignment.CenterStart) {
            if (centered || !hasCircle) {
                Row(
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.Center,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    if (icon != null) {
                        Icon(icon, null, tint = fg, modifier = Modifier.size(19.dp))
                        Spacer(Modifier.width(8.dp))
                    }
                    Text(text, color = fg, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = fontSize, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            } else {
                Text(text, color = fg, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = fontSize, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(end = 44.dp))
                Box(Modifier.align(Alignment.CenterEnd).size(36.dp).clip(CircleShape).background(circleBg), contentAlignment = Alignment.Center) {
                    Icon(icon!!, null, tint = circleFg, modifier = Modifier.size(19.dp))
                }
            }
        }
    }
}

@Composable
fun CircleIconButton(
    icon: ImageVector,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    size: Dp = 44.dp,
    bg: Color = StrictorColors.White,
    fg: Color = StrictorColors.Ink,
    border: Color? = StrictorColors.Line,
) {
    Surface(
        modifier = modifier.size(size),
        shape = CircleShape,
        color = bg,
        shadowElevation = 1.dp,
        border = border?.let { BorderStroke(1.dp, it) },
        onClick = onClick,
    ) {
        Box(contentAlignment = Alignment.Center) { Icon(icon, null, tint = fg, modifier = Modifier.size(size * 0.48f)) }
    }
}

@Composable
fun StatusChip(
    text: String,
    bg: Color,
    fg: Color,
    modifier: Modifier = Modifier,
    icon: ImageVector? = null,
    dotColor: Color? = null,
    height: Dp = 28.dp,
    fontSize: TextUnit = 11.5.sp,
) {
    Row(
        modifier = modifier.height(height).clip(RoundedCornerShape(height / 2)).background(bg).padding(horizontal = 11.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (dotColor != null) {
            Box(Modifier.size(7.dp).clip(CircleShape).background(dotColor))
            Spacer(Modifier.width(6.dp))
        }
        if (icon != null) {
            Icon(icon, null, tint = fg, modifier = Modifier.size(15.dp))
            Spacer(Modifier.width(5.dp))
        }
        Text(text, color = fg, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = fontSize, maxLines = 1)
    }
}

@Composable
fun IconTile(
    icon: ImageVector,
    bg: Color,
    fg: Color,
    modifier: Modifier = Modifier,
    size: Dp = 42.dp,
    iconSize: Dp = 22.dp,
    corner: Dp = 14.dp,
) {
    Box(modifier.size(size).clip(RoundedCornerShape(corner)).background(bg), contentAlignment = Alignment.Center) {
        Icon(icon, null, tint = fg, modifier = Modifier.size(iconSize))
    }
}

@Composable
fun StrictorProgress(
    progress: Float,
    modifier: Modifier = Modifier,
    color: Color = StrictorColors.Ink,
    track: Color = Color(0xFFE9ECE4),
    height: Dp = 7.dp,
) {
    Box(modifier.height(height).clip(RoundedCornerShape(height / 2)).background(track)) {
        if (progress > 0f) {
            Box(
                Modifier.fillMaxWidth(progress.coerceIn(0f, 1f)).height(height).clip(RoundedCornerShape(height / 2)).background(color)
            )
        }
    }
}

@Composable
fun StrictorToggle(checked: Boolean, onCheckedChange: ((Boolean) -> Unit)? = null, modifier: Modifier = Modifier) {
    val interaction = remember { MutableInteractionSource() }
    Box(
        modifier
            .size(width = 50.dp, height = 30.dp)
            .clip(RoundedCornerShape(15.dp))
            .background(if (checked) StrictorColors.Lime else Color(0xFFE1E4DC))
            .then(if (onCheckedChange != null) Modifier.clickable(interaction, null, onClick = { onCheckedChange(!checked) }) else Modifier)
            .padding(3.dp),
        contentAlignment = if (checked) Alignment.CenterEnd else Alignment.CenterStart,
    ) {
        Box(
            Modifier.size(24.dp).shadow(2.dp, CircleShape).clip(CircleShape).background(if (checked) StrictorColors.Ink else StrictorColors.White)
        )
    }
}

@Composable
fun ScreenHeader(
    title: String,
    modifier: Modifier = Modifier,
    onBack: (() -> Unit)? = null,
    trailingIcon: ImageVector? = null,
    onTrailingClick: (() -> Unit)? = null,
    trailingTint: Color = StrictorColors.Ink,
    subtitle: String? = null,
    fontSize: TextUnit = 24.sp,
) {
    Row(
        modifier.fillMaxWidth().padding(top = 8.dp, bottom = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (onBack != null) {
            CircleIconButton(Icons.Rounded.ArrowBack, onBack)
            Spacer(Modifier.width(12.dp))
        }
        Column(Modifier.weight(1f)) {
            Text(title, fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = fontSize, lineHeight = (fontSize.value * 1.24).sp, color = StrictorColors.Ink, maxLines = 2, overflow = TextOverflow.Ellipsis)
            if (subtitle != null) {
                Spacer(Modifier.height(2.dp))
                Text(subtitle, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, color = StrictorColors.Ink500)
            }
        }
        if (trailingIcon != null && onTrailingClick != null) {
            Spacer(Modifier.width(10.dp))
            CircleIconButton(trailingIcon, onTrailingClick, fg = trailingTint)
        }
    }
}

@Composable
fun SectionLabel(text: String, modifier: Modifier = Modifier, action: String? = null, onAction: (() -> Unit)? = null) {
    Row(modifier.fillMaxWidth().padding(top = 14.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(text.uppercase(), fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 11.sp, letterSpacing = 0.5.sp, color = StrictorColors.Ink400, modifier = Modifier.weight(1f))
        if (action != null) {
            Text(
                action, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, color = StrictorColors.Ink500,
                modifier = Modifier.clickable(enabled = onAction != null) { onAction?.invoke() }.padding(4.dp),
            )
        }
    }
}

@Composable
fun InfoNote(
    text: String,
    modifier: Modifier = Modifier,
    icon: ImageVector,
    bg: Color = StrictorColors.AmberSoft,
    fg: Color = StrictorColors.AmberText,
    border: Color? = null,
) {
    Row(
        modifier.fillMaxWidth().clip(RoundedCornerShape(18.dp)).background(bg)
            .then(if (border != null) Modifier.border(1.dp, border, RoundedCornerShape(18.dp)) else Modifier)
            .padding(horizontal = 14.dp, vertical = 11.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(icon, null, tint = fg, modifier = Modifier.size(20.dp))
        Spacer(Modifier.width(10.dp))
        Text(text, fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp, lineHeight = 17.sp, color = fg, modifier = Modifier.weight(1f))
    }
}

data class DockTab(val label: String, val icon: ImageVector)

val DOCK_TABS = listOf(
    DockTab("Обзор", Icons.Rounded.Home),
    DockTab("Чат", Icons.Rounded.ChatBubbleOutline),
    DockTab("Правила", Icons.Rounded.Shield),
    DockTab("Статистика", Icons.Rounded.BarChart),
    DockTab("Ещё", Icons.Rounded.GridView),
)

@Composable
fun BottomDock(active: Int, onSelect: (Int) -> Unit, modifier: Modifier = Modifier) {
    Box(modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 20.dp, vertical = 8.dp)) {
        Surface(
            modifier = Modifier.fillMaxWidth().height(64.dp),
            shape = RoundedCornerShape(32.dp),
            color = StrictorColors.White,
            shadowElevation = 12.dp,
            border = BorderStroke(1.dp, StrictorColors.Line),
        ) {
            Row(Modifier.fillMaxWidth().padding(horizontal = 7.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceEvenly) {
                DOCK_TABS.forEachIndexed { i, tab ->
                    val selected = i == active
                    Column(
                        Modifier.weight(1f).height(52.dp).clip(RoundedCornerShape(26.dp))
                            .background(if (selected) StrictorColors.Lime else Color.Transparent)
                            .clickable { onSelect(i) },
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.Center,
                    ) {
                        Icon(tab.icon, null, tint = if (selected) StrictorColors.Ink else Color(0xFF8D958D), modifier = Modifier.size(21.dp))
                        Spacer(Modifier.height(1.dp))
                        Text(tab.label, fontFamily = Manrope, fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Medium, fontSize = 10.sp, color = if (selected) StrictorColors.Ink else Color(0xFF8D958D), maxLines = 1)
                    }
                }
            }
        }
    }
}

@Composable
fun SegmentedControl(options: List<String>, selected: Int, onSelect: (Int) -> Unit, modifier: Modifier = Modifier) {
    Box(modifier.fillMaxWidth().height(46.dp).clip(RoundedCornerShape(23.dp)).background(Color(0xFFE8EBE3)).padding(4.dp)) {
        Row(Modifier.fillMaxWidth()) {
            options.forEachIndexed { i, label ->
                val active = i == selected
                Box(
                    Modifier.weight(1f).height(38.dp).clip(RoundedCornerShape(19.dp))
                        .background(if (active) StrictorColors.White else Color.Transparent)
                        .clickable { onSelect(i) },
                    contentAlignment = Alignment.Center,
                ) {
                    Text(label, fontFamily = Manrope, fontWeight = if (active) FontWeight.Bold else FontWeight.SemiBold, fontSize = 13.sp, color = if (active) StrictorColors.Ink else StrictorColors.Ink500)
                }
            }
        }
    }
}

@Composable
fun DonutChart(
    segments: List<Pair<Float, Color>>,
    modifier: Modifier = Modifier,
    strokeWidth: Dp = 15.dp,
    track: Color = Color(0xFFEDF0E8),
    center: @Composable () -> Unit = {},
) {
    Box(modifier, contentAlignment = Alignment.Center) {
        Canvas(Modifier.matchParentSize()) {
            val stroke = Stroke(width = strokeWidth.toPx(), cap = StrokeCap.Butt)
            val inset = strokeWidth.toPx() / 2f
            val arcSize = Size(size.width - inset * 2, size.height - inset * 2)
            drawArc(track, 0f, 360f, false, Offset(inset, inset), arcSize, style = stroke)
            var start = -90f
            val total = segments.sumOf { it.first.toDouble() }.toFloat().coerceAtLeast(0.0001f)
            val gap = if (segments.size > 1) 2.5f else 0f
            segments.forEach { (value, color) ->
                val sweep = 360f * value / total
                if (sweep > gap + 1f) {
                    drawArc(color, start + gap / 2f, sweep - gap, false, Offset(inset, inset), arcSize, style = stroke)
                }
                start += sweep
            }
        }
        center()
    }
}

@Composable
fun QuoteCard(
    quote: Quote,
    modifier: Modifier = Modifier,
    statueRes: Int = R.drawable.statue_augustus,
    kicker: String = "МОМЕНТ ЯСНОСТИ",
) {
    Box(
        modifier.fillMaxWidth().clip(RoundedCornerShape(28.dp)).background(StrictorColors.OverlayBg),
    ) {
        Canvas(Modifier.matchParentSize()) {
            drawCircle(Color(0xFF7A5A22).copy(alpha = 0.55f), radius = size.width * 0.6f, center = Offset(size.width * 0.95f, size.height * 0.05f))
            drawCircle(Color(0xFF3A2C13).copy(alpha = 0.6f), radius = size.width * 0.5f, center = Offset(0f, size.height))
        }
        Image(
            painter = painterResource(statueRes), contentDescription = null,
            contentScale = ContentScale.Fit,
            modifier = Modifier.align(Alignment.CenterEnd).width(150.dp).height(240.dp).padding(top = 14.dp),
        )
        Column(Modifier.padding(20.dp).width(205.dp)) {
            Text(kicker, fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 10.5.sp, letterSpacing = 0.4.sp, color = StrictorColors.GoldBright)
            Spacer(Modifier.height(12.dp))
            Text("«${quote.text}»", fontFamily = QuoteSerif, fontStyle = FontStyle.Italic, fontWeight = FontWeight.Normal, fontSize = 19.sp, lineHeight = 25.sp, color = StrictorColors.OverlayText)
            Spacer(Modifier.height(12.dp))
            Box(Modifier.width(40.dp).height(2.dp).background(StrictorColors.GoldBright))
            Spacer(Modifier.height(8.dp))
            Text("— ${quote.author.uppercase()}", fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 10.5.sp, letterSpacing = 0.4.sp, color = StrictorColors.GoldBright)
        }
    }
}

@Composable
fun LogoMark(size: Dp = 36.dp, tile: Color = StrictorColors.Ink, letter: Color = StrictorColors.Lime, radius: Dp = 12.dp, fontSize: TextUnit = 17.sp) {
    Box(Modifier.size(size).clip(RoundedCornerShape(radius)).background(tile), contentAlignment = Alignment.Center) {
        Text("S", fontFamily = Unbounded, fontWeight = FontWeight.ExtraBold, fontSize = fontSize, color = letter)
    }
}

@Composable
fun BrandWordmark(color: Color = StrictorColors.Ink, fontSize: TextUnit = 16.sp) {
    Text("STRICTOR", fontFamily = Unbounded, fontWeight = FontWeight.ExtraBold, fontSize = fontSize, letterSpacing = (-0.2).sp, color = color)
}

@Composable
fun ClickableRow(
    modifier: Modifier = Modifier,
    onClick: (() -> Unit)? = null,
    content: @Composable () -> Unit,
) {
    Box(modifier.then(if (onClick != null) Modifier.clickable { onClick() } else Modifier)) { content() }
}

@Composable
fun CenteredNote(text: String, modifier: Modifier = Modifier, color: Color = StrictorColors.Ink500) {
    Text(text, fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.sp, color = color, textAlign = TextAlign.Center, modifier = modifier.fillMaxWidth())
}
