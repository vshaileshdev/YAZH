package com.yazh.shared.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import com.yazh.shared.R
import com.yazh.shared.model.LeaderboardEntryDto
import com.yazh.shared.model.WeekDayStatusDto

/**
 * YAZH Squeeze Bento Design System (matched identically across Web Console, Parent App, and Child App).
 * Warm-cream ground (#FAF6EC), coral-orange primary CTAs (#F97336), pastel bento surfaces, tabular numbers.
 */
object SqueezeTokens {
    val Paper = Color(0xFFFAF6EC)
    val Paper2 = Color(0xFFF3EDE0)
    val Paper3 = Color(0xFFFFFFFF)
    val Ink = Color(0xFF1C1A19)
    val Muted = Color(0xFF6C6660)
    val Rule = Color(0xFFE5DEC9)

    val Accent = Color(0xFFF97336)
    val AccentPressed = Color(0xFFE45A1C)
    val AccentInk = Color(0xFFFFFFFF)

    val Card = Color(0xFFFFFFFF)
    val CardInk = Color(0xFF1C1A19)
    val CardMuted = Color(0xFF6C6660)

    val PastelSky = Color(0xFFBCE7FA)
    val PastelYellow = Color(0xFFFDE791)
    val PastelMint = Color(0xFFBDF2CF)
    val PastelLavender = Color(0xFFEED4FA)
    val PastelPeach = Color(0xFFFCD7B6)
    val PastelRose = Color(0xFFFAD4DE)

    val Danger = Color(0xFFDC2626)
    val Success = Color(0xFF15803D)

    val CardRadius = 26.dp
    val WellRadius = 20.dp
    val ControlRadius = 999.dp
}

private val SqueezeColorScheme = lightColorScheme(
    primary = SqueezeTokens.Accent,
    onPrimary = SqueezeTokens.AccentInk,
    secondary = SqueezeTokens.PastelSky,
    onSecondary = SqueezeTokens.Ink,
    background = SqueezeTokens.Paper,
    onBackground = SqueezeTokens.Ink,
    surface = SqueezeTokens.Paper3,
    onSurface = SqueezeTokens.Ink,
    surfaceVariant = SqueezeTokens.Paper2,
    onSurfaceVariant = SqueezeTokens.Muted,
    outline = SqueezeTokens.Rule,
    error = SqueezeTokens.Danger,
    onError = SqueezeTokens.AccentInk,
)

private val SqueezeTypography = Typography(
    headlineMedium = TextStyle(
        fontWeight = FontWeight.ExtraBold,
        fontSize = 26.sp,
        lineHeight = 29.sp,
        letterSpacing = (-0.5).sp,
    ),
    headlineSmall = TextStyle(
        fontWeight = FontWeight.ExtraBold,
        fontSize = 21.sp,
        lineHeight = 24.sp,
        letterSpacing = (-0.4).sp,
    ),
    titleMedium = TextStyle(
        fontWeight = FontWeight.Bold,
        fontSize = 17.sp,
        lineHeight = 22.sp,
    ),
    bodyLarge = TextStyle(
        fontWeight = FontWeight.Medium,
        fontSize = 16.sp,
        lineHeight = 23.sp,
    ),
    bodyMedium = TextStyle(
        fontWeight = FontWeight.Medium,
        fontSize = 14.sp,
        lineHeight = 20.sp,
    ),
    labelLarge = TextStyle(
        fontWeight = FontWeight.Bold,
        fontSize = 14.sp,
        lineHeight = 18.sp,
    ),
)

@Composable
fun YazhSqueezeTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = SqueezeColorScheme,
        typography = SqueezeTypography,
        content = content,
    )
}

@Composable
fun SqueezeCreamCard(
    modifier: Modifier = Modifier,
    content: @Composable ColumnScope.() -> Unit,
) {
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(SqueezeTokens.CardRadius),
        color = SqueezeTokens.Card,
        contentColor = SqueezeTokens.CardInk,
        border = BorderStroke(1.dp, SqueezeTokens.Rule),
        shadowElevation = 4.dp,
    ) {
        Column(
            modifier = Modifier.padding(18.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
            content = content,
        )
    }
}

