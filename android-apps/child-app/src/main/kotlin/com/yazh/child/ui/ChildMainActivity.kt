package com.yazh.child.ui

import android.Manifest
import android.app.Activity
import android.app.AppOpsManager
import android.app.admin.DevicePolicyManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.media.MediaPlayer
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Process
import android.provider.Settings
import android.speech.RecognizerIntent
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.util.Base64
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.ChatBubble
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.EmojiEvents
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material.icons.rounded.Mood
import androidx.compose.material.icons.rounded.QrCodeScanner
import androidx.compose.material.icons.rounded.TaskAlt
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import com.google.mlkit.vision.barcode.BarcodeScanning
import com.google.mlkit.vision.common.InputImage
import java.io.File
import java.util.concurrent.Executors
import com.yazh.shared.R
import com.yazh.child.control.AppMonitorService
import com.yazh.child.control.ChildDeviceAdminReceiver
import com.yazh.child.data.ChildDatabase
import com.yazh.child.data.ChildSessionStore
import com.yazh.child.data.SyncQueueEntity
import com.yazh.child.sync.SyncQueueWorker
import com.yazh.shared.model.*
import com.yazh.shared.network.ApiException
import com.yazh.shared.ui.*
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.encodeToString
import java.util.Locale
import java.util.UUID

