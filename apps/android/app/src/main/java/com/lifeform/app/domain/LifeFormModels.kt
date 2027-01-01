package com.lifeform.app.domain

import kotlinx.serialization.Serializable
import kotlin.math.abs
import kotlin.math.round

@Serializable
data class UserProfile(
    val displayName: String = "",
    val dateOfBirth: String = "",
    val biologicalSexContext: String = "unspecified",
    val heightCm: Double? = null,
    val weightKg: Double? = null,
    val unitSystem: String = "metric",
    val personalGoals: String = "",
    val consentAnalytics: Boolean = true,
    val consentAiExplanations: Boolean = true,
)

@Serializable
data class MeasurementPoint(
    val id: String,
    val metricType: String,
    val value: Double,
    val unit: String,
    val recordedAtIso: String,
    val source: String,
    val verificationStatus: String = "manual_entry",
)

@Serializable
data class HealthDocumentItem(
    val id: String,
    val fileName: String,
    val category: String = "lab_report",
    val capturedAtIso: String,
    val note: String = "",
    val verificationStatus: String = "unverified_ocr",
)

@Serializable
data class VaultState(
    val profile: UserProfile = UserProfile(),
    val measurements: List<MeasurementPoint> = emptyList(),
    val documents: List<HealthDocumentItem> = emptyList(),
)

data class BmiContext(
    val bmi: Double,
    val category: String,
    val limitations: String,
)

data class MetricBaselineSummary(
    val metricType: String,
    val unit: String,
    val count: Int,
    val latestValue: Double,
    val meanValue: Double,
    val trendDirection: String,
    val completeness: String,
)

data class WhatIfOutcome(
    val mode: String,
    val metrics: Map<String, String>,
    val guidelineNote: String,
    val cannotPredict: String,
)

object LifeFormAnalytics {
    fun computeBmi(heightCm: Double?, weightKg: Double?): BmiContext? {
        if (heightCm == null || weightKg == null || heightCm <= 0.0 || weightKg <= 0.0) return null
        val hM = heightCm / 100.0
        val bmi = round((weightKg / (hM * hM)) * 100.0) / 100.0
        val cat = when {
            bmi < 18.5 -> "Below standard reference band (< 18.5 kg/m²)"
            bmi < 25.0 -> "Within standard WHO general adult band (18.5–24.9 kg/m²)"
            bmi < 30.0 -> "Above standard general adult band (25.0–29.9 kg/m²)"
            else -> "Markedly above standard general adult band (>= 30.0 kg/m²)"
        }
        return BmiContext(
            bmi = bmi,
            category = cat,
            limitations = "BMI is a weight/height ratio only and does not distinguish muscle from fat mass.",
        )
    }

    fun summarizeMetrics(points: List<MeasurementPoint>): List<MetricBaselineSummary> {
        return points.groupBy { it.metricType }.entries.sortedBy { it.key }.map { (type, list) ->
            val ordered = list.sortedBy { it.recordedAtIso }
            val count = ordered.size
            val mean = ordered.map { it.value }.average()
            val latest = ordered.last()
            val trend = if (count < 3) {
                "insufficient_data"
            } else {
                val diff = latest.value - ordered.first().value
                val rel = abs(diff) / maxOf(abs(mean), 1e-6)
                when {
                    rel < 0.02 -> "stable"
                    diff > 0 -> "increasing"
                    else -> "decreasing"
                }
            }
            val completeness = when {
                count < 3 -> "insufficient"
                count < 6 -> "limited"
                else -> "adequate"
            }
            MetricBaselineSummary(
                metricType = type,
                unit = latest.unit,
                count = count,
                latestValue = round(latest.value * 100.0) / 100.0,
                meanValue = round(mean * 100.0) / 100.0,
                trendDirection = trend,
                completeness = completeness,
            )
        }
    }
}

object WhatIfEngine {
    fun simulateSugarIntake(dailyGrams: Double, days: Int, mode: String): WhatIfOutcome {
        val totalG = round(dailyGrams * days * 10.0) / 10.0
        val totalKcal = round(totalG * 4.0 * 10.0) / 10.0
        val excessAbove25 = round(maxOf(0.0, dailyGrams - 25.0) * days * 10.0) / 10.0
        return WhatIfOutcome(
            mode = mode,
            metrics = mapOf(
                "Daily Sugar" to "$dailyGrams g/day",
                "Cumulative ($days d)" to "$totalG g",
                "Energy Equivalent" to "$totalKcal kcal",
                "Excess >25 g/d WHO Target" to "$excessAbove25 g",
            ),
            guidelineNote = if (mode == "evidence_based") {
                "Compared against WHO free-sugar thresholds (<50 g/day strong, ~25 g/day conditional on 2,000 kcal diet)."
            } else {
                "Exploratory mode: assumes constant daily intake without dietary compensation or metabolic variation."
            },
            cannotPredict = "Cannot predict disease onset, diabetes, or organ damage in $days days.",
        )
    }

    fun simulateDailyWalking(baselineSteps: Int, targetSteps: Int, days: Int, mode: String): WhatIfOutcome {
        val delta = targetSteps - baselineSteps
        val totalExtra = delta * days
        val weeklyMin = round((targetSteps / 100.0) * 7.0)
        return WhatIfOutcome(
            mode = mode,
            metrics = mapOf(
                "Daily Step Delta" to "${if (delta >= 0) "+" else ""}$delta steps/day",
                "Cumulative Extra ($days d)" to "$totalExtra steps",
                "Est. Weekly Moderate Min" to "${weeklyMin.toInt()} min/wk",
            ),
            guidelineNote = "WHO recommends 150–300 min/week of moderate aerobic activity (~100 steps/min cadence estimate).",
            cannotPredict = "Cannot guarantee blood pressure, weight, or VO2max outcomes after $days days.",
        )
    }
}
