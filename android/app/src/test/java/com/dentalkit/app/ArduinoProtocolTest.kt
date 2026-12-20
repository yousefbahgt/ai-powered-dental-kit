package com.dentalkit.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ArduinoProtocolTest {

    private val line = "STAT,WATER=1,AIR=0,SUCTION=1,DRILL=120,LED=0,WATER_FLOAT=1,WASTE_FLOAT=0,PEDAL=1"

    @Test
    fun parsesFirmwareStatusLine() {
        val s = ArduinoProtocol.parseStatus(line)!!
        assertTrue(s.water)
        assertFalse(s.air)
        assertTrue(s.suction)
        assertFalse(s.led)
        assertEquals(120, s.drill)
        assertTrue(s.pedal)
    }

    @Test
    fun decodesTankFloats() {
        val s = ArduinoProtocol.parseStatus(line)!!
        assertEquals(true, s.waterTankFull)
        assertEquals(true, s.wasteTankFull) // WASTE_FLOAT=0 means full
        val empty = ArduinoProtocol.parseStatus("STAT,WATER_FLOAT=0,WASTE_FLOAT=1")!!
        assertEquals(false, empty.waterTankFull)
        assertEquals(false, empty.wasteTankFull)
    }

    @Test
    fun toleratesLineEndingsAndClampsDrill() {
        val s = ArduinoProtocol.parseStatus("STAT,DRILL=999\r\n")!!
        assertEquals(255, s.drill)
        assertNull(s.waterTankFull)
    }

    @Test
    fun ignoresOtherLines() {
        assertNull(ArduinoProtocol.parseStatus(""))
        assertNull(ArduinoProtocol.parseStatus("DENTAL UNIT READY - USB DASHBOARD"))
        assertNull(ArduinoProtocol.parseStatus("STAT,"))
    }

    @Test
    fun buildsCommands() {
        assertEquals("D:0", ArduinoProtocol.drillCommand(-5))
        assertEquals("D:255", ArduinoProtocol.drillCommand(300))
        assertEquals("W1", ArduinoProtocol.water(true))
        assertEquals("B0", ArduinoProtocol.waterAndAir(false))
        assertEquals("L1", ArduinoProtocol.curingLed(true))
    }
}