@Composable
fun SqueezePastelCard(
    containerColor: Color,
    modifier: Modifier = Modifier,
    content: @Composable ColumnScope.() -> Unit,
) {
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(SqueezeTokens.WellRadius),
        color = containerColor,
        contentColor = SqueezeTokens.Ink,
    ) {
        Column(
            modifier = Modifier.padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
            content = content,
        )
    }
}

@Composable
fun SqueezeTile(
    modifier: Modifier = Modifier,
    sunk: Boolean = false,
    content: @Composable ColumnScope.() -> Unit,
) {
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(SqueezeTokens.CardRadius),
        color = if (sunk) SqueezeTokens.Paper2 else SqueezeTokens.Paper3,
        contentColor = SqueezeTokens.Ink,
        border = BorderStroke(1.dp, SqueezeTokens.Rule),
    ) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
            content = content,
        )
    }
}

@Composable
fun SqueezePrimaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
) {
    Button(
        onClick = onClick,
        enabled = enabled,
        modifier = modifier.defaultMinSize(minHeight = 46.dp),
        shape = RoundedCornerShape(SqueezeTokens.ControlRadius),
        colors = ButtonDefaults.buttonColors(
            containerColor = SqueezeTokens.Accent,
            contentColor = SqueezeTokens.AccentInk,
        ),
    ) {
        Text(text, style = MaterialTheme.typography.labelLarge)
    }
}

@Composable
fun SqueezeOutlineButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    onCreamCard: Boolean = false,
    tint: Color? = null,
) {
    val strokeColor = tint ?: SqueezeTokens.Ink
    OutlinedButton(
        onClick = onClick,
        modifier = modifier.defaultMinSize(minHeight = 44.dp),
        shape = RoundedCornerShape(SqueezeTokens.ControlRadius),
        border = BorderStroke(1.5.dp, strokeColor),
        colors = ButtonDefaults.outlinedButtonColors(contentColor = strokeColor),
    ) {
        Text(text, style = MaterialTheme.typography.labelLarge)
    }
}

@Composable
fun SqueezeStatBlock(value: String, label: String, modifier: Modifier = Modifier) {
    Column(modifier = modifier) {
        Text(
            text = value,
            style = MaterialTheme.typography.headlineSmall.copy(fontFeatureSettings = "tnum"),
            color = SqueezeTokens.CardInk,
        )
        Text(
            text = label,
            style = MaterialTheme.typography.bodyMedium,
            color = SqueezeTokens.CardMuted,
        )
    }
}

@Composable
fun BentoPopBanner(
    message: String?,
    isError: Boolean,
    onDismiss: () -> Unit,
    modifier: Modifier = Modifier,
) {
    LaunchedEffect(message) {
        if (!message.isNullOrBlank()) {
            kotlinx.coroutines.delay(3500L)
            onDismiss()
        }
    }
    AnimatedVisibility(
        visible = !message.isNullOrBlank(),
        enter = slideInVertically(initialOffsetY = { it / 2 }) + fadeIn(),
        exit = slideOutVertically(targetOffsetY = { it / 2 }) + fadeOut(),
        modifier = modifier,
    ) {
        Surface(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp),
            shape = RoundedCornerShape(999.dp),
            color = if (isError) SqueezeTokens.PastelRose else SqueezeTokens.PastelMint,
            border = BorderStroke(1.5.dp, if (isError) SqueezeTokens.Danger else SqueezeTokens.Success),
            shadowElevation = 6.dp,
        ) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Text(
                    text = message.orEmpty(),
                    style = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.Bold),
                    color = if (isError) SqueezeTokens.Danger else SqueezeTokens.Success,
                    modifier = Modifier.weight(1f),
                )
                TextButton(onClick = onDismiss, contentPadding = PaddingValues(horizontal = 6.dp)) {
                    Text("Close", color = SqueezeTokens.Ink)
                }
            }
        }
    }
}

