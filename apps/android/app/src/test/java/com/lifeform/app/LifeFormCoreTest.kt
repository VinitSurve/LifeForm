package com.lifeform.app

import com.lifeform.app.domain.LifeFormAnalytics
import com.lifeform.app.domain.MeasurementPoint
import com.lifeform.app.domain.WhatIfEngine
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class LifeFormCoreTest {

    @Test
    fun `computes BMI context with clinical limitations`() {
        val bmi = LifeFormAnalytics.computeBmi(175.0, 70.0)
        assertNotNull(bmi)
        assertEquals(22.86, bmi!!.bmi, 0.01)
        assertTrue(bmi.limitations.contains("muscle"))
    }

    @Test
    fun `marks fewer than 3 points as insufficient data`() {
        val summaries = LifeFormAnalytics.summarizeMetrics(
            listOf(
                MeasurementPoint("1", "heart_rate_bpm", 70.0, "bpm", "2027-01-01T08:00:00Z", "Watch"),
                MeasurementPoint("2", "heart_rate_bpm", 74.0, "bpm", "2027-01-02T08:00:00Z", "Watch"),
            )
        )
        assertEquals(1, summaries.size)
        assertEquals("insufficient_data", summaries[0].trendDirection)
        assertEquals("insufficient", summaries[0].completeness)
    }

    @Test
    fun `sugar simulation computes deterministic total without disease claims`() {
        val out = WhatIfEngine.simulateSugarIntake(dailyGrams = 60.0, days = 30, mode = "evidence_based")
        assertEquals("1800.0 g", out.metrics["Cumulative (30 d)"])
        assertEquals("7200.0 kcal", out.metrics["Energy Equivalent"])
        assertTrue(out.cannotPredict.contains("Cannot predict disease"))
    }
}
