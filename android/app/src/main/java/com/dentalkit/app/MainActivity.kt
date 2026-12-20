package com.dentalkit.app

import android.Manifest
import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

private val Navy = Color(0xFF101B2D)
private val Panel = Color(0xFF1A2A40)
private val Teal = Color(0xFF53D7C7)
private val Muted = Color(0xFF9AAABD)
private val Danger = Color(0xFFB94755)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            DentalApp()
        }
    }
}

private fun parseArduinoStatus(line: String): Map<String, String>? {
    if (!line.startsWith("STAT,")) return null

    return line.removePrefix("STAT,")
        .split(",")
        .mapNotNull { item ->
            val parts = item.split("=", limit = 2)
            if (parts.size == 2) {
                parts[0].trim() to parts[1].trim()
            } else {
                null
            }
        }
        .toMap()
}

@SuppressLint("MissingPermission")
@Composable
fun DentalApp() {

    var selectedTab by remember { mutableIntStateOf(0) }

    var water by remember { mutableStateOf(false) }
    var air by remember { mutableStateOf(false) }
    var suction by remember { mutableStateOf(false) }
    var led by remember { mutableStateOf(false) }
    var drill by remember { mutableFloatStateOf(0f) }

    var waterFloat by remember { mutableStateOf<Int?>(null) }
    var wasteFloat by remember { mutableStateOf<Int?>(null) }

    var lastArduinoMessage by remember {
        mutableStateOf("Waiting for Arduino data...")
    }

    val context = LocalContext.current

    val bluetoothController = remember {
        BluetoothController(context.applicationContext)
    }

    val scope = rememberCoroutineScope()

    var isConnected by remember { mutableStateOf(false) }
    var isConnecting by remember { mutableStateOf(false) }

    var showDeviceDialog by remember { mutableStateOf(false) }

    var pairedDevices by remember {
        mutableStateOf<List<BluetoothDevice>>(emptyList())
    }

    var connectedDeviceName by remember {
        mutableStateOf("Not Connected")
    }

    // Receive and process Arduino status messages
    fun handleArduinoMessage(message: String) {

        lastArduinoMessage = message

        val data = parseArduinoStatus(message) ?: return

        water = data["WATER"] == "1"
        air = data["AIR"] == "1"
        suction = data["SUCTION"] == "1"
        led = data["LED"] == "1"

        data["DRILL"]?.toFloatOrNull()?.let {
            drill = it.coerceIn(0f, 255f)
        }

        data["WATER_FLOAT"]?.toIntOrNull()?.let {
            waterFloat = it
        }

        data["WASTE_FLOAT"]?.toIntOrNull()?.let {
            wasteFloat = it
        }
    }

    // Bluetooth permission launcher
    val bluetoothPermissionLauncher =
        rememberLauncherForActivityResult(
            contract = ActivityResultContracts.RequestPermission()
        ) { granted ->

            if (granted) {
                if (bluetoothController.isBluetoothEnabled()) {
                    pairedDevices = bluetoothController.getPairedDevices()
                    showDeviceDialog = true
                } else {
                    Toast.makeText(
                        context,
                        "Please enable Bluetooth first",
                        Toast.LENGTH_SHORT
                    ).show()
                }
            } else {
                Toast.makeText(
                    context,
                    "Bluetooth permission denied",
                    Toast.LENGTH_SHORT
                ).show()
            }
        }

    // Request Bluetooth permission
    fun requestBluetoothPermission() {

        if (!bluetoothController.isBluetoothAvailable()) {
            Toast.makeText(
                context,
                "Bluetooth is not available on this device",
                Toast.LENGTH_SHORT
            ).show()
            return
        }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {

            when {
                ContextCompat.checkSelfPermission(
                    context,
                    Manifest.permission.BLUETOOTH_CONNECT
                ) == PackageManager.PERMISSION_GRANTED -> {

                    if (bluetoothController.isBluetoothEnabled()) {
                        pairedDevices = bluetoothController.getPairedDevices()
                        showDeviceDialog = true
                    } else {
                        Toast.makeText(
                            context,
                            "Please enable Bluetooth first",
                            Toast.LENGTH_SHORT
                        ).show()
                    }
                }

                else -> {
                    bluetoothPermissionLauncher.launch(
                        Manifest.permission.BLUETOOTH_CONNECT
                    )
                }
            }

        } else {

            if (bluetoothController.isBluetoothEnabled()) {
                pairedDevices = bluetoothController.getPairedDevices()
                showDeviceDialog = true
            } else {
                Toast.makeText(
                    context,
                    "Please enable Bluetooth first",
                    Toast.LENGTH_SHORT
                ).show()
            }
        }
    }

    // Disconnect when screen is disposed
    DisposableEffect(bluetoothController) {
        onDispose {
            bluetoothController.disconnect()
        }
    }

    // All systems OFF
    fun allOff() {

        if (!isConnected) {
            Toast.makeText(
                context,
                "Bluetooth is not connected",
                Toast.LENGTH_SHORT
            ).show()
            return
        }

        scope.launch {
            val success = bluetoothController.sendCommand("OFF")

            if (!success) {
                Toast.makeText(
                    context,
                    "Failed to send OFF command",
                    Toast.LENGTH_SHORT
                ).show()
            }
        }
    }

    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Teal,
            secondary = Teal,
            background = Navy,
            surface = Panel,
            onPrimary = Navy,
            onBackground = Color.White,
            onSurface = Color.White
        )
    ) {

        // Bluetooth device selection
        if (showDeviceDialog) {

            AlertDialog(
                onDismissRequest = {
                    showDeviceDialog = false
                },

                title = {
                    Text("Select Bluetooth Device")
                },

                text = {
                    Column(
                        modifier = Modifier
                            .heightIn(max = 350.dp)
                            .verticalScroll(rememberScrollState())
                    ) {

                        if (pairedDevices.isEmpty()) {

                            Text(
                                "No paired devices found.\n\n" +
                                        "Pair your HC-05 from Android Bluetooth settings first."
                            )

                        } else {

                            pairedDevices.forEach { device ->

                                TextButton(
                                    onClick = {

                                        showDeviceDialog = false
                                        isConnecting = true

                                        scope.launch {

                                            isConnected = false
                                            connectedDeviceName = "Connecting..."

                                            val success =
                                                bluetoothController.connect(device)

                                            isConnecting = false

                                            if (success) {

                                                connectedDeviceName =
                                                    device.name ?: device.address

                                                isConnected = true

                                                waterFloat = null
                                                wasteFloat = null
                                                water = false
                                                air = false
                                                suction = false
                                                led = false
                                                drill = 0f

                                                lastArduinoMessage =
                                                    "Connected. Waiting for Arduino data..."

                                                // Start listening for Arduino messages.
                                                // Also detect connection loss.
                                                bluetoothController.startListening(
                                                    onDisconnected = {

                                                        isConnected = false
                                                        connectedDeviceName =
                                                            "Not Connected"

                                                        waterFloat = null
                                                        wasteFloat = null
                                                        water = false
                                                        air = false
                                                        suction = false
                                                        led = false
                                                        drill = 0f

                                                        lastArduinoMessage =
                                                            "Bluetooth connection lost"

                                                        Toast.makeText(
                                                            context,
                                                            "Bluetooth connection lost",
                                                            Toast.LENGTH_LONG
                                                        ).show()
                                                    },
                                                    onLineReceived = { message ->
                                                        handleArduinoMessage(message)
                                                    }
                                                )

                                                // Ask the Arduino for a complete status snapshot after connecting.
                                                scope.launch {
                                                    bluetoothController.sendCommand("Q")
                                                }

                                                Toast.makeText(
                                                    context,
                                                    "Connected successfully",
                                                    Toast.LENGTH_SHORT
                                                ).show()

                                            } else {

                                                isConnected = false
                                                connectedDeviceName = "Not Connected"
                                                lastArduinoMessage =
                                                    "Connection failed"

                                                Toast.makeText(
                                                    context,
                                                    "Connection failed. Check HC-05.",
                                                    Toast.LENGTH_LONG
                                                ).show()
                                            }
                                        }
                                    }
                                ) {
                                    Text(device.name ?: device.address)
                                }
                            }
                        }
                    }
                },

                confirmButton = {
                    TextButton(
                        onClick = {
                            showDeviceDialog = false
                        }
                    ) {
                        Text("Close")
                    }
                }
            )
        }

        Scaffold(
            containerColor = Navy,

            bottomBar = {

                NavigationBar(
                    containerColor = Panel,
                    contentColor = Teal
                ) {

                    val tabs = listOf(
                        "Dashboard",
                        "Control",
                        "Monitor",
                        "Training",
                        "AI"
                    )

                    val symbols = listOf("⌂", "⚙", "◉", "▣", "✦")

                    tabs.forEachIndexed { index, title ->

                        NavigationBarItem(
                            selected = selectedTab == index,

                            onClick = {
                                selectedTab = index
                            },

                            icon = {
                                Text(
                                    symbols[index],
                                    fontSize = 22.sp
                                )
                            },

                            label = {
                                Text(title, fontSize = 10.sp)
                            }
                        )
                    }
                }
            }

        ) { padding ->

            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(padding)
            ) {

                Header(
                    isConnected = isConnected,
                    deviceName = connectedDeviceName,
                    isConnecting = isConnecting,
                    onConnect = {
                        requestBluetoothPermission()
                    }
                )

                when (selectedTab) {

                    0 -> DashboardPage(
                        water = water,
                        air = air,
                        suction = suction,
                        led = led,
                        drill = drill,
                        onAllOff = { allOff() }
                    )

                    1 -> ControlPage(
                        water = water,
                        air = air,
                        suction = suction,
                        led = led,
                        drill = drill,
                        isConnected = isConnected,

                        onWaterPress = {
                            if (isConnected) bluetoothController.sendCommand("W1")
                        },
                        onWaterRelease = {
                            if (isConnected) bluetoothController.sendCommand("W0")
                        },
                        onAirPress = {
                            if (isConnected) bluetoothController.sendCommand("A1")
                        },
                        onAirRelease = {
                            if (isConnected) bluetoothController.sendCommand("A0")
                        },
                        onBothPress = {
                            if (isConnected) bluetoothController.sendCommand("B1")
                        },
                        onBothRelease = {
                            if (isConnected) bluetoothController.sendCommand("B0")
                        },

                        onSuction = { value ->
                            if (isConnected) {
                                scope.launch {
                                    bluetoothController.sendCommand(
                                        if (value) "S1" else "S0"
                                    )
                                }
                            }
                        },

                        onLed = { value ->
                            if (isConnected) {
                                scope.launch {
                                    bluetoothController.sendCommand(
                                        if (value) "L1" else "L0"
                                    )
                                }
                            }
                        },

                        onDrill = { value ->
                            if (isConnected) {
                                val pwm = value.toInt().coerceIn(0, 255)

                                scope.launch {
                                    bluetoothController.sendCommand("D:$pwm")
                                }
                            }
                        },

                        onAllOff = {
                            allOff()
                        }
                    )

                    2 -> MonitoringPage(
                        isConnected = isConnected,
                        waterFloat = waterFloat,
                        wasteFloat = wasteFloat,
                        lastMessage = lastArduinoMessage
                    )

                    3 -> TrainingPage()

                    4 -> AiPage()
                }
            }
        }
    }
}

