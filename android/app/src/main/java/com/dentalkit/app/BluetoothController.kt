package com.dentalkit.app

import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothSocket
import android.content.Context
import android.os.Handler
import android.os.Looper
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.BufferedReader
import java.io.InputStreamReader
import java.util.UUID

class BluetoothController(context: Context) {
    private val bluetoothManager =
        context.getSystemService(Context.BLUETOOTH_SERVICE) as BluetoothManager
    private val adapter = bluetoothManager.adapter

    @Volatile private var socket: BluetoothSocket? = null
    @Volatile private var readerThread: Thread? = null
    @Volatile private var onDisconnectedCallback: (() -> Unit)? = null

    private val connectionMutex = Mutex()
    private val writeMutex = Mutex()
    private val mainHandler = Handler(Looper.getMainLooper())

    companion object {
        private val SPP_UUID: UUID =
            UUID.fromString("00001101-0000-1000-8000-00805F9B34FB")
    }

    fun isBluetoothAvailable(): Boolean = adapter != null

    @SuppressLint("MissingPermission")
    fun isBluetoothEnabled(): Boolean = adapter?.isEnabled == true

    @SuppressLint("MissingPermission")
    fun getPairedDevices(): List<BluetoothDevice> =
        adapter?.bondedDevices?.sortedBy { it.name ?: it.address } ?: emptyList()

    @SuppressLint("MissingPermission")
    suspend fun connect(device: BluetoothDevice): Boolean = connectionMutex.withLock {
        withContext(Dispatchers.IO) {
            var newSocket: BluetoothSocket? = null
            try {
                stopListening()
                val oldSocket = socket
                socket = null
                try { oldSocket?.close() } catch (_: Exception) { }

                newSocket = device.createRfcommSocketToServiceRecord(SPP_UUID)
                newSocket.connect()
                socket = newSocket
                true
            } catch (_: Exception) {
                try { newSocket?.close() } catch (_: Exception) { }
                socket = null
                false
            }
        }
    }

    suspend fun sendCommand(command: String): Boolean = writeMutex.withLock {
        withContext(Dispatchers.IO) {
            val currentSocket = socket ?: return@withContext false
            try {
                if (!currentSocket.isConnected) return@withContext false
                currentSocket.outputStream.write("$command\n".toByteArray(Charsets.UTF_8))
                currentSocket.outputStream.flush()
                true
            } catch (_: Exception) {
                handleConnectionLost(currentSocket)
                false
            }
        }
    }

    fun startListening(
        onDisconnected: () -> Unit = {},
        onLineReceived: (String) -> Unit
    ) {
        stopListening()
        val currentSocket = socket ?: return
        if (!currentSocket.isConnected) return

        onDisconnectedCallback = onDisconnected
        val thread = Thread {
            try {
                val reader = BufferedReader(InputStreamReader(currentSocket.inputStream))
                while (!Thread.currentThread().isInterrupted) {
                    val line = reader.readLine() ?: break
                    val message = line.trim()
                    if (message.isNotEmpty()) {
                        mainHandler.post { onLineReceived(message) }
                    }
                }
            } catch (_: Exception) {
                // Socket closed, disconnected, or read interrupted.
            } finally {
                handleConnectionLost(currentSocket)
            }
        }
        thread.name = "HC05-Reader"
        thread.isDaemon = true
        readerThread = thread
        thread.start()
    }

    private fun stopListening() {
        readerThread?.interrupt()
        readerThread = null
    }

    private fun handleConnectionLost(lostSocket: BluetoothSocket) {
        if (socket === lostSocket) {
            socket = null
            try { lostSocket.close() } catch (_: Exception) { }
            mainHandler.post { onDisconnectedCallback?.invoke() }
        }
    }

    fun isConnected(): Boolean =
        try { socket?.isConnected == true } catch (_: Exception) { false }

    fun disconnect() {
        stopListening()
        val oldSocket = socket
        socket = null
        onDisconnectedCallback = null
        try { oldSocket?.close() } catch (_: Exception) { }
    }
}