@Composable
fun BentoWeekStrip(
    weekDays: List<WeekDayStatusDto>,
    modifier: Modifier = Modifier,
    onPrevWeek: (() -> Unit)? = null,
    onNextWeek: (() -> Unit)? = null,
) {
    var selectedDate by remember(weekDays) {
        mutableStateOf(
            weekDays.firstOrNull { it.isToday }?.date ?: weekDays.firstOrNull()?.date
        )
    }
    val chosenDay = weekDays.firstOrNull { it.date == selectedDate } ?: weekDays.firstOrNull()

    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(SqueezeTokens.WellRadius),
        color = SqueezeTokens.Paper3,
        border = BorderStroke(1.dp, SqueezeTokens.Rule),
    ) {
        Column(modifier = Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 10.dp)) {
            if (onPrevWeek != null || onNextWeek != null) {
                Row(
                    modifier = Modifier.fillMaxWidth().padding(bottom = 6.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    TextButton(onClick = { onPrevWeek?.invoke() }, contentPadding = PaddingValues(horizontal = 8.dp)) {
                        Text("< Prev", color = SqueezeTokens.Ink)
                    }
                    val rangeLabel = if (weekDays.size >= 7) "${weekDays.first().date.drop(5)} to ${weekDays.last().date.drop(5)}" else "This Week"
                    Text(rangeLabel, style = MaterialTheme.typography.bodyMedium, color = SqueezeTokens.Muted)
                    TextButton(onClick = { onNextWeek?.invoke() }, contentPadding = PaddingValues(horizontal = 8.dp)) {
                        Text("Next >", color = SqueezeTokens.Ink)
                    }
                }
            }
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                weekDays.forEach { d ->
                    val dayNum = d.date.split("-").lastOrNull().orEmpty()
                    val isSelected = d.date == selectedDate
                    Column(
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(4.dp),
                        modifier = Modifier
                            .clip(RoundedCornerShape(12.dp))
                            .clickable { selectedDate = d.date }
                            .padding(2.dp),
                    ) {
                        Text(d.label, style = MaterialTheme.typography.bodyMedium, color = SqueezeTokens.Muted)
                        Box(
                            contentAlignment = Alignment.Center,
                            modifier = Modifier
                                .size(32.dp)
                                .clip(CircleShape)
                                .background(if (d.completed) SqueezeTokens.Accent else SqueezeTokens.Paper2)
                                .then(
                                    if (isSelected) Modifier.border(2.5.dp, SqueezeTokens.Ink, CircleShape)
                                    else if (d.isToday) Modifier.border(1.5.dp, SqueezeTokens.AccentPressed, CircleShape)
                                    else Modifier
                                ),
                        ) {
                            Text(
                                text = dayNum,
                                style = MaterialTheme.typography.bodyMedium.copy(
                                    fontWeight = FontWeight.Bold,
                                    fontFeatureSettings = "tnum",
                                ),
                                color = if (d.completed) SqueezeTokens.AccentInk else SqueezeTokens.Ink,
                            )
                        }
                    }
                }
            }
            chosenDay?.let { day ->
                val detailText = day.summary.ifBlank { "No activity logged" }
                Surface(
                    modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                    shape = RoundedCornerShape(999.dp),
                    color = SqueezeTokens.Paper,
                ) {
                    Text(
                        text = "${day.date}: $detailText",
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                        style = MaterialTheme.typography.bodyMedium,
                        color = SqueezeTokens.Ink,
                    )
                }
            }
        }
    }
}

