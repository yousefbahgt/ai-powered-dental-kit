package com.dentalkit.app

import android.annotation.SuppressLint
import android.content.Context
import android.net.Uri
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView

private val AiTeal = Color(0xFF53D7C7)
private val AiMuted = Color(0xFF9AAABD)

@SuppressLint("SetJavaScriptEnabled")
@Composable
fun AiPage() {
    val context = LocalContext.current
    val prefs = remember { context.getSharedPreferences("ai_page", Context.MODE_PRIVATE) }

    var urlInput by remember { mutableStateOf(prefs.getString("url", "") ?: "") }
    var loadedUrl by remember { mutableStateOf(urlInput) }
    var pendingCallback by remember { mutableStateOf<ValueCallback<Array<Uri>>?>(null) }

    // Gradio upload button -> phone gallery / files picker
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        pendingCallback?.onReceiveValue(if (uri != null) arrayOf(uri) else null)
        pendingCallback = null
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(12.dp)
    ) {
        Text("AI Caries Screening", color = AiTeal, fontSize = 18.sp)
        Spacer(Modifier.height(8.dp))

        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(
                value = urlInput,
                onValueChange = { urlInput = it },
                singleLine = true,
                label = { Text("Gradio link (xxxx.gradio.live)") },
                modifier = Modifier.weight(1f),
                colors = OutlinedTextFieldDefaults.colors(
                    focusedTextColor = Color.White,
                    unfocusedTextColor = Color.White,
                    focusedBorderColor = AiTeal,
                    unfocusedBorderColor = AiMuted,
                    focusedLabelColor = AiTeal,
                    unfocusedLabelColor = AiMuted
                )
            )
            Spacer(Modifier.width(8.dp))
            Button(
                onClick = {
                    val u = urlInput.trim()
                    if (u.isNotEmpty()) {
                        val fixed = if (u.startsWith("http")) u else "https://$u"
                        prefs.edit().putString("url", fixed).apply()
                        urlInput = fixed
                        loadedUrl = fixed
                    }
                },
                colors = ButtonDefaults.buttonColors(containerColor = AiTeal)
            ) { Text("Open", color = Color.Black) }
        }

        Spacer(Modifier.height(8.dp))

        if (loadedUrl.isBlank()) {
            Text(
                "Run the AI cell in Colab, copy the public link, paste it above, then press Open.",
                color = AiMuted,
                fontSize = 13.sp
            )
        } else {
            AndroidView(
                modifier = Modifier
                    .fillMaxWidth()
                    .weight(1f),
                factory = { ctx ->
                    WebView(ctx).apply {
                        settings.javaScriptEnabled = true
                        settings.domStorageEnabled = true
                        settings.allowContentAccess = true
                        settings.allowFileAccess = true
                        webViewClient = WebViewClient()
                        webChromeClient = object : WebChromeClient() {
                            override fun onShowFileChooser(
                                view: WebView?,
                                callback: ValueCallback<Array<Uri>>?,
                                params: FileChooserParams?
                            ): Boolean {
                                pendingCallback?.onReceiveValue(null)
                                pendingCallback = callback
                                return try {
                                    picker.launch("image/*")
                                    true
                                } catch (e: Exception) {
                                    pendingCallback = null
                                    callback?.onReceiveValue(null)
                                    false
                                }
                            }
                        }
                        tag = loadedUrl
                        loadUrl(loadedUrl)
                    }
                },
                update = { wv ->
                    if (wv.tag != loadedUrl) {
                        wv.tag = loadedUrl
                        wv.loadUrl(loadedUrl)
                    }
                }
            )
        }
    }
}