// HEADER
@Composable
fun Header(
    isConnected: Boolean,
    deviceName: String,
    isConnecting: Boolean,
    onConnect: () -> Unit
) {

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .background(Navy)
            .padding(horizontal = 20.dp, vertical = 18.dp)
    ) {

        Text(
            "DENTAL TRAINING KIT",
            fontSize = 20.sp,
            fontWeight = FontWeight.Bold,
            color = Color.White
        )

        Spacer(Modifier.height(4.dp))

        Text(
            "PORTABLE CONTROL DASHBOARD",
            fontSize = 11.sp,
            color = Muted,
            letterSpacing = 1.2.sp
        )

        Spacer(Modifier.height(14.dp))

        Row(verticalAlignment = Alignment.CenterVertically) {

            Column(modifier = Modifier.weight(1f)) {

                Text(
                    if (isConnecting) "● CONNECTING..."
                    else if (isConnected) "● CONNECTED"
                    else "● NOT CONNECTED",

                    color = when {
                        isConnecting -> Color(0xFFFFC078)
                        isConnected -> Teal
                        else -> Color(0xFFFF8585)
                    },

                    fontSize = 11.sp,
                    fontWeight = FontWeight.Bold
                )

                Text(
                    if (isConnected) deviceName else "HC-05",
                    color = Muted,
                    fontSize = 12.sp
                )
            }

            Button(
                onClick = onConnect,
                enabled = !isConnecting,

                colors = ButtonDefaults.buttonColors(
                    containerColor = Teal,
                    contentColor = Navy
                )
            ) {
                Text(
                    if (isConnected) "CHANGE DEVICE"
                    else if (isConnecting) "CONNECTING"
                    else "CONNECT",
                    fontWeight = FontWeight.Bold
                )
            }
        }
    }
}