@Composable
fun BentoGoalGauge(percent: Int, subtitle: String, modifier: Modifier = Modifier) {
    val clamped = percent.coerceIn(0, 100)
    SqueezePastelCard(containerColor = SqueezeTokens.PastelSky, modifier = modifier) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column {
                Text(
                    text = "$clamped%",
                    style = MaterialTheme.typography.headlineMedium.copy(fontFeatureSettings = "tnum"),
                    color = SqueezeTokens.Ink,
                )
                Text(subtitle, style = MaterialTheme.typography.bodyMedium, color = SqueezeTokens.Ink)
            }
            Canvas(modifier = Modifier.size(width = 110.dp, height = 62.dp)) {
                val stroke = 14.dp.toPx()
                val arcSize = Size(size.width - stroke, (size.width - stroke))
                val topLeft = Offset(stroke / 2f, size.height - arcSize.height / 2f - stroke / 4f)
                drawArc(
                    color = SqueezeTokens.Paper3,
                    startAngle = 180f,
                    sweepAngle = 180f,
                    useCenter = false,
                    topLeft = topLeft,
                    size = arcSize,
                    style = Stroke(width = stroke, cap = StrokeCap.Round),
                )
                drawArc(
                    color = SqueezeTokens.Accent,
                    startAngle = 180f,
                    sweepAngle = 180f * (clamped / 100f),
                    useCenter = false,
                    topLeft = topLeft,
                    size = arcSize,
                    style = Stroke(width = stroke, cap = StrokeCap.Round),
                )
            }
        }
    }
}

@Composable
fun BentoLeaderboardPodium(entries: List<LeaderboardEntryDto>, modifier: Modifier = Modifier) {
    if (entries.isEmpty()) {
        SqueezeTile(modifier = modifier) {
            Text("Family Podium", style = MaterialTheme.typography.titleMedium)
            Text("Complete a task or mood check-in to rank.", color = SqueezeTokens.Muted)
        }
        return
    }
    SqueezeTile(modifier = modifier) {
        Text("Family Leaderboard", style = MaterialTheme.typography.titleMedium)
        val first = entries.getOrNull(0)
        val second = entries.getOrNull(1)
        val third = entries.getOrNull(2)
        Row(
            modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.Bottom,
        ) {
            listOfNotNull(
                second?.let { Triple(it, SqueezeTokens.PastelSky, 84.dp) },
                first?.let { Triple(it, SqueezeTokens.Accent, 108.dp) },
                third?.let { Triple(it, SqueezeTokens.PastelYellow, 70.dp) },
            ).forEach { (entry, bg, height) ->
                Surface(
                    modifier = Modifier.weight(1f).height(height),
                    shape = RoundedCornerShape(topStart = 18.dp, topEnd = 18.dp, bottomStart = 8.dp, bottomEnd = 8.dp),
                    color = bg,
                    contentColor = if (entry.rank == 1) SqueezeTokens.AccentInk else SqueezeTokens.Ink,
                ) {
                    Column(
                        modifier = Modifier.fillMaxSize().padding(8.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.Center,
                    ) {
                        Text(
                            "#${entry.rank}",
                            style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.ExtraBold),
                        )
                        Text(entry.name, maxLines = 1, style = MaterialTheme.typography.bodyMedium)
                        Text(
                            "${entry.pointsBalance} pts",
                            style = MaterialTheme.typography.bodyMedium.copy(fontFeatureSettings = "tnum"),
                        )
                    }
                }
            }
        }
    }
}

@Composable
fun PerfectScorerDialog(pointsAwarded: Int, subtitle: String, onDismiss: () -> Unit) {
    Dialog(onDismissRequest = onDismiss) {
        SqueezeCreamCard {
            Column(
                modifier = Modifier.fillMaxWidth(),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Image(
                    painter = painterResource(id = R.drawable.trophy_kid),
                    contentDescription = "Perfect Scorer Trophy",
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.size(132.dp).clip(RoundedCornerShape(22.dp)),
                )
                Text("Perfect Scorer", style = MaterialTheme.typography.headlineSmall)
                Text(subtitle, style = MaterialTheme.typography.bodyMedium, color = SqueezeTokens.Muted)
                Surface(
                    shape = RoundedCornerShape(999.dp),
                    color = SqueezeTokens.PastelYellow,
                ) {
                    Text(
                        "+$pointsAwarded coins earned",
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp),
                        style = MaterialTheme.typography.labelLarge,
                        color = SqueezeTokens.Ink,
                    )
                }
                SqueezePrimaryButton(
                    text = "Next Mission",
                    modifier = Modifier.fillMaxWidth(),
                    onClick = onDismiss,
                )
            }
        }
    }
}