class ChildMainActivity : ComponentActivity() {
    private var tts: TextToSpeech? = null
    private var mediaPlayer: MediaPlayer? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val store = ChildSessionStore(this)
        tts = TextToSpeech(this) { status ->
            if (status == TextToSpeech.SUCCESS) {
                tts?.language = Locale.US
            }
        }
        setContent {
            YazhSqueezeTheme {
                ChildAppRoot(this, store)
            }
        }
    }

    fun speak(text: String, onDone: (() -> Unit)? = null) {
        val id = UUID.randomUUID().toString()
        if (onDone != null) {
            tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                override fun onStart(utteranceId: String?) {}
                override fun onError(utteranceId: String?) {}
                override fun onDone(utteranceId: String?) {
                    if (utteranceId == id) runOnUiThread { onDone() }
                }
            })
        } else {
            tts?.setOnUtteranceProgressListener(null)
        }
        tts?.speak(text, TextToSpeech.QUEUE_FLUSH, null, id)
    }

    fun playBase64Audio(audioBase64: String, onDone: (() -> Unit)? = null, onError: () -> Unit) {
        runCatching {
            val bytes = Base64.decode(audioBase64, Base64.DEFAULT)
            val tmpFile = File.createTempFile("yazh_voice_", ".mp3", cacheDir)
            tmpFile.writeBytes(bytes)
            mediaPlayer?.release()
            mediaPlayer = MediaPlayer().apply {
                setDataSource(tmpFile.absolutePath)
                setOnCompletionListener {
                    tmpFile.delete()
                    onDone?.invoke()
                }
                setOnErrorListener { _, _, _ ->
                    tmpFile.delete()
                    onError()
                    true
                }
                prepare()
                start()
            }
        }.onFailure {
            onError()
        }
    }

    override fun onDestroy() {
        mediaPlayer?.release()
        tts?.stop()
        tts?.shutdown()
        super.onDestroy()
    }

    fun hasUsageStatsPermission(): Boolean {
        val appOps = getSystemService(Context.APP_OPS_SERVICE) as AppOpsManager
        val mode = appOps.unsafeCheckOpNoThrow(
            AppOpsManager.OPSTR_GET_USAGE_STATS,
            Process.myUid(),
            packageName,
        )
        return mode == AppOpsManager.MODE_ALLOWED
    }

    fun startProtectionService() {
        val intent = Intent(this, AppMonitorService::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            startForegroundService(intent)
        } else {
            startService(intent)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ChildAppRoot(activity: ChildMainActivity, store: ChildSessionStore) {
    val scope = rememberCoroutineScope()
    var pairedChildId by remember { mutableStateOf(store.childId) }
    var serverUrl by remember { mutableStateOf(store.baseUrl) }
    var pairingCode by remember { mutableStateOf("") }
    var statusMessage by remember { mutableStateOf("") }
    var statusIsError by remember { mutableStateOf(false) }
    var isLoading by remember { mutableStateOf(false) }

    var tasks by remember { mutableStateOf<List<TaskDto>>(emptyList()) }
    var ledger by remember { mutableStateOf<List<PointLedgerItem>>(emptyList()) }
    var answerInputs by remember { mutableStateOf<Map<String, String>>(emptyMap()) }
    var activeTimerTaskId by remember { mutableStateOf<String?>(null) }
    var timerSecondsElapsed by remember { mutableIntStateOf(0) }
    var photoUploadTaskId by remember { mutableStateOf<String?>(null) }
    var uploadedEvidenceRefs by remember { mutableStateOf<Map<String, String>>(emptyMap()) }
    var liveSteps by remember { mutableIntStateOf(0) }
    var activeGrants by remember { mutableStateOf(store.getCachedGrants()) }
    var pendingSyncCount by remember { mutableIntStateOf(0) }
    var activeNav by remember { mutableIntStateOf(0) }
    var gamification by remember { mutableStateOf<GamificationResponseDto?>(null) }
    var weekOffset by remember { mutableIntStateOf(0) }
    var leaderboard by remember { mutableStateOf<List<LeaderboardEntryDto>>(emptyList()) }
    var selectedMood by remember { mutableStateOf("happy") }
    var moodNote by remember { mutableStateOf("") }
    var coachQuestion by remember { mutableStateOf("") }
    var coachHistory by remember { mutableStateOf<List<ChatTurnDto>>(emptyList()) }
    var voiceHistory by remember { mutableStateOf<List<ChatTurnDto>>(emptyList()) }
    var voiceConvId by remember { mutableStateOf<String?>(null) }
    var voiceTextFallback by remember { mutableStateOf("") }
    var handsFreeVoice by remember { mutableStateOf(true) }
    var celebrateData by remember { mutableStateOf<Pair<Int, String>?>(null) }
    var showQrScanner by remember { mutableStateOf(false) }
    var showDoubtDialog by remember { mutableStateOf(false) }
    var doubtLoading by remember { mutableStateOf(false) }
    var aiBadgeText by remember { mutableStateOf("AI Study Buddy") }
    var voiceModeBadge by remember { mutableStateOf("Voice Buddy") }
    var voiceStateLabel by remember { mutableStateOf("Ready") }
    var lastVoiceAudioB64 by remember { mutableStateOf<String?>(null) }
    var lastVoiceReplyText by remember { mutableStateOf<String?>(null) }
    var forceLockedState by remember { mutableStateOf(store.forceLocked) }

    fun showNotice(msg: String, isError: Boolean = false) {
        statusMessage = msg
        statusIsError = isError
    }

    val photoPicker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        val tId = photoUploadTaskId ?: return@rememberLauncherForActivityResult
        if (uri != null) {
            scope.launch {
                runCatching {
                    val bytes = activity.contentResolver.openInputStream(uri)?.use { it.readBytes() }
                        ?: error("Could not read image")
                    val res = store.createApiClient().uploadTaskEvidence(tId, bytes, "chore.jpg")
                    uploadedEvidenceRefs = uploadedEvidenceRefs + (tId to res.evidenceRef)
                    answerInputs = answerInputs + (tId to res.evidenceRef)
                    showNotice("Photo encrypted and attached")
                }.onFailure {
                    showNotice("Photo upload failed: ${it.message}", isError = true)
                }
            }
        }
    }

    DisposableEffect(Unit) {
        val sm = activity.getSystemService(Context.SENSOR_SERVICE) as SensorManager
        val stepSensor = sm.getDefaultSensor(Sensor.TYPE_STEP_COUNTER)
        var initialSteps: Float? = null
        val listener = object : SensorEventListener {
            override fun onSensorChanged(event: SensorEvent) {
                val raw = event.values.firstOrNull() ?: return
                if (initialSteps == null) initialSteps = raw
                liveSteps = (raw - (initialSteps ?: raw)).toInt().coerceAtLeast(0)
            }
            override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {}
        }
        if (stepSensor != null) {
            sm.registerListener(listener, stepSensor, SensorManager.SENSOR_DELAY_UI)
        }
        onDispose { sm.unregisterListener(listener) }
    }

    LaunchedEffect(activeTimerTaskId) {
        while (activeTimerTaskId != null) {
            delay(1000L)
            timerSecondsElapsed += 1
        }
    }

    suspend fun refreshChildState(silent: Boolean = false) {
        val childId = store.childId ?: return
        if (!silent) isLoading = true
        val api = store.createApiClient()
        runCatching {
            val hb = api.heartbeat(
                DeviceHeartbeatRequest(isDeviceOwner = ChildDeviceAdminReceiver.isDeviceOwner(activity))
            )
            store.saveHeartbeatPolicy(hb)
            forceLockedState = hb.forceLocked
            activeGrants = hb.activeGrants

            tasks = api.listTasks(childId)
            ledger = runCatching { api.getPointsLedger(childId) }.getOrDefault(ledger)
            gamification = runCatching { api.getGamification(childId, weekOffset) }.getOrNull() ?: gamification
            leaderboard = runCatching { api.getLeaderboard(childId) }.getOrNull() ?: leaderboard
            runCatching { api.getOfflineBundle(childId) }.onSuccess { bundle ->
                store.saveOfflineBundle(bundle)
            }
            if (statusIsError) {
                statusMessage = ""
                statusIsError = false
            }
        }.onFailure { ex ->
            val apiEx = ex as? ApiException
            when {
                apiEx != null && apiEx.statusCode == 401 -> {
                    showNotice("Session expired. Please unpair and re-pair this child phone.", isError = true)
                }
                apiEx != null && apiEx.statusCode >= 400 -> {
                    showNotice("Server error (${apiEx.statusCode}): ${apiEx.message}", isError = true)
                }
                else -> {
                    val cached = store.getCachedOfflineBundle()
                    if (cached != null && tasks.isEmpty()) {
                        tasks = cached.tasks.map {
                            TaskDto(
                                id = it.id,
                                childId = cached.childId,
                                title = it.title,
                                description = it.description,
                                category = it.category,
                                verificationType = it.verificationType,
                                points = it.points,
                                source = "cached",
                                status = "approved",
                                dueDate = "today",
                                questions = it.questions.map { q ->
                                    QuizQuestionPublic(q.id, q.prompt, q.options, q.difficulty)
                                },
                            )
                        }
                    }
                    if (!silent || statusMessage.isBlank()) {
                        showNotice(ex.message ?: "Cannot reach server at ${store.baseUrl}", isError = true)
                    }
                }
            }
        }
        pendingSyncCount = ChildDatabase.get(activity).syncQueueDao().getDrainable().size
        if (!silent) isLoading = false
    }

    lateinit var launchVoiceMic: () -> Unit

    fun playVoiceOrFallback(b64: String?, replyText: String, onDone: () -> Unit) {
        if (!b64.isNullOrBlank()) {
            voiceStateLabel = "Speaking (ElevenLabs)"
            activity.playBase64Audio(
                audioBase64 = b64,
                onDone = {
                    voiceStateLabel = "Ready"
                    onDone()
                },
                onError = {
                    voiceStateLabel = "Speaking (Device Fallback)"
                    activity.speak(replyText) {
                        voiceStateLabel = "Ready"
                        onDone()
                    }
                },
            )
        } else {
            voiceStateLabel = "Speaking (Device Fallback)"
            activity.speak(replyText) {
                voiceStateLabel = "Ready"
                onDone()
            }
        }
    }

    fun handleVoiceTurn(spokenText: String, fromMic: Boolean) {
        val childId = store.childId ?: return
        val clean = spokenText.trim()
        if (clean.isEmpty()) return
        scope.launch {
            voiceStateLabel = "Thinking..."
            val histPayload = voiceHistory.takeLast(6)
            voiceHistory = voiceHistory + ChatTurnDto("user", clean)
            runCatching {
                val res = store.createApiClient().voiceTurn(
                    childId,
                    VoiceTurnRequest(conversationId = voiceConvId, userText = clean, history = histPayload),
                )
                voiceConvId = res.conversationId
                voiceHistory = voiceHistory + ChatTurnDto("assistant", res.replyText)
                voiceModeBadge = if (res.voiceProvider == "elevenlabs_tts") "ElevenLabs Voice" else "Device Speech Fallback"
                lastVoiceAudioB64 = res.audioBase64
                lastVoiceReplyText = res.replyText
                if (res.pointsAwarded > 0) {
                    celebrateData = res.pointsAwarded to "Answered by voice!"
                    refreshChildState()
                }
                val afterSpeech = {
                    if (fromMic && handsFreeVoice) {
                        runCatching { launchVoiceMic() }
                    }
                }
                playVoiceOrFallback(res.audioBase64, res.replyText, afterSpeech)
            }.onFailure {
                voiceStateLabel = "Ready"
                showNotice(it.message ?: "Voice unavailable", isError = true)
            }
        }
    }

    val voiceRecognizerLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            val matches = result.data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)
            val heard = matches?.firstOrNull().orEmpty()
            if (heard.isNotBlank()) {
                handleVoiceTurn(heard, fromMic = true)
            } else {
                voiceStateLabel = "Ready"
            }
        } else {
            voiceStateLabel = "Ready"
        }
    }

    fun startSpeechRecognizerIntent() {
        voiceStateLabel = "Listening..."
        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            putExtra(RecognizerIntent.EXTRA_PROMPT, "Talk to YAZH Voice Buddy")
        }
        runCatching { voiceRecognizerLauncher.launch(intent) }
            .onFailure {
                voiceStateLabel = "Ready"
                showNotice("Speech recognition unavailable on this device. Type your question below.", isError = true)
            }
    }

    val audioPermLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted) {
            startSpeechRecognizerIntent()
        } else {
            voiceStateLabel = "Mic Denied"
            showNotice("Microphone permission denied. Allow mic access or type your question below.", isError = true)
        }
    }

    launchVoiceMic = {
        val granted = ContextCompat.checkSelfPermission(activity, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        if (granted) {
            startSpeechRecognizerIntent()
        } else {
            audioPermLauncher.launch(Manifest.permission.RECORD_AUDIO)
        }
    }

    val cameraPermLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted) {
            showQrScanner = true
        } else {
            showNotice("Camera permission is required to scan the parent pairing QR code.", isError = true)
        }
    }

    DisposableEffect(pairedChildId) {
        if (pairedChildId == null) {
            onDispose { }
        } else {
            val receiver = object : BroadcastReceiver() {
                override fun onReceive(context: Context?, intent: Intent?) {
                    forceLockedState = store.forceLocked
                    activeGrants = store.getCachedGrants()
                    scope.launch { refreshChildState(silent = true) }
                }
            }
            ContextCompat.registerReceiver(
                activity,
                receiver,
                IntentFilter(AppMonitorService.ACTION_POLICY_UPDATED),
                ContextCompat.RECEIVER_NOT_EXPORTED,
            )
            onDispose {
                runCatching { activity.unregisterReceiver(receiver) }
            }
        }
    }

    LaunchedEffect(pairedChildId) {
        if (pairedChildId != null) {
            activity.startProtectionService()
            refreshChildState()
            runCatching {
                val ai = store.createApiClient().getAiStatus()
                aiBadgeText = when {
                    ai.activeMode == "emergent_live" -> "Emergent AI"
                    ai.fallbackProvider == "gemini" -> "Gemini AI"
                    ai.fallbackProvider == "openrouter" -> "OpenRouter AI"
                    else -> "Offline Helper"
                }
            }
            while (true) {
                delay(10_000L)
                refreshChildState(silent = true)
            }
        }
    }

    Scaffold(
        containerColor = SqueezeTokens.Paper,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = SqueezeTokens.Paper3,
                    titleContentColor = SqueezeTokens.Ink,
                ),
                title = { Text("YAZH Child", style = MaterialTheme.typography.headlineSmall) },
                actions = {
                    if (pairedChildId != null) {
                        TextButton(onClick = { scope.launch { refreshChildState() } }) {
                            Text("Sync", color = SqueezeTokens.Accent)
                        }
                    }
                },
            )
        },
        bottomBar = {
            if (pairedChildId != null) {
                NavigationBar(containerColor = SqueezeTokens.Paper3) {
                    NavigationBarItem(
                        selected = activeNav == 0,
                        onClick = { activeNav = 0 },
                        icon = { Icon(Icons.Rounded.TaskAlt, contentDescription = null) },
                        label = { Text("Missions") },
                    )
                    NavigationBarItem(
                        selected = activeNav == 1,
                        onClick = { activeNav = 1 },
                        icon = { Icon(Icons.Rounded.Mood, contentDescription = null) },
                        label = { Text("Mood & AI") },
                    )
                    NavigationBarItem(
                        selected = activeNav == 2,
                        onClick = { activeNav = 2 },
                        icon = { Icon(Icons.Rounded.EmojiEvents, contentDescription = null) },
                        label = { Text("Podium") },
                    )
                }
            }
        },
        floatingActionButton = {
            if (pairedChildId != null) {
                ExtendedFloatingActionButton(
                    onClick = { showDoubtDialog = true },
                    containerColor = SqueezeTokens.Accent,
                    contentColor = SqueezeTokens.AccentInk,
                    icon = { Icon(Icons.Rounded.ChatBubble, contentDescription = null) },
                    text = { Text("Ask Doubt") },
                )
            }
        },
    ) { padding ->
        Box(modifier = Modifier.fillMaxSize().padding(padding)) {
        Column(
            modifier = Modifier.fillMaxSize().padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (pairedChildId == null) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    SqueezePastelCard(
                        containerColor = SqueezeTokens.PastelSky,
                        modifier = Modifier.weight(1f),
                    ) {
                        Text("PLAY · EARN", style = MaterialTheme.typography.titleMedium)
                        Image(
                            painter = painterResource(id = R.drawable.quiz_kid),
                            contentDescription = "Play and learn",
                            contentScale = ContentScale.Crop,
                            modifier = Modifier.fillMaxWidth().height(92.dp).clip(RoundedCornerShape(14.dp)),
                        )
                    }
                    SqueezePastelCard(
                        containerColor = SqueezeTokens.PastelPeach,
                        modifier = Modifier.weight(1f),
                    ) {
                        Text("WIN REWARDS", style = MaterialTheme.typography.titleMedium)
                        Image(
                            painter = painterResource(id = R.drawable.trophy_kid),
                            contentDescription = "Win rewards",
                            contentScale = ContentScale.Crop,
                            modifier = Modifier.fillMaxWidth().height(92.dp).clip(RoundedCornerShape(14.dp)),
                        )
                    }
                }
                SqueezeCreamCard {
                    Text("Pair this phone", style = MaterialTheme.typography.headlineSmall, color = SqueezeTokens.CardInk)
                    Text(
                        "Ask your parent for the 6-character pairing code from their app.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = SqueezeTokens.CardMuted,
                    )
                    OutlinedTextField(
                        value = serverUrl,
                        onValueChange = { serverUrl = it; store.baseUrl = it },
                        label = { Text("Server URL") },
                        modifier = Modifier.fillMaxWidth(),
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedTextColor = SqueezeTokens.CardInk,
                            unfocusedTextColor = SqueezeTokens.CardInk,
                        ),
                    )
                    OutlinedTextField(
                        value = pairingCode,
                        onValueChange = { pairingCode = it.uppercase() },
                        label = { Text("6-character pairing code") },
                        modifier = Modifier.fillMaxWidth(),
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedTextColor = SqueezeTokens.CardInk,
                            unfocusedTextColor = SqueezeTokens.CardInk,
                        ),
                    )
                    SqueezePrimaryButton(
                        text = "Pair Child Phone",
                        modifier = Modifier.fillMaxWidth(),
                        onClick = {
                            scope.launch {
                                runCatching {
                                    store.baseUrl = serverUrl
                                    val resp = store.createApiClient().pairDevice(
                                        DevicePairRequest(
                                            code = pairingCode.trim(),
                                            deviceName = Build.MODEL ?: "Android Child",
                                            isDeviceOwner = ChildDeviceAdminReceiver.isDeviceOwner(activity),
                                        )
                                    )
                                    store.accessToken = resp.accessToken
                                    store.refreshToken = resp.refreshToken
                                    store.childId = resp.childId
                                    pairedChildId = resp.childId
                                    showNotice("Phone paired")
                                }.onFailure {
                                    showNotice("Pairing failed: ${it.message}", isError = true)
                                }
                            }
                        },
                    )
                    SqueezeOutlineButton(
                        text = "Scan Parent Pairing QR",
                        onCreamCard = true,
                        modifier = Modifier.fillMaxWidth(),
                        onClick = {
                            val granted = ContextCompat.checkSelfPermission(activity, Manifest.permission.CAMERA) ==
                                PackageManager.PERMISSION_GRANTED
                            if (granted) {
                                showQrScanner = true
                            } else {
                                cameraPermLauncher.launch(Manifest.permission.CAMERA)
                            }
                        },
                    )
                }
            } else {
                val needsUsage = !activity.hasUsageStatsPermission()
                val needsOverlay = !Settings.canDrawOverlays(activity)
                if (needsUsage || needsOverlay) {
                    SqueezeTile(sunk = true) {
                        Text("Finish device permissions", style = MaterialTheme.typography.titleMedium)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            if (needsUsage) {
                                SqueezeOutlineButton("Usage Access", onClick = {
                                    activity.startActivity(Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS))
                                })
                            }
                            if (needsOverlay) {
                                SqueezeOutlineButton("Allow Overlay", onClick = {
                                    activity.startActivity(
                                        Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:${activity.packageName}"))
                                    )
                                })
                            }
                            SqueezeOutlineButton("Admin", onClick = {
                                val intent = Intent(DevicePolicyManager.ACTION_ADD_DEVICE_ADMIN).apply {
                                    putExtra(DevicePolicyManager.EXTRA_DEVICE_ADMIN, ChildDeviceAdminReceiver.componentName(activity))
                                    putExtra(DevicePolicyManager.EXTRA_ADD_EXPLANATION, "Protects YAZH from uninstall.")
                                }
                                activity.startActivity(intent)
                            })
                        }
                    }
                }

                // Minimal Bento Profile Bar + Action Controls
                val currentBalance = gamification?.pointsBalance ?: ledger.firstOrNull()?.balanceAfter ?: 0
                SqueezeCreamCard {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Image(
                            painter = painterResource(id = R.drawable.quiz_kid),
                            contentDescription = "Avatar",
                            contentScale = ContentScale.Crop,
                            modifier = Modifier.size(40.dp).clip(CircleShape),
                        )
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = gamification?.childName ?: "YAZH Explorer",
                                style = MaterialTheme.typography.titleMedium,
                                color = SqueezeTokens.CardInk,
                            )
                            Text(
                                text = "${gamification?.currentStreak ?: 0}d streak · ${activeGrants.size} unlocked",
                                style = MaterialTheme.typography.bodyMedium,
                                color = SqueezeTokens.CardMuted,
                            )
                        }
                        Surface(shape = RoundedCornerShape(999.dp), color = SqueezeTokens.PastelYellow) {
                            Text(
                                "$currentBalance pts",
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                                style = MaterialTheme.typography.labelLarge,
                                color = SqueezeTokens.Ink,
                            )
                        }
                    }
                    if (forceLockedState) {
                        Text(
                            "Device frozen by parent — restricted apps & unlocks are paused",
                            color = SqueezeTokens.Danger,
                            style = MaterialTheme.typography.labelLarge,
                        )
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        SqueezePrimaryButton(
                            text = if (forceLockedState) "Frozen" else "Allow 10m",
                            enabled = !forceLockedState,
                            modifier = Modifier.weight(1f),
                            onClick = {
                                scope.launch {
                                    val childId = store.childId ?: return@launch
                                    runCatching {
                                        val grant = store.createApiClient().requestUnlock(childId, 10)
                                        showNotice("Allowed ${grant.minutes} minutes")
                                        refreshChildState()
                                    }.onFailure {
                                        showNotice(it.message ?: "Cannot allow screen time right now", isError = true)
                                    }
                                }
                            },
                        )
                        SqueezeOutlineButton(
                            text = "Voice Talk",
                            onCreamCard = true,
                            onClick = { launchVoiceMic() },
                        )
                    }
                }

                if (isLoading) {
                    LinearProgressIndicator(modifier = Modifier.fillMaxWidth(), color = SqueezeTokens.Accent)
                }

                when (activeNav) {
                    0 -> {
                        LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            gamification?.let { g ->
                                if (g.weekDays.isNotEmpty()) {
                                    item {
                                        BentoWeekStrip(
                                            weekDays = g.weekDays,
                                            onPrevWeek = {
                                                weekOffset = (weekOffset - 1).coerceAtLeast(-12)
                                                scope.launch { refreshChildState() }
                                            },
                                            onNextWeek = {
                                                weekOffset = (weekOffset + 1).coerceAtMost(4)
                                                scope.launch { refreshChildState() }
                                            },
                                        )
                                    }
                                }
                                item {
                                    BentoGoalGauge(
                                        percent = g.dailyGoalPct,
                                        subtitle = "Daily screen goal (${g.unlockedMinutesToday}/${g.dailyGoalMinutes}m)",
                                    )
                                }
                            }
                            if (tasks.isEmpty() && !isLoading) {
                                item {
                                    SqueezeTile {
                                        Text("No approved tasks yet", style = MaterialTheme.typography.titleMedium)
                                        Text(
                                            "Ask your parent to assign a task or approve today's AI plan.",
                                            color = SqueezeTokens.Muted,
                                        )
                                    }
                                }
                            } else {
                                items(tasks) { task ->
                                    SqueezeTile {
                                        Row(
                                            modifier = Modifier.fillMaxWidth(),
                                            horizontalArrangement = Arrangement.SpaceBetween,
                                            verticalAlignment = Alignment.CenterVertically,
                                        ) {
                                            Text(
                                                "${task.title} (+${task.points} pts)",
                                                style = MaterialTheme.typography.titleMedium,
                                                modifier = Modifier.weight(1f),
                                            )
                                            if (task.status == "verified") {
                                                Icon(Icons.Rounded.CheckCircle, contentDescription = "Verified", tint = SqueezeTokens.Accent)
                                            }
                                        }
                                        Text(
                                            "${task.category} · ${task.status}${task.dueDate?.let { " · Due ${it.take(10)}" } ?: ""}",
                                            color = SqueezeTokens.Muted,
                                            style = MaterialTheme.typography.bodyMedium,
                                        )
                                        val descLines = task.description.split("\n").map { it.trim() }.filter { it.isNotEmpty() }
                                        val objLine = descLines.firstOrNull { it.startsWith("Objective:") }?.removePrefix("Objective:")?.trim()
                                        val instrLine = descLines.firstOrNull { it.startsWith("Instructions:") }?.removePrefix("Instructions:")?.trim()
                                        val metaLine = descLines.firstOrNull { it.startsWith("Difficulty:") || it.contains("Est. Time:") }
                                        val summaryLine = descLines.filterNot { it.startsWith("Objective:") || it.startsWith("Instructions:") || it.startsWith("Difficulty:") || it.contains("Est. Time:") }.joinToString(" ")
                                        if (summaryLine.isNotEmpty()) {
                                            Text("What to do: $summaryLine", style = MaterialTheme.typography.bodyMedium)
                                        }
                                        if (!objLine.isNullOrEmpty()) {
                                            Text("Goal: $objLine", style = MaterialTheme.typography.bodySmall, color = SqueezeTokens.Muted)
                                        }
                                        if (!instrLine.isNullOrEmpty()) {
                                            Text("Steps: $instrLine", style = MaterialTheme.typography.bodySmall, color = SqueezeTokens.Muted)
                                        }
                                        if (!metaLine.isNullOrEmpty()) {
                                            Text(metaLine, style = MaterialTheme.typography.bodySmall, color = SqueezeTokens.Muted)
                                        }
                                        val submitHint = when (task.verificationType) {
                                            "photo" -> "Submit: Photo or PDF upload required"
                                            "auto" -> "Submit: Auto-graded quiz answer"
                                            else -> "Submit: Parent review / summary"
                                        }
                                        Text(submitHint, style = MaterialTheme.typography.bodySmall, color = SqueezeTokens.Muted)
                                        TextButton(onClick = {
                                            val promptText = task.questions.firstOrNull()?.prompt ?: task.description
                                            activity.speak("${task.title}. $promptText")
                                        }) {
                                            Text("Tap to Listen", color = SqueezeTokens.Accent)
                                        }
                                        task.questions.firstOrNull()?.let { q ->
                                            Text(q.prompt, style = MaterialTheme.typography.bodyLarge)
                                            if (q.options.isNotEmpty()) {
                                                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                                    q.options.forEach { opt ->
                                                        FilterChip(
                                                            selected = answerInputs[task.id] == opt,
                                                            onClick = { answerInputs = answerInputs + (task.id to opt) },
                                                            label = { Text(opt) },
                                                        )
                                                    }
                                                }
                                            }
                                        }
                                        if (task.verificationType == "timer" && (task.status == "approved" || task.status == "in_progress")) {
                                            val isRunning = activeTimerTaskId == task.id
                                            SqueezeOutlineButton(
                                                text = if (isRunning) "Pause Timer (${timerSecondsElapsed}s)" else "Start Reading Timer",
                                                onClick = {
                                                    if (isRunning) {
                                                        activeTimerTaskId = null
                                                    } else {
                                                        timerSecondsElapsed = 0
                                                        activeTimerTaskId = task.id
                                                    }
                                                },
                                            )
                                        }
                                        if (task.verificationType == "sensor" && (task.status == "approved" || task.status == "in_progress")) {
                                            Text("Steps recorded: $liveSteps", color = SqueezeTokens.Muted)
                                            SqueezeOutlineButton("Use Step Count ($liveSteps)", onClick = {
                                                answerInputs = answerInputs + (task.id to "$liveSteps steps recorded")
                                            })
                                        }
                                        if ((task.verificationType == "photo" || task.verificationType == "parent") &&
                                            (task.status == "approved" || task.status == "in_progress")
                                        ) {
                                            SqueezeOutlineButton(
                                                text = if (uploadedEvidenceRefs.containsKey(task.id)) "Photo Attached" else "Attach Proof Photo",
                                                onClick = {
                                                    photoUploadTaskId = task.id
                                                    photoPicker.launch("image/*")
                                                },
                                            )
                                        }
                                        if (task.status == "approved" || task.status == "in_progress") {
                                            val ans = answerInputs[task.id] ?: ""
                                            OutlinedTextField(
                                                value = ans,
                                                onValueChange = { answerInputs = answerInputs + (task.id to it) },
                                                label = { Text("Your answer or note") },
                                                modifier = Modifier.fillMaxWidth(),
                                            )
                                            SqueezePrimaryButton(
                                                text = "Submit Task",
                                                modifier = Modifier.fillMaxWidth(),
                                                onClick = {
                                                    scope.launch {
                                                        val api = store.createApiClient()
                                                        val clientUuid = UUID.randomUUID().toString()
                                                        val uploadedRef = uploadedEvidenceRefs[task.id]
                                                        val evType = when {
                                                            uploadedRef != null -> "photo"
                                                            task.verificationType == "sensor" -> "sensor"
                                                            task.verificationType == "timer" -> "timer"
                                                            else -> "text"
                                                        }
                                                        val req = TaskSubmissionRequest(
                                                            clientUuid = clientUuid,
                                                            evidenceType = evType,
                                                            evidenceRef = uploadedRef ?: ans.ifBlank { "done" },
                                                            answerText = ans.ifBlank { "done" },
                                                        )
                                                        runCatching {
                                                            val res = api.submitTask(task.id, req)
                                                            statusMessage = "Submitted (${res.parentDecision}): +${res.pointsAwarded} pts"
                                                            if (res.pointsAwarded > 0) {
                                                                celebrateData = res.pointsAwarded to "Awesome job completing ${task.title}!"
                                                            }
                                                            refreshChildState()
                                                        }.onFailure {
                                                            val now = System.currentTimeMillis()
                                                            ChildDatabase.get(activity).syncQueueDao().upsert(
                                                                SyncQueueEntity(
                                                                    id = clientUuid,
                                                                    entityType = "task_submission",
                                                                    entityId = task.id,
                                                                    payload = api.json.encodeToString(req),
                                                                    status = "pending",
                                                                    createdAt = now,
                                                                    updatedAt = now,
                                                                )
                                                            )
                                                            SyncQueueWorker.enqueue(activity)
                                                            pendingSyncCount = ChildDatabase.get(activity).syncQueueDao().getDrainable().size
                                                            statusMessage = "Saved offline for auto-sync"
                                                        }
                                                    }
                                                },
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }

                    1 -> {
                        Column(
                            modifier = Modifier.verticalScroll(rememberScrollState()),
                            verticalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            SqueezePastelCard(containerColor = SqueezeTokens.PastelLavender) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Text("Daily Mood Check-In", style = MaterialTheme.typography.titleMedium)
                                    Surface(shape = RoundedCornerShape(999.dp), color = SqueezeTokens.PastelMint) {
                                        Text("+5 pts", modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp), style = MaterialTheme.typography.labelLarge)
                                    }
                                }
                                val moods = listOf("happy", "calm", "sleepy", "bored", "frustrated", "excited")
                                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                    moods.take(3).forEach { m ->
                                        FilterChip(
                                            selected = selectedMood == m,
                                            onClick = { selectedMood = m },
                                            label = { Text(m.replaceFirstChar { it.uppercase() }) },
                                            modifier = Modifier.weight(1f),
                                        )
                                    }
                                }
                                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                    moods.drop(3).forEach { m ->
                                        FilterChip(
                                            selected = selectedMood == m,
                                            onClick = { selectedMood = m },
                                            label = { Text(m.replaceFirstChar { it.uppercase() }) },
                                            modifier = Modifier.weight(1f),
                                        )
                                    }
                                }
                                OutlinedTextField(
                                    value = moodNote,
                                    onValueChange = { moodNote = it },
                                    label = { Text("How is your day going?") },
                                    modifier = Modifier.fillMaxWidth(),
                                )
                                SqueezePrimaryButton(
                                    text = "Log Mood Check-In",
                                    modifier = Modifier.fillMaxWidth(),
                                    onClick = {
                                        scope.launch {
                                            val cid = store.childId ?: return@launch
                                            runCatching {
                                                val res = store.createApiClient().logMood(cid, selectedMood, moodNote.ifBlank { null })
                                                moodNote = ""
                                                if (res.pointsAwarded > 0) {
                                                    celebrateData = res.pointsAwarded to "Mood logged (${res.mood})! Keep checking in daily."
                                                } else {
                                                    showNotice("Mood updated (${res.mood})")
                                                }
                                                refreshChildState()
                                            }.onFailure { showNotice(it.message ?: "Mood check-in failed", isError = true) }
                                        }
                                    },
                                )
                            }

                            SqueezeCreamCard {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Image(
                                        painter = painterResource(id = R.drawable.buddy_mascot),
                                        contentDescription = "AI Buddy Coach",
                                        contentScale = ContentScale.Crop,
                                        modifier = Modifier.size(40.dp).clip(CircleShape),
                                    )
                                    Column(modifier = Modifier.weight(1f)) {
                                        Text("AI Buddy Coach", style = MaterialTheme.typography.titleMedium)
                                        Text("Responds based on your chat", style = MaterialTheme.typography.bodyMedium, color = SqueezeTokens.Muted)
                                    }
                                }
                                coachHistory.forEach { msg ->
                                    val isUser = msg.role == "user"
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        horizontalArrangement = if (isUser) Arrangement.End else Arrangement.Start,
                                    ) {
                                        Surface(
                                            shape = RoundedCornerShape(16.dp),
                                            color = if (isUser) SqueezeTokens.Accent else SqueezeTokens.PastelLavender,
                                            modifier = Modifier.widthIn(max = 270.dp),
                                        ) {
                                            Text(
                                                msg.text,
                                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                                                style = MaterialTheme.typography.bodyMedium,
                                                color = if (isUser) SqueezeTokens.AccentInk else SqueezeTokens.Ink,
                                            )
                                        }
                                    }
                                }
                                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                    listOf("Next task", "Quiz hint", "My minutes").forEach { quick ->
                                        AssistChip(
                                            onClick = { coachQuestion = quick },
                                            label = { Text(quick) },
                                        )
                                    }
                                }
                                OutlinedTextField(
                                    value = coachQuestion,
                                    onValueChange = { coachQuestion = it },
                                    label = { Text("Chat with AI Buddy...") },
                                    modifier = Modifier.fillMaxWidth(),
                                )
                                SqueezePrimaryButton(
                                    text = "Send Chat",
                                    modifier = Modifier.fillMaxWidth(),
                                    onClick = {
                                        scope.launch {
                                            val cid = store.childId ?: return@launch
                                            val q = coachQuestion.trim()
                                            if (q.isEmpty()) return@launch
                                            val histPayload = coachHistory.takeLast(6)
                                            coachHistory = coachHistory + ChatTurnDto("user", q)
                                            coachQuestion = ""
                                            runCatching {
                                                val res = store.createApiClient().askCoach(cid, q, histPayload)
                                                coachHistory = coachHistory + ChatTurnDto("assistant", res.answer)
                                            }.onFailure { showNotice(it.message ?: "Coach error", isError = true) }
                                        }
                                    },
                                )
                            }

                            SqueezePastelCard(containerColor = SqueezeTokens.PastelSky) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Column {
                                        Text("Bidirectional Voice Buddy", style = MaterialTheme.typography.titleMedium)
                                        Text("$voiceModeBadge · $voiceStateLabel", style = MaterialTheme.typography.bodySmall, color = SqueezeTokens.Muted)
                                    }
                                    Row(verticalAlignment = Alignment.CenterVertically) {
                                        Text("Loop", style = MaterialTheme.typography.bodyMedium)
                                        Switch(checked = handsFreeVoice, onCheckedChange = { handsFreeVoice = it })
                                    }
                                }
                                voiceHistory.forEach { msg ->
                                    val isUser = msg.role == "user"
                                    Surface(
                                        shape = RoundedCornerShape(14.dp),
                                        color = if (isUser) SqueezeTokens.Accent else SqueezeTokens.Paper3,
                                    ) {
                                        Text(
                                            "${if (isUser) "You" else "Voice"}: ${msg.text}",
                                            modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                                            style = MaterialTheme.typography.bodyMedium,
                                            color = if (isUser) SqueezeTokens.AccentInk else SqueezeTokens.Ink,
                                        )
                                    }
                                }
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    SqueezePrimaryButton(
                                        text = if (voiceStateLabel == "Listening...") "Listening..." else "Speak (Mic)",
                                        modifier = Modifier.weight(1f),
                                        onClick = { launchVoiceMic() },
                                    )
                                    if (!lastVoiceReplyText.isNullOrBlank()) {
                                        SqueezeOutlineButton("Replay", onClick = {
                                            playVoiceOrFallback(lastVoiceAudioB64, lastVoiceReplyText.orEmpty()) {}
                                        })
                                    }
                                }
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                                    OutlinedTextField(
                                        value = voiceTextFallback,
                                        onValueChange = { voiceTextFallback = it },
                                        label = { Text("Or type to speak") },
                                        modifier = Modifier.weight(1f),
                                    )
                                    SqueezeOutlineButton("Send", onClick = {
                                        val txt = voiceTextFallback.trim()
                                        if (txt.isNotEmpty()) {
                                            voiceTextFallback = ""
                                            handleVoiceTurn(txt, fromMic = false)
                                        }
                                    })
                                }
                            }
                        }
                    }

                    2 -> {
                        LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            item { BentoLeaderboardPodium(leaderboard) }
                            if (ledger.isEmpty()) {
                                item {
                                    SqueezeTile {
                                        Text("No points activity yet", style = MaterialTheme.typography.titleMedium)
                                        Text("Complete a task or mood check-in to earn points.", color = SqueezeTokens.Muted)
                                    }
                                }
                            } else {
                                items(ledger) { entry ->
                                    SqueezeTile {
                                        Row(
                                            modifier = Modifier.fillMaxWidth(),
                                            horizontalArrangement = Arrangement.SpaceBetween,
                                        ) {
                                            Text(entry.reason, style = MaterialTheme.typography.bodyLarge, modifier = Modifier.weight(1f))
                                            Text(
                                                text = if (entry.delta >= 0) "+${entry.delta} pts" else "${entry.delta} pts",
                                                style = MaterialTheme.typography.titleMedium.copy(fontFeatureSettings = "tnum"),
                                                color = if (entry.delta >= 0) SqueezeTokens.Accent else SqueezeTokens.Muted,
                                            )
                                        }
                                        Text("Balance after: ${entry.balanceAfter} pts", color = SqueezeTokens.Muted)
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
    celebrateData?.let { (pts, msg) ->
        PerfectScorerDialog(
            pointsAwarded = pts,
            subtitle = msg,
            onDismiss = { celebrateData = null },
        )
    }

    if (showQrScanner) {
        QrScannerDialog(
            onDismiss = { showQrScanner = false },
            onQrDetected = { raw ->
                showQrScanner = false
                val parsed = parsePairingQr(raw)
                if (parsed == null) {
                    showNotice("Invalid pairing QR code", isError = true)
                } else {
                    val (qrCode, qrUrl) = parsed
                    if (!qrUrl.isNullOrBlank()) {
                        serverUrl = qrUrl
                        store.baseUrl = qrUrl
                    }
                    pairingCode = qrCode
                    scope.launch {
                        runCatching {
                            val resp = store.createApiClient().pairDevice(
                                DevicePairRequest(
                                    code = qrCode,
                                    deviceName = Build.MODEL ?: "Android Child",
                                    isDeviceOwner = ChildDeviceAdminReceiver.isDeviceOwner(activity),
                                )
                            )
                            store.accessToken = resp.accessToken
                            store.refreshToken = resp.refreshToken
                            store.childId = resp.childId
                            pairedChildId = resp.childId
                            showNotice("Paired via QR code")
                        }.onFailure {
                            showNotice("QR pairing failed: ${it.message}", isError = true)
                        }
                    }
                }
            },
        )
    }

    if (showDoubtDialog) {
        AlertDialog(
            onDismissRequest = { showDoubtDialog = false },
            title = { Text("Study Doubt Chat · $aiBadgeText") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Column(
                        modifier = Modifier.heightIn(max = 220.dp).verticalScroll(rememberScrollState()),
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        if (coachHistory.isEmpty()) {
                            Text("Ask any homework or study question!", color = SqueezeTokens.Muted)
                        } else {
                            coachHistory.forEach { msg ->
                                Text(
                                    "${if (msg.role == "user") "You" else "Buddy"}: ${msg.text}",
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = if (msg.role == "user") SqueezeTokens.Accent else SqueezeTokens.Ink,
                                )
                            }
                        }
                    }
                    if (doubtLoading) {
                        Text("Thinking...", color = SqueezeTokens.Muted)
                    }
                    OutlinedTextField(
                        value = coachQuestion,
                        onValueChange = { coachQuestion = it },
                        label = { Text("Type your study doubt") },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                TextButton(
                    enabled = !doubtLoading,
                    onClick = {
                        val cid = store.childId ?: return@TextButton
                        val q = coachQuestion.trim()
                        if (q.isEmpty()) return@TextButton
                        val histPayload = coachHistory.takeLast(6)
                        coachHistory = coachHistory + ChatTurnDto("user", q)
                        coachQuestion = ""
                        doubtLoading = true
                        scope.launch {
                            runCatching {
                                val res = store.createApiClient().askCoach(cid, q, histPayload)
                                coachHistory = coachHistory + ChatTurnDto("assistant", res.answer)
                            }.onFailure {
                                showNotice(it.message ?: "Doubt chat failed", isError = true)
                            }
                            doubtLoading = false
                        }
                    },
                ) { Text("Ask") }
            },
            dismissButton = {
                TextButton(onClick = { showDoubtDialog = false }) { Text("Close") }
            },
        )
    }
}

private fun parsePairingQr(raw: String): Pair<String, String?>? {
    val trimmed = raw.trim()
    if (trimmed.startsWith("yazh://pair", ignoreCase = true)) {
        val uri = Uri.parse(trimmed)
        val code = uri.getQueryParameter("code")?.trim()?.uppercase().orEmpty()
        val url = uri.getQueryParameter("url")?.trim()
        return if (code.length in 4..12) code to url else null
    }
    val plain = trimmed.uppercase()
    return if (plain.length in 4..12 && plain.all { it.isLetterOrDigit() }) plain to null else null
}

@Composable
private fun QrScannerDialog(
    onDismiss: () -> Unit,
    onQrDetected: (String) -> Unit,
) {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    var handled by remember { mutableStateOf(false) }
    val executor = remember { Executors.newSingleThreadExecutor() }

    DisposableEffect(Unit) {
        onDispose { executor.shutdown() }
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Scan Parent Pairing QR") },
        text = {
            Box(modifier = Modifier.fillMaxWidth().height(260.dp)) {
                AndroidView(
                    modifier = Modifier.fillMaxSize(),
                    factory = { ctx ->
                        val previewView = PreviewView(ctx)
                        val cameraProviderFuture = ProcessCameraProvider.getInstance(ctx)
                        cameraProviderFuture.addListener({
                            val cameraProvider = cameraProviderFuture.get()
                            val preview = Preview.Builder().build().also {
                                it.surfaceProvider = previewView.surfaceProvider
                            }
                            val scanner = BarcodeScanning.getClient()
                            val analysis = ImageAnalysis.Builder()
                                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                                .build()
                            analysis.setAnalyzer(executor) { imageProxy ->
                                val mediaImage = imageProxy.image
                                if (mediaImage != null && !handled) {
                                    val input = InputImage.fromMediaImage(mediaImage, imageProxy.imageInfo.rotationDegrees)
                                    scanner.process(input)
                                        .addOnSuccessListener { barcodes ->
                                            val raw = barcodes.firstOrNull()?.rawValue
                                            if (!raw.isNullOrBlank() && !handled) {
                                                handled = true
                                                onQrDetected(raw)
                                            }
                                        }
                                        .addOnCompleteListener { imageProxy.close() }
                                } else {
                                    imageProxy.close()
                                }
                            }
                            runCatching {
                                cameraProvider.unbindAll()
                                cameraProvider.bindToLifecycle(
                                    lifecycleOwner,
                                    CameraSelector.DEFAULT_BACK_CAMERA,
                                    preview,
                                    analysis,
                                )
                            }
                        }, ContextCompat.getMainExecutor(ctx))
                        previewView
                    },
                )
            }
        },
        confirmButton = {
            TextButton(onClick = onDismiss) { Text("Cancel") }
        },
    )
}