// DASHBOARD
@Composable
fun DashboardPage(
    water: Boolean,
    air: Boolean,
    suction: Boolean,
    led: Boolean,
    drill: Float,
    onAllOff: () -> Unit
) {

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {

        item {
            SectionTitle("SYSTEM OVERVIEW", "Last reported output states")
        }

        item {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                StatusCard("Water Pump", "💧", water, Modifier.weight(1f))
                StatusCard("Air Pump", "〰", air, Modifier.weight(1f))
            }
        }

        item {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                StatusCard("Suction Pump", "↗", suction, Modifier.weight(1f))
                StatusCard("Curing LED", "☼", led, Modifier.weight(1f))
            }
        }

        item {
            CardPanel {
                SectionTitle("MINI DRILL", "Last reported speed")

                Text(
                    "${drill.toInt()} / 255",
                    color = Teal,
                    fontSize = 24.sp,
                    fontWeight = FontWeight.Bold
                )

                LinearProgressIndicator(
                    progress = { drill / 255f },
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(7.dp),
                    color = Teal,
                    trackColor = Navy
                )
            }
        }

        item {
            AllOffButton(onAllOff)
        }

        item {
            Text(
                "Connect HC-05 to receive hardware status.",
                color = Muted,
                fontSize = 12.sp
            )
        }
    }
}

