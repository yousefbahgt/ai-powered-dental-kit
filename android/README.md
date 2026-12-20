# Android app: Dental Training Kit

Kotlin + Jetpack Compose app that controls the kit over Bluetooth (HC-05, Serial Port Profile) and opens the AI screening service.

![App screens](../docs/images/app/app_1.jpg)

| Page | What it does |
| --- | --- |
| Dashboard | Last reported state of every output and the micromotor speed, ALL SYSTEMS OFF |
| Control | Hold-to-run water, air and water + air; suction and curing LED switches; micromotor slider; ALL SYSTEMS OFF |
| Monitor | Clean-water and waste tank states, last message from the unit |
| Training | Step-by-step instructions for students |
| AI | Paste the Gradio link and run the caries screening inside the app (WebView with gallery upload) |

![App flow](../docs/diagrams/app.png)

## Build

Requirements: Android Studio (recent), JDK 17 or newer, Android SDK platform 37. The Gradle wrapper downloads the rest.

```bash
cd android
./gradlew assembleDebug        # Windows: gradlew.bat assembleDebug
# APK: app/build/outputs/apk/debug/app-debug.apk
```

Or open the `android` folder in Android Studio and press **Run**.

Unit tests (status parsing and command strings in `ArduinoProtocol.kt`):

```bash
./gradlew testDebugUnitTest
```

## Use

1. Pair the phone with the HC-05 in the Android Bluetooth settings (default PIN is usually `1234`).
2. Open the app, grant the Bluetooth permissions and press **CONNECT**.
3. Every control stays disabled until the link is up, and the dashboard always shows the state reported by the unit, not the state the app asked for.
4. For AI screening, start the screening app (see [`ai/README.md`](../ai/README.md)), copy the `*.gradio.live` link and paste it in the **AI** tab.

| Item | Value |
| --- | --- |
| Package | `com.dentalkit.app` |
| Min SDK | 26 (Android 8.0) |
| Target SDK | 37 |
| Permissions | `BLUETOOTH_CONNECT` (Android 12+), `BLUETOOTH` / `BLUETOOTH_ADMIN` (Android 11 and below), `INTERNET` (AI tab) |
| Main files | `MainActivity.kt` (UI and pages), `BluetoothController.kt` (SPP link), `ArduinoProtocol.kt` (status parsing, commands), `AiPage.kt` (AI tab) |
