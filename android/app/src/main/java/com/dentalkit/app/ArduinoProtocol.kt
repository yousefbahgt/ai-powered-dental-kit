package com.dentalkit.app

/**
 * Text protocol shared with the Arduino Mega firmware (see docs/protocol.md).
 *
 * Kept free of Android classes so it can be unit tested on the JVM.
 */
object ArduinoProtocol {

    /** Last reported state of the unit, as decoded from one STAT line. */
    data class Status(
        val water: Boolean,
        val air: Boolean,
        val suction: Boolean,
        val led: Boolean,
        val drill: Int,
        val waterFloat: Int?,
        val wasteFloat: Int?,
        val pedal: Boolean,
    ) {
        /** WATER_FLOAT = 1 means the clean-water tank is full. */
        val waterTankFull: Boolean? get() = waterFloat?.let { it == 1 }

        /** WASTE_FLOAT uses an inverted code: 0 means the waste tank is full. */
        val wasteTankFull: Boolean? get() = wasteFloat?.let { it == 0 }
    }

    const val ALL_OFF = "OFF"
    const val QUERY = "Q"

    /** Splits `STAT,KEY=value,...` into a map. Returns null for any other line. */
    fun parseFields(line: String): Map<String, String>? {
        val trimmed = line.trim()
        if (!trimmed.startsWith("STAT,")) return null
        return trimmed.removePrefix("STAT,")
            .split(",")
            .mapNotNull { item ->
                val parts = item.split("=", limit = 2)
                if (parts.size == 2) parts[0].trim() to parts[1].trim() else null
            }
            .toMap()
    }

    /** Decodes a STAT line into [Status], or null if it is not a status line. */
    fun parseStatus(line: String): Status? {
        val f = parseFields(line) ?: return null
        if (f.isEmpty()) return null
        return Status(
            water = f["WATER"] == "1",
            air = f["AIR"] == "1",
            suction = f["SUCTION"] == "1",
            led = f["LED"] == "1",
            drill = f["DRILL"]?.toIntOrNull()?.coerceIn(0, 255) ?: 0,
            waterFloat = f["WATER_FLOAT"]?.toIntOrNull(),
            wasteFloat = f["WASTE_FLOAT"]?.toIntOrNull(),
            pedal = f["PEDAL"] == "1",
        )
    }

    /** Micromotor speed command, clamped to the 0..255 PWM range. */
    fun drillCommand(speed: Int): String = "D:${speed.coerceIn(0, 255)}"

    fun water(on: Boolean) = if (on) "W1" else "W0"
    fun air(on: Boolean) = if (on) "A1" else "A0"
    fun waterAndAir(on: Boolean) = if (on) "B1" else "B0"
    fun suction(on: Boolean) = if (on) "S1" else "S0"
    fun curingLed(on: Boolean) = if (on) "L1" else "L0"
}