// STATUS CARD
@Composable
fun StatusCard(
    title: String,
    symbol: String,
    active: Boolean,
    modifier: Modifier = Modifier
) {

    Card(
        modifier = modifier.height(125.dp),
        colors = CardDefaults.cardColors(containerColor = Panel),
        shape = RoundedCornerShape(18.dp)
    ) {

        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(14.dp),
            verticalArrangement = Arrangement.SpaceBetween
        ) {

            Text(symbol, fontSize = 25.sp, color = Teal)
            Text(title, fontSize = 13.sp, color = Color.White)

            Text(
                if (active) "RUNNING" else "OFF",
                color = if (active) Teal else Muted,
                fontSize = 11.sp,
                fontWeight = FontWeight.Bold
            )
        }
    }
}

// CONTROL PAGE
@Composable
fun ControlPage(
    water: Boolean,
    air: Boolean,
    suction: Boolean,
    led: Boolean,
    drill: Float,
    isConnected: Boolean,
    onWaterPress: suspend () -> Unit,
    onWaterRelease: suspend () -> Unit,
    onAirPress: suspend () -> Unit,
    onAirRelease: suspend () -> Unit,
    onBothPress: suspend () -> Unit,
    onBothRelease: suspend () -> Unit,
    onSuction: (Boolean) -> Unit,
    onLed: (Boolean) -> Unit,
    onDrill: (Float) -> Unit,
    onAllOff: () -> Unit
) {

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        item {
            SectionTitle(
                "DEVICE CONTROL",
                if (isConnected) "Hold a button to run; release to stop"
                else "Connect HC-05 to enable controls"
            )
        }

        item {
            MomentaryControlButton(
                title = "WATER",
                description = "Hold to run water pump · Release to stop",
                active = water,
                enabled = isConnected,
                onPressed = onWaterPress,
                onReleased = onWaterRelease
            )
        }

        item {
            MomentaryControlButton(
                title = "AIR",
                description = "Hold to run air pump · Release to stop",
                active = air,
                enabled = isConnected,
                onPressed = onAirPress,
                onReleased = onAirRelease
            )
        }

        item {
            MomentaryControlButton(
                title = "WATER + AIR",
                description = "Hold to run both pumps · Release to stop",
                active = water && air,
                enabled = isConnected,
                onPressed = onBothPress,
                onReleased = onBothRelease,
                combined = true
            )
        }

        item {
            ControlSwitch(
                "Suction Pump", "Waste liquid suction",
                suction, isConnected, onSuction
            )
        }

        item {
            ControlSwitch(
                "Curing LED", "LED light output · 20-second timer",
                led, isConnected, onLed
            )
        }

        item {
            CardPanel {
                Text("MINI DRILL SPEED", fontWeight = FontWeight.Bold)
                Text(
                    "${drill.toInt()} / 255",
                    color = Teal,
                    fontSize = 22.sp
                )
                Slider(
                    value = drill,
                    onValueChange = onDrill,
                    valueRange = 0f..255f,
                    enabled = isConnected,
                    colors = SliderDefaults.colors(
                        thumbColor = Teal,
                        activeTrackColor = Teal
                    )
                )
                Text("PWM speed control", color = Muted, fontSize = 11.sp)
            }
        }

        item { AllOffButton(onAllOff) }

        item {
            Text(
                if (isConnected) "Water and air buttons work only while held."
                else "Connect Bluetooth before using the controls.",
                color = if (isConnected) Teal else Color(0xFFFFC078),
                fontSize = 12.sp
            )
        }
    }
}

