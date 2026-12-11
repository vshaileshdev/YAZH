package com.yazh.parent.ui

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color as AndroidColor
import android.os.Bundle
import com.google.zxing.BarcodeFormat
import com.google.zxing.qrcode.QRCodeWriter
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.yazh.parent.data.ParentSessionStore
import com.yazh.shared.R
import com.yazh.shared.model.*
import com.yazh.shared.ui.*
import kotlinx.coroutines.launch

class ParentMainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val store = ParentSessionStore(this)
        setContent {
            YazhSqueezeTheme {
                ParentAppRoot(store)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ParentAppRoot(store: ParentSessionStore) {
    val scope = rememberCoroutineScope()
    var loggedIn by remember { mutableStateOf(!store.accessToken.isNullOrBlank()) }
    var serverUrl by remember { mutableStateOf(store.baseUrl) }
    var email by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var mfaCodeInput by remember { mutableStateOf("") }
    var displayName by remember { mutableStateOf("Parent") }
    var isRegisterMode by remember { mutableStateOf(false) }
    var statusMessage by remember { mutableStateOf("") }
    var statusIsError by remember { mutableStateOf(false) }
    var isLoading by remember { mutableStateOf(false) }
    var weekOffset by remember { mutableIntStateOf(0) }

    fun showNotice(msg: String, isError: Boolean = false) {
        statusMessage = msg
        statusIsError = isError
    }

    var mfaSetupSecret by remember { mutableStateOf<String?>(null) }
    var mfaVerifyInput by remember { mutableStateOf("") }
    var loadedEvidenceImages by remember { mutableStateOf<Map<String, ImageBitmap>>(emptyMap()) }

    var children by remember { mutableStateOf<List<ChildDto>>(emptyList()) }
    var selectedChild by remember { mutableStateOf<ChildDto?>(null) }
    var overview by remember { mutableStateOf<ChildOverviewDto?>(null) }
    var apps by remember { mutableStateOf<List<RestrictedAppDto>>(emptyList()) }
    var tasks by remember { mutableStateOf<List<TaskDto>>(emptyList()) }
    var alerts by remember { mutableStateOf<List<SafetyEventDto>>(emptyList()) }
    var notifications by remember { mutableStateOf<List<ParentNotificationDto>>(emptyList()) }
    var unreadNotifs by remember { mutableIntStateOf(0) }
    var pendingSubs by remember { mutableStateOf<List<PendingSubmissionItem>>(emptyList()) }
    var rewardRule by remember { mutableStateOf<RewardRuleDto?>(null) }
    var weeklyReport by remember { mutableStateOf<WeeklyReportResponse?>(null) }
    var familyMembers by remember { mutableStateOf<List<FamilyMemberResponse>>(emptyList()) }
    var coParentEmail by remember { mutableStateOf("") }
    var gamification by remember { mutableStateOf<GamificationResponseDto?>(null) }
    var leaderboard by remember { mutableStateOf<List<LeaderboardEntryDto>>(emptyList()) }

    var dailyMaxInput by remember { mutableStateOf("60") }
    var pointsPerMinInput by remember { mutableStateOf("2.0") }
    var bedtimeStartInput by remember { mutableStateOf("21:00:00") }
    var bedtimeEndInput by remember { mutableStateOf("07:00:00") }
    var pairingCode by remember { mutableStateOf<String?>(null) }
    var pairingQrBitmap by remember { mutableStateOf<ImageBitmap?>(null) }
    var activeTab by remember { mutableIntStateOf(0) }

    var newChildName by remember { mutableStateOf("") }
    var newTaskTitle by remember { mutableStateOf("") }
    var newTaskQuestion by remember { mutableStateOf("") }
    var newTaskAnswer by remember { mutableStateOf("") }

    suspend fun loadChildDetails(child: ChildDto) {
        isLoading = true
        val api = store.createApiClient()
        runCatching {
            overview = api.getChildOverview(child.id)
            apps = api.getRestrictedApps(child.id)
            tasks = api.listTasks(child.id)
            alerts = api.listSafetyEvents(child.id)
            runCatching {
                val nr = api.listParentNotifications()
                notifications = nr.notifications
                unreadNotifs = nr.unreadCount
            }
            pendingSubs = api.listPendingSubmissions(child.id)
            weeklyReport = api.getWeeklyReport(child.id)
            familyMembers = api.listFamilyMembers(child.id)
            gamification = runCatching { api.getGamification(child.id, weekOffset) }.getOrNull()
            leaderboard = runCatching { api.getLeaderboard(child.id) }.getOrNull() ?: emptyList()
            val rule = api.getRewardRules(child.id)
            rewardRule = rule
            dailyMaxInput = rule.dailyMaxMinutes.toString()
            pointsPerMinInput = rule.pointsPerMinute.toString()
            bedtimeStartInput = rule.bedtimeStart
            bedtimeEndInput = rule.bedtimeEnd
        }.onFailure {
            showNotice(it.message ?: "Failed to load child details", isError = true)
        }
        isLoading = false
    }

    suspend fun loadDashboard() {
        isLoading = true
        val api = store.createApiClient()
        runCatching {
            children = api.listChildren()
            val target = selectedChild?.let { sel -> children.firstOrNull { it.id == sel.id } } ?: children.firstOrNull()
            selectedChild = target
            if (target != null) loadChildDetails(target)
        }.onFailure {
            showNotice(it.message ?: "Error loading dashboard", isError = true)
        }
        isLoading = false
    }

    LaunchedEffect(loggedIn) {
        if (loggedIn) loadDashboard()
    }

    Scaffold(
        containerColor = SqueezeTokens.Paper,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = SqueezeTokens.Paper3,
                    titleContentColor = SqueezeTokens.Ink,
                ),
                title = { Text("YAZH Parent", style = MaterialTheme.typography.headlineSmall) },
                actions = {
                    if (loggedIn) {
                        TextButton(onClick = { scope.launch { loadDashboard() } }) {
                            Text("Refresh", color = SqueezeTokens.Accent)
                        }
                        TextButton(onClick = { store.clear(); loggedIn = false }) {
                            Text("Logout", color = SqueezeTokens.Ink)
                        }
                    }
                },
            )
        },
        bottomBar = {
            if (loggedIn && selectedChild != null) {
                NavigationBar(containerColor = SqueezeTokens.Paper3) {
                    val unreviewedAlerts = alerts.count { !it.reviewed } + unreadNotifs
                    val navItems = listOf(
                        "Control" to Icons.Rounded.Lock,
                        "Apps" to Icons.Rounded.Apps,
                        "Tasks" to Icons.Rounded.Checklist,
                        (if (unreviewedAlerts > 0) "Alerts ($unreviewedAlerts)" else "Alerts") to Icons.Rounded.Warning,
                        "Reports" to Icons.Rounded.BarChart,
                    )
                    navItems.forEachIndexed { idx, (label, icon) ->
                        NavigationBarItem(
                            selected = activeTab == idx,
                            onClick = { activeTab = idx },
                            icon = { Icon(icon, contentDescription = null) },
                            label = { Text(label) },
                        )
                    }
                }
            }
        },
    ) { padding ->
        Box(modifier = Modifier.fillMaxSize().padding(padding)) {
        Column(
            modifier = Modifier.fillMaxSize().padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (isLoading) {
                LinearProgressIndicator(modifier = Modifier.fillMaxWidth(), color = SqueezeTokens.Accent)
            }

            if (!loggedIn) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    SqueezePastelCard(containerColor = SqueezeTokens.PastelSky, modifier = Modifier.weight(1f)) {
                        Text("YAZH FAMILY", style = MaterialTheme.typography.titleMedium)
                        Image(
                            painter = painterResource(id = R.drawable.quiz_kid),
                            contentDescription = "Kids learning",
                            contentScale = ContentScale.Crop,
                            modifier = Modifier.fillMaxWidth().height(84.dp).clip(RoundedCornerShape(14.dp)),
                        )
                    }
                    SqueezePastelCard(containerColor = SqueezeTokens.PastelPeach, modifier = Modifier.weight(1f)) {
                        Text("REWARDS", style = MaterialTheme.typography.titleMedium)
                        Image(
                            painter = painterResource(id = R.drawable.trophy_kid),
                            contentDescription = "Trophy rewards",
                            contentScale = ContentScale.Crop,
                            modifier = Modifier.fillMaxWidth().height(84.dp).clip(RoundedCornerShape(14.dp)),
                        )
                    }
                }
                SqueezeCreamCard {
                    Text(
                        if (isRegisterMode) "Create parent account" else "Parent sign in",
                        style = MaterialTheme.typography.headlineSmall,
                        color = SqueezeTokens.CardInk,
                    )
                    OutlinedTextField(
                        value = serverUrl,
                        onValueChange = { serverUrl = it; store.baseUrl = it },
                        label = { Text("Backend URL") },
                        modifier = Modifier.fillMaxWidth(),
                        colors = OutlinedTextFieldDefaults.colors(focusedTextColor = SqueezeTokens.CardInk, unfocusedTextColor = SqueezeTokens.CardInk),
                    )
                    if (isRegisterMode) {
                        OutlinedTextField(
                            value = displayName,
                            onValueChange = { displayName = it },
                            label = { Text("Your name") },
                            modifier = Modifier.fillMaxWidth(),
                            colors = OutlinedTextFieldDefaults.colors(focusedTextColor = SqueezeTokens.CardInk, unfocusedTextColor = SqueezeTokens.CardInk),
                        )
                    }
                    OutlinedTextField(
                        value = email,
                        onValueChange = { email = it },
                        label = { Text("Email") },
                        modifier = Modifier.fillMaxWidth(),
                        colors = OutlinedTextFieldDefaults.colors(focusedTextColor = SqueezeTokens.CardInk, unfocusedTextColor = SqueezeTokens.CardInk),
                    )
                    OutlinedTextField(
                        value = password,
                        onValueChange = { password = it },
                        label = { Text("Password (8+ chars)") },
                        visualTransformation = PasswordVisualTransformation(),
                        modifier = Modifier.fillMaxWidth(),
                        colors = OutlinedTextFieldDefaults.colors(focusedTextColor = SqueezeTokens.CardInk, unfocusedTextColor = SqueezeTokens.CardInk),
                    )
                    if (!isRegisterMode) {
                        OutlinedTextField(
                            value = mfaCodeInput,
                            onValueChange = { mfaCodeInput = it },
                            label = { Text("2FA code (if enabled)") },
                            modifier = Modifier.fillMaxWidth(),
                            colors = OutlinedTextFieldDefaults.colors(focusedTextColor = SqueezeTokens.CardInk, unfocusedTextColor = SqueezeTokens.CardInk),
                        )
                    }
                    SqueezePrimaryButton(
                        text = if (isRegisterMode) "Create Parent Account" else "Sign In",
                        modifier = Modifier.fillMaxWidth(),
                        onClick = {
                            scope.launch {
                                store.baseUrl = serverUrl
                                val api = store.createApiClient()
                                runCatching {
                                    val tokens = if (isRegisterMode) {
                                        api.registerParent(ParentRegisterRequest(email, password, displayName))
                                    } else {
                                        api.loginParent(
                                            ParentLoginRequest(
                                                email = email,
                                                password = password,
                                                mfaCode = mfaCodeInput.trim().ifBlank { null },
                                            )
                                        )
                                    }
                                    store.accessToken = tokens.accessToken
                                    store.refreshToken = tokens.refreshToken
                                    loggedIn = true
                                    statusMessage = ""
                                }.onFailure {
                                    showNotice("Auth error: ${it.message}", isError = true)
                                }
                            }
                        },
                    )
                    TextButton(onClick = { isRegisterMode = !isRegisterMode }) {
                        Text(
                            if (isRegisterMode) "Already have an account? Sign In" else "New parent? Register",
                            color = SqueezeTokens.CardInk,
                        )
                    }
                }
            } else if (selectedChild == null) {
                SqueezeCreamCard {
                    Text("Add your first child", style = MaterialTheme.typography.headlineSmall, color = SqueezeTokens.CardInk)
                    Text(
                        "Create a profile to generate a 6-character pairing code for your child's phone.",
                        color = SqueezeTokens.CardMuted,
                    )
                    OutlinedTextField(
                        value = newChildName,
                        onValueChange = { newChildName = it },
                        label = { Text("Child name (e.g. Meera)") },
                        modifier = Modifier.fillMaxWidth(),
                        colors = OutlinedTextFieldDefaults.colors(focusedTextColor = SqueezeTokens.CardInk, unfocusedTextColor = SqueezeTokens.CardInk),
                    )
                    SqueezePrimaryButton(
                        text = "Create Child Profile",
                        modifier = Modifier.fillMaxWidth(),
                        onClick = {
                            scope.launch {
                                runCatching {
                                    store.createApiClient().createChild(
                                        ChildCreateRequest(displayName = newChildName.ifBlank { "Child" }, birthYear = 2016)
                                    )
                                    newChildName = ""
                                    loadDashboard()
                                }.onFailure { showNotice(it.message ?: "Error", isError = true) }
                            }
                        },
                    )
                }
            } else {
                val child = selectedChild!!
                // Multi-child selector strip
                if (children.size > 1) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        children.forEach { c ->
                            FilterChip(
                                selected = c.id == child.id,
                                onClick = {
                                    selectedChild = c
                                    scope.launch { loadChildDetails(c) }
                                },
                                label = { Text(c.displayName) },
                            )
                        }
                    }
                }

                when (activeTab) {
                    0 -> {
                        Column(
                            modifier = Modifier.verticalScroll(rememberScrollState()),
                            verticalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            gamification?.let { g ->
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                                ) {
                                    SqueezePastelCard(containerColor = SqueezeTokens.PastelYellow, modifier = Modifier.weight(1f)) {
                                        Text("${g.pointsBalance}", style = MaterialTheme.typography.headlineSmall)
                                        Text("Coins ($${"%.2f".format(g.allowanceUsd)})", style = MaterialTheme.typography.bodyMedium)
                                    }
                                    SqueezePastelCard(containerColor = SqueezeTokens.PastelMint, modifier = Modifier.weight(1f)) {
                                        Text("${g.currentStreak}d", style = MaterialTheme.typography.headlineSmall)
                                        Text("Streak (best ${g.longestStreak}d)", style = MaterialTheme.typography.bodyMedium)
                                    }
                                }
                                if (g.weekDays.isNotEmpty()) {
                                    BentoWeekStrip(
                                        weekDays = g.weekDays,
                                        onPrevWeek = {
                                            weekOffset = (weekOffset - 1).coerceAtLeast(-12)
                                            scope.launch { loadChildDetails(child) }
                                        },
                                        onNextWeek = {
                                            weekOffset = (weekOffset + 1).coerceAtMost(4)
                                            scope.launch { loadChildDetails(child) }
                                        },
                                    )
                                }
                                BentoGoalGauge(
                                    percent = g.dailyGoalPct,
                                    subtitle = "Today's mood: ${g.todayMood ?: "Not logged yet"}",
                                )
                            }
                            overview?.let { ov ->
                            SqueezeCreamCard {
                                Text(ov.child.displayName, style = MaterialTheme.typography.headlineSmall, color = SqueezeTokens.CardInk)
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                ) {
                                    SqueezeStatBlock("${ov.pointsBalance}", "Points")
                                    SqueezeStatBlock("${ov.tasksCompletedToday}/${ov.tasksTotalToday}", "Tasks")
                                    SqueezeStatBlock("${ov.unlockedMinutesToday}m", "Unlocked")
                                }
                                Text(
                                    text = if (ov.forceLocked) "Device status: Locked by parent" else "Device status: Guarded",
                                    color = if (ov.forceLocked) SqueezeTokens.Danger else SqueezeTokens.Success,
                                    style = MaterialTheme.typography.labelLarge,
                                )
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    SqueezePrimaryButton(
                                        text = if (ov.forceLocked) "Unfreeze Phone" else "Lock Phone Now",
                                        modifier = Modifier.weight(1f),
                                        onClick = {
                                            scope.launch {
                                                store.createApiClient().remoteLock(child.id, !ov.forceLocked)
                                                statusMessage = if (!ov.forceLocked) "Child device locked" else "Lock released"
                                                loadChildDetails(child)
                                            }
                                        },
                                    )
                                    SqueezeOutlineButton(
                                        text = "+15m Bonus",
                                        onCreamCard = true,
                                        onClick = {
                                            scope.launch {
                                                store.createApiClient().bonusUnlock(child.id, 15)
                                                statusMessage = "Granted +15 bonus minutes"
                                                loadChildDetails(child)
                                            }
                                        },
                                    )
                                }
                            }
                        }

                        SqueezeTile {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text("Device pairing", style = MaterialTheme.typography.titleMedium)
                                SqueezeOutlineButton("Generate QR & Code", onClick = {
                                    scope.launch {
                                        runCatching {
                                            val resp = store.createApiClient().createPairingCode(child.id)
                                            pairingCode = resp.code
                                            val payload = resp.qrPayload.ifBlank { "yazh://pair?code=${resp.code}" }
                                            pairingQrBitmap = renderQrBitmap(payload)
                                        }.onFailure {
                                            showNotice("Pairing code failed: ${it.message}", isError = true)
                                        }
                                    }
                                })
                            }
                            pairingCode?.let {
                                Text("Code for child phone: $it", style = MaterialTheme.typography.headlineSmall, color = SqueezeTokens.Accent)
                                Text("Scan this QR code from the Child App or enter the 6-char code.", color = SqueezeTokens.Muted)
                            }
                            pairingQrBitmap?.let { qrBmp ->
                                Image(
                                    bitmap = qrBmp,
                                    contentDescription = "Pairing QR Code",
                                    modifier = Modifier.size(190.dp).padding(top = 6.dp),
                                )
                            }
                        }

                        rewardRule?.let {
                            SqueezeTile {
                                Text("Reward and bedtime rules", style = MaterialTheme.typography.titleMedium)
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    OutlinedTextField(
                                        value = pointsPerMinInput,
                                        onValueChange = { pointsPerMinInput = it },
                                        label = { Text("Pts/Min") },
                                        modifier = Modifier.weight(1f),
                                    )
                                    OutlinedTextField(
                                        value = dailyMaxInput,
                                        onValueChange = { dailyMaxInput = it },
                                        label = { Text("Daily Max") },
                                        modifier = Modifier.weight(1f),
                                    )
                                }
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    OutlinedTextField(
                                        value = bedtimeStartInput,
                                        onValueChange = { bedtimeStartInput = it },
                                        label = { Text("Bed Start") },
                                        modifier = Modifier.weight(1f),
                                    )
                                    OutlinedTextField(
                                        value = bedtimeEndInput,
                                        onValueChange = { bedtimeEndInput = it },
                                        label = { Text("Bed End") },
                                        modifier = Modifier.weight(1f),
                                    )
                                }
                                SqueezePrimaryButton("Save Rules", onClick = {
                                    scope.launch {
                                        runCatching {
                                            rewardRule = store.createApiClient().updateRewardRules(
                                                child.id,
                                                RewardRuleUpdateRequest(
                                                    pointsPerMinute = pointsPerMinInput.toDoubleOrNull(),
                                                    dailyMaxMinutes = dailyMaxInput.toIntOrNull(),
                                                    bedtimeStart = bedtimeStartInput.trim().ifBlank { null },
                                                    bedtimeEnd = bedtimeEndInput.trim().ifBlank { null },
                                                ),
                                            )
                                            statusMessage = "Rules saved"
                                        }.onFailure { showNotice(it.message ?: "Failed to update rules", isError = true) }
                                    }
                                })
                            }
                        }
                        }
                    }

                    1 -> {
                        if (apps.isEmpty()) {
                            SqueezeTile {
                                Text("No apps synced yet", style = MaterialTheme.typography.titleMedium)
                                Text("Installed apps will appear after the child phone sends its first heartbeat.", color = SqueezeTokens.Muted)
                            }
                        } else {
                            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                items(apps) { app ->
                                    SqueezeTile {
                                        Row(
                                            modifier = Modifier.fillMaxWidth(),
                                            horizontalArrangement = Arrangement.SpaceBetween,
                                            verticalAlignment = Alignment.CenterVertically,
                                        ) {
                                            Column(modifier = Modifier.weight(1f)) {
                                                Text(app.appLabel.ifBlank { app.packageName }, style = MaterialTheme.typography.titleMedium)
                                                Text(app.packageName, color = SqueezeTokens.Muted, style = MaterialTheme.typography.bodyMedium)
                                            }
                                            val nextPolicy = when (app.policy) {
                                                "always_allowed" -> "earn_to_unlock"
                                                "earn_to_unlock" -> "always_locked"
                                                else -> "always_allowed"
                                            }
                                            SqueezeOutlineButton(app.policy, onClick = {
                                                scope.launch {
                                                    val updated = apps.map {
                                                        if (it.packageName == app.packageName) it.copy(policy = nextPolicy) else it
                                                    }
                                                    apps = store.createApiClient().updateRestrictedApps(child.id, updated)
                                                    statusMessage = "Updated ${app.appLabel} to $nextPolicy"
                                                }
                                            })
                                        }
                                    }
                                }
                            }
                        }
                    }

                    2 -> {
                        LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            item {
                                SqueezeTile {
                                    Text("Create or generate tasks", style = MaterialTheme.typography.titleMedium)
                                    OutlinedTextField(
                                        value = newTaskTitle,
                                        onValueChange = { newTaskTitle = it },
                                        label = { Text("Task title") },
                                        modifier = Modifier.fillMaxWidth(),
                                    )
                                    OutlinedTextField(
                                        value = newTaskQuestion,
                                        onValueChange = { newTaskQuestion = it },
                                        label = { Text("Quiz question (optional)") },
                                        modifier = Modifier.fillMaxWidth(),
                                    )
                                    OutlinedTextField(
                                        value = newTaskAnswer,
                                        onValueChange = { newTaskAnswer = it },
                                        label = { Text("Expected answer (optional)") },
                                        modifier = Modifier.fillMaxWidth(),
                                    )
                                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                        SqueezePrimaryButton("Assign Task", modifier = Modifier.weight(1f), onClick = {
                                            scope.launch {
                                                val questions = if (newTaskQuestion.isNotBlank() && newTaskAnswer.isNotBlank()) {
                                                    listOf(QuizQuestionCreate(newTaskQuestion, correctAnswer = newTaskAnswer))
                                                } else emptyList()
                                                store.createApiClient().createTask(
                                                    child.id,
                                                    TaskCreateRequest(
                                                        title = newTaskTitle.ifBlank { "Daily Reading" },
                                                        verificationType = if (questions.isNotEmpty()) "auto" else "parent",
                                                        points = 15,
                                                        questions = questions,
                                                    )
                                                )
                                                newTaskTitle = ""; newTaskQuestion = ""; newTaskAnswer = ""
                                                loadChildDetails(child)
                                                statusMessage = "Task assigned"
                                            }
                                        })
                                        SqueezeOutlineButton("AI Plan", onClick = {
                                            scope.launch {
                                                store.createApiClient().generateAiPlan(child.id)
                                                loadChildDetails(child)
                                                statusMessage = "AI daily plan proposed"
                                            }
                                        })
                                    }
                                    if (tasks.any { it.status == "proposed" }) {
                                        SqueezePrimaryButton("Approve All Proposed AI Tasks", modifier = Modifier.fillMaxWidth(), onClick = {
                                            scope.launch {
                                                store.createApiClient().approveAiPlan(child.id)
                                                loadChildDetails(child)
                                                statusMessage = "Approved AI plan"
                                            }
                                        })
                                    }
                                }
                            }

                            if (pendingSubs.isNotEmpty()) {
                                items(pendingSubs) { sub ->
                                    SqueezeCreamCard {
                                        Text("${sub.taskTitle} (+${sub.points} pts)", style = MaterialTheme.typography.titleMedium, color = SqueezeTokens.CardInk)
                                        Text("Evidence (${sub.evidenceType}): ${sub.evidenceRef}", color = SqueezeTokens.CardMuted)
                                        if (sub.evidenceType == "photo" && sub.evidenceRef.endsWith(".enc")) {
                                            val bmp = loadedEvidenceImages[sub.submissionId]
                                            if (bmp != null) {
                                                Image(
                                                    bitmap = bmp,
                                                    contentDescription = "Task Proof",
                                                    modifier = Modifier.fillMaxWidth().height(160.dp),
                                                )
                                            } else {
                                                SqueezeOutlineButton("Decrypt & View Photo", onCreamCard = true, onClick = {
                                                    scope.launch {
                                                        runCatching {
                                                            val bytes = store.createApiClient().downloadEvidenceBytes(sub.taskId, sub.evidenceRef)
                                                            val decoded = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                                                            if (decoded != null) {
                                                                loadedEvidenceImages = loadedEvidenceImages + (sub.submissionId to decoded.asImageBitmap())
                                                            }
                                                        }.onFailure { showNotice("Load photo failed: ${it.message}", isError = true) }
                                                    }
                                                })
                                            }
                                        }
                                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                            SqueezePrimaryButton("Approve", modifier = Modifier.weight(1f), onClick = {
                                                scope.launch {
                                                    store.createApiClient().decideSubmission(sub.submissionId, "approved")
                                                    statusMessage = "Approved ${sub.taskTitle}"
                                                    loadChildDetails(child)
                                                }
                                            })
                                            SqueezeOutlineButton("Reject", onCreamCard = true, onClick = {
                                                scope.launch {
                                                    store.createApiClient().decideSubmission(sub.submissionId, "rejected")
                                                    statusMessage = "Rejected ${sub.taskTitle}"
                                                    loadChildDetails(child)
                                                }
                                            })
                                        }
                                    }
                                }
                            }

                            items(tasks) { t ->
                                SqueezeTile {
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Column(modifier = Modifier.weight(1f)) {
                                            Text("${t.title} (+${t.points} pts)", style = MaterialTheme.typography.titleMedium)
                                            Text("${t.source} · ${t.status}", color = SqueezeTokens.Muted)
                                        }
                                        TextButton(onClick = {
                                            scope.launch {
                                                store.createApiClient().deleteTask(t.id)
                                                loadChildDetails(child)
                                            }
                                        }) { Text("Delete", color = SqueezeTokens.Accent) }
                                    }
                                }
                            }
                        }
                    }

                    3 -> {
                        LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            if (notifications.isNotEmpty()) {
                                item {
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Text("Parent Notifications ($unreadNotifs unread)", style = MaterialTheme.typography.titleMedium)
                                        TextButton(onClick = {
                                            scope.launch {
                                                runCatching { store.createApiClient().markAllNotificationsRead() }
                                                loadChildDetails(child)
                                            }
                                        }) { Text("Mark All Read") }
                                    }
                                }
                                items(notifications.take(20)) { n ->
                                    SqueezeTile(sunk = !n.isRead) {
                                        Text("${n.eventType} · ${n.title}", style = MaterialTheme.typography.titleMedium, color = SqueezeTokens.Accent)
                                        Text(n.message, style = MaterialTheme.typography.bodyMedium)
                                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                            SqueezePrimaryButton("Open", onClick = {
                                                scope.launch {
                                                    runCatching { store.createApiClient().markNotificationRead(n.id) }
                                                    activeTab = when (n.eventType) {
                                                        "task_submitted", "evidence_uploaded" -> 2
                                                        "safety_alert" -> 3
                                                        else -> 0
                                                    }
                                                    loadChildDetails(child)
                                                }
                                            })
                                            if (!n.isRead) {
                                                SqueezeOutlineButton("Mark Read", onClick = {
                                                    scope.launch {
                                                        runCatching { store.createApiClient().markNotificationRead(n.id) }
                                                        loadChildDetails(child)
                                                    }
                                                })
                                            }
                                        }
                                    }
                                }
                            }
                            if (alerts.isEmpty() && notifications.isEmpty()) {
                                item {
                                    SqueezeTile {
                                        Text("No notifications or alerts", style = MaterialTheme.typography.titleMedium)
                                        Text("Task submissions, evidence uploads, and tamper alerts appear here.", color = SqueezeTokens.Muted)
                                    }
                                }
                            } else {
                                items(alerts) { a ->
                                    SqueezeTile(sunk = !a.reviewed) {
                                        Text("${a.severity} · ${a.source}", style = MaterialTheme.typography.titleMedium, color = SqueezeTokens.Accent)
                                        Text(a.details, style = MaterialTheme.typography.bodyLarge)
                                        Text("Action: ${a.actionTaken}", color = SqueezeTokens.Muted)
                                        if (!a.reviewed) {
                                            SqueezeOutlineButton("Mark Reviewed", onClick = {
                                                scope.launch {
                                                    store.createApiClient().reviewSafetyEvent(child.id, a.id)
                                                    loadChildDetails(child)
                                                }
                                            })
                                        }
                                    }
                                }
                            }
                        }
                    }

                    4 -> {
                        LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            item { BentoLeaderboardPodium(leaderboard) }
                            gamification?.let { g ->
                                if (g.recentMoods.isNotEmpty()) {
                                    item {
                                        SqueezePastelCard(containerColor = SqueezeTokens.PastelLavender) {
                                            Text("Recent Child Mood Check-Ins", style = MaterialTheme.typography.titleMedium)
                                            g.recentMoods.take(5).forEach { m ->
                                                val noteTxt = m.note?.takeIf { it.isNotBlank() }?.let { " - $it" } ?: ""
                                                Text("${m.loggedDate}: ${m.mood}$noteTxt (+${m.pointsAwarded} pts)", style = MaterialTheme.typography.bodyMedium)
                                            }
                                        }
                                    }
                                }
                            }
                            item {
                                weeklyReport?.let { rep ->
                                    SqueezeCreamCard {
                                        Text("7-Day Summary", style = MaterialTheme.typography.headlineSmall, color = SqueezeTokens.CardInk)
                                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                            SqueezeStatBlock("${rep.tasksCompleted7d}/${rep.tasksTotal7d}", "Tasks")
                                            SqueezeStatBlock("${rep.quizAccuracyPct}%", "Quiz acc")
                                            SqueezeStatBlock("${rep.unlockedMinutes7d}m", "Unlocked")
                                        }
                                        rep.insights.firstOrNull()?.let { ins ->
                                            Text("Insight: ${ins.message}", color = SqueezeTokens.CardInk, style = MaterialTheme.typography.bodyMedium)
                                        }
                                    }
                                }
                            }
                            item {
                                SqueezeTile {
                                    Text("Privacy & Voice Consent", style = MaterialTheme.typography.titleMedium)
                                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                        SqueezeOutlineButton("Enable Voice", onClick = {
                                            scope.launch {
                                                store.createApiClient().setConsent(child.id, ConsentUpdateRequest("voice_assistant", true))
                                                statusMessage = "Voice consent enabled"
                                            }
                                        })
                                        SqueezeOutlineButton("Disable Voice", onClick = {
                                            scope.launch {
                                                store.createApiClient().setConsent(child.id, ConsentUpdateRequest("voice_assistant", false))
                                                statusMessage = "Voice consent disabled"
                                            }
                                        })
                                    }
                                }
                            }
                            item {
                                SqueezeTile {
                                    Text("Co-parent access", style = MaterialTheme.typography.titleMedium)
                                    OutlinedTextField(
                                        value = coParentEmail,
                                        onValueChange = { coParentEmail = it },
                                        label = { Text("Co-parent email") },
                                        modifier = Modifier.fillMaxWidth(),
                                    )
                                    SqueezePrimaryButton("Share Access", modifier = Modifier.fillMaxWidth(), onClick = {
                                        scope.launch {
                                            runCatching {
                                                store.createApiClient().inviteFamilyMember(
                                                    child.id,
                                                    FamilyMemberInviteRequest(coParentEmail.trim(), "manage"),
                                                )
                                                coParentEmail = ""
                                                loadChildDetails(child)
                                                statusMessage = "Co-parent added"
                                            }.onFailure { showNotice(it.message ?: "Invite failed", isError = true) }
                                        }
                                    })
                                    if (familyMembers.isNotEmpty()) {
                                        Text("Guardians: ${familyMembers.joinToString { "${it.displayName} (${it.permissionLevel})" }}", color = SqueezeTokens.Muted)
                                    }
                                }
                            }
                            item {
                                SqueezeTile(sunk = true) {
                                    Text("Parent 2FA (TOTP)", style = MaterialTheme.typography.titleMedium)
                                    SqueezeOutlineButton("Setup 2FA Secret", onClick = {
                                        scope.launch {
                                            runCatching {
                                                mfaSetupSecret = store.createApiClient().setupMfa().secret
                                            }
                                        }
                                    })
                                    mfaSetupSecret?.let { sec ->
                                        Text("Authenticator secret: $sec", color = SqueezeTokens.Accent)
                                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                            OutlinedTextField(
                                                value = mfaVerifyInput,
                                                onValueChange = { mfaVerifyInput = it },
                                                label = { Text("6-digit code") },
                                                modifier = Modifier.weight(1f),
                                            )
                                            SqueezePrimaryButton("Enable", onClick = {
                                                scope.launch {
                                                    runCatching {
                                                        store.createApiClient().verifyMfa(mfaVerifyInput.trim())
                                                        mfaSetupSecret = null
                                                        statusMessage = "Parent 2FA enabled"
                                                    }.onFailure { showNotice("Invalid 2FA code", isError = true) }
                                                }
                                            })
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
            BentoPopBanner(
                message = statusMessage.ifBlank { null },
                isError = statusIsError,
                onDismiss = { statusMessage = "" },
                modifier = Modifier.align(Alignment.BottomCenter),
            )
        }
    }
}

private fun renderQrBitmap(payload: String, sizePx: Int = 480): ImageBitmap? = runCatching {
    val matrix = QRCodeWriter().encode(payload, BarcodeFormat.QR_CODE, sizePx, sizePx)
    val bmp = Bitmap.createBitmap(sizePx, sizePx, Bitmap.Config.ARGB_8888)
    for (x in 0 until sizePx) {
        for (y in 0 until sizePx) {
            bmp.setPixel(x, y, if (matrix[x, y]) AndroidColor.BLACK else AndroidColor.WHITE)
        }
    }
    bmp.asImageBitmap()
}.getOrNull()
