package com.crisisnet.app

import com.crisisnet.app.map.Geo
import org.junit.Assert.assertEquals
import org.junit.Test

class GeoTest {
    @Test
    fun distanceBetweenKnownPoints() {
        // Bengaluru MG Road to Majestic: about 3.9 km
        val d = Geo.distanceMeters(12.9756, 77.6066, 12.9767, 77.5713)
        assertEquals(3830.0, d, 60.0)
        assertEquals(0.0, Geo.distanceMeters(12.97, 77.59, 12.97, 77.59), 0.001)
    }

    @Test
    fun compassDirections() {
        val (lat, lng) = 12.97 to 77.59
        val dir = { la: Double, ln: Double -> Geo.compassIndex(Geo.bearingDegrees(lat, lng, la, ln)) }
        assertEquals(0, dir(13.07, 77.59))   // north
        assertEquals(2, dir(12.97, 77.69))   // east
        assertEquals(4, dir(12.87, 77.59))   // south
        assertEquals(6, dir(12.97, 77.49))   // west
        assertEquals(1, dir(13.04, 77.66))   // north-east
        assertEquals(7, dir(13.04, 77.52))   // north-west
        assertEquals(0, Geo.compassIndex(359.0)) // wraps back to north
    }
}