// MOMENTARY CONTROL BUTTON: sends ON while held and OFF on release/cancel.
// A short heartbeat keeps the Arduino hold-watchdog alive during a long press.
@Composable
fun MomentaryControlButton(
    title: String,
    description: String,
    active: Boolean,
    enabled: Boolean,
    onPressed: suspend () -> Unit,
    onReleased: suspend () -> Unit,
    combined: Boolean = false
) {
    val latestOnPressed by rememberUpdatedState(onPressed)
    val latestOnReleased by rememberUpdatedState(onReleased)

    Card(
        modifier = Modifier
            .fillMaxWidth()
            .height(88.dp)
            .pointerInput(enabled) {
                detectTapGestures(
                    onPress = {
                        if (!enabled) return@detectTapGestures
                        try {
                            latestOnPressed()
                            coroutineScope {
                                val heartbeat = launch {
                                    while (isActive) {
                                        delay(350)
                                        latestOnPressed()
                                    }
                                }
                                try {
                                    tryAwaitRelease()
                                } finally {
                                    heartbeat.cancel()
                                }
                            }
                        } finally {
                            latestOnReleased()
                        }
                    }
                )
            },
        colors = CardDefaults.cardColors(
            containerColor = when {
                !enabled -> Panel
                active -> Color(0xFF174C4A)
                combined -> Color(0xFF203B50)
                else -> Panel
            }
        ),
        shape = RoundedCornerShape(18.dp)
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(horizontal = 18.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.Center
        ) {
            Text(
                title,
                color = if (active) Teal else Color.White,
                fontWeight = FontWeight.Bold,
                fontSize = 16.sp
            )
            Spacer(Modifier.height(4.dp))
            Text(description, color = Muted, fontSize = 11.sp)
            Text(
                when {
                    !enabled -> "BLUETOOTH DISCONNECTED"
                    active -> "RUNNING · RELEASE TO STOP"
                    else -> "PRESS AND HOLD"
                },
                color = if (active) Teal else Muted,
                fontSize = 10.sp,
                fontWeight = FontWeight.Bold
            )
        }
    }
}

// TOGGLE CONTROL: retained for suction and curing LED.
@Composable
fun ControlSwitch(
    title: String,
    description: String,
    checked: Boolean,
    enabled: Boolean,
    onCheckedChange: (Boolean) -> Unit
) {
    CardPanel {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(title, fontWeight = FontWeight.SemiBold)
                Text(description, color = Muted, fontSize = 11.sp)
            }
            Switch(
                checked = checked,
                onCheckedChange = onCheckedChange,
                enabled = enabled
            )
        }
    }
}

// MONITORING PAGE
@Composable
fun MonitoringPage(
    isConnected: Boolean,
    waterFloat: Int?,
    wasteFloat: Int?,
    lastMessage: String
) {

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {

        item {
            SectionTitle(
                "TANK MONITORING",
                "Live float switch information"
            )
        }

        item {
            MonitorCard(
                "Clean Water Tank",
                "Low-level float switch",
                when (waterFloat) {
                    null -> "No data received"
                    0 -> "WATER LEVEL OK"
                    1 -> "LOW WATER ALERT"
                    else -> "Unknown sensor value"
                },
                waterFloat == 1
            )
        }

        item {
            MonitorCard(
                "Waste Tank",
                "Full level float switch",
                when (wasteFloat) {
                    null -> "No data received"
                    0 -> "WASTE TANK FULL"
                    1 -> "Waste tank not full"
                    else -> "Unknown sensor value"
                },
                wasteFloat == 0
            )
        }

        item {
            CardPanel {

                Text("BLUETOOTH DATA", fontWeight = FontWeight.Bold)

                Spacer(Modifier.height(8.dp))

                Text(
                    if (isConnected) "Connected to Arduino"
                    else "Not connected",
                    color = if (isConnected) Teal else Color(0xFFFF8585),
                    fontSize = 12.sp
                )

                Spacer(Modifier.height(8.dp))

                Text(
                    "Last received message:",
                    color = Muted,
                    fontSize = 12.sp
                )

                Spacer(Modifier.height(5.dp))

                Text(
                    lastMessage,
                    color = Color.White,
                    fontSize = 12.sp
                )
            }
        }

    }
}

// MONITOR CARD
@Composable
fun MonitorCard(
    title: String,
    description: String,
    status: String,
    alert: Boolean = false
) {

    CardPanel {

        Text(title, fontWeight = FontWeight.Bold)

        Text(description, color = Muted, fontSize = 12.sp)

        Spacer(Modifier.height(8.dp))

        Text(
            status,
            color = if (alert) Color(0xFFFF8585) else Teal,
            fontSize = 12.sp,
            fontWeight = FontWeight.SemiBold
        )
    }
}

// TRAINING PAGE
@Composable
fun TrainingPage() {

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {

        item {
            SectionTitle(
                "TRAINING MODE",
                "Portable dental demonstration unit"
            )
        }

        item {
            TrainingCard(
                "Air / Water Syringe",
                "Separate air and water pumps supply the three-way syringe head."
            )
        }

        item {
            TrainingCard(
                "Suction System",
                "The suction pump transfers demonstration liquid to the waste tank."
            )
        }

        item {
            TrainingCard(
                "Mini Drill",
                "PWM speed control through the Arduino controller."
            )
        }

        item {
            TrainingCard(
                "Curing LED",
                "LED output for the training demonstration."
            )
        }

        item {
            Text(
                "Educational prototype only. Never use on a patient.",
                color = Color(0xFFFFC078),
                fontWeight = FontWeight.Bold
            )
        }
    }
}

// TRAINING CARD
@Composable
fun TrainingCard(
    title: String,
    description: String
) {

    CardPanel {
        Text(title, fontWeight = FontWeight.Bold)
        Spacer(Modifier.height(6.dp))
        Text(description, color = Muted, fontSize = 13.sp)
    }
}

// SECTION TITLE
@Composable
fun SectionTitle(
    title: String,
    subtitle: String
) {

    Column {

        Text(
            title,
            color = Color.White,
            fontSize = 15.sp,
            fontWeight = FontWeight.Bold,
            letterSpacing = 0.6.sp
        )

        Spacer(Modifier.height(4.dp))

        Text(
            subtitle,
            color = Muted,
            fontSize = 11.sp
        )
    }
}

// CARD PANEL
@Composable
fun CardPanel(
    content: @Composable ColumnScope.() -> Unit
) {

    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = Panel),
        shape = RoundedCornerShape(18.dp)
    ) {

        Column(
            modifier = Modifier.padding(16.dp),
            content = content
        )
    }
}

// ALL OFF BUTTON
@Composable
fun AllOffButton(
    onClick: () -> Unit
) {

    Button(
        onClick = onClick,
        modifier = Modifier
            .fillMaxWidth()
            .height(54.dp),
        colors = ButtonDefaults.buttonColors(
            containerColor = Danger,
            contentColor = Color.White
        ),
        shape = RoundedCornerShape(14.dp)
    ) {

        Text(
            "ALL SYSTEMS OFF",
            fontWeight = FontWeight.Bold
        )
    }
}