package com.lifeform.app

import com.lifeform.app.domain.AnatomyCatalog
import com.lifeform.app.domain.MeasurementPoint
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class AnatomyCatalogTest {
    private val sampleManifest = """
        {
          "schemaVersion": "1.0.0",
          "modelNotice": "Generic BodyParts3D atlas",
          "assets": [
            {
              "asset_id": "bp3d-cardiovascular-v1",
              "body_system": "cardiovascular",
              "anatomy_structure": "Cardiovascular System",
              "description": "Heart and vessels",
              "web_public_path": "/anatomy/cardiovascular.glb",
              "size_kb": 1463.4,
              "organs": [
                { "fma_id": "FMA7088", "node_name": "FMA7088__Heart", "name": "Heart", "description": "Pumps blood.", "center_m": [0.01, 0.30, -0.01] }
              ]
            },
            {
              "asset_id": "bp3d-reproductive-v1",
              "body_system": "reproductive",
              "anatomy_structure": "Reproductive System",
              "description": "Prostate only",
              "web_public_path": "/anatomy/reproductive.glb",
              "size_kb": 9.7,
              "organs": [
                { "fma_id": "FMA9600", "node_name": "FMA9600__Prostate", "name": "Prostate", "description": "Prostate gland." }
              ]
            }
          ]
        }
    """.trimIndent()

    @Test
    fun parsesManifestAndFiltersToBundledAssets() {
        val doc = AnatomyCatalog.parseManifest(sampleManifest)
        assertEquals(2, doc.assets.size)

        val bundled = AnatomyCatalog.filterBundledSystems(doc, setOf("cardiovascular.glb"))
        assertEquals(1, bundled.size)
        assertEquals("anatomy/cardiovascular.glb", bundled[0].androidAssetPath)

        val reproCov = AnatomyCatalog.coverageFor(doc.assets[1])
        assertEquals("Minimal", reproCov.tier)
        assertTrue(reproCov.limitation!!.contains("prostate"))
    }

    @Test
    fun mapsOnlyRelevantMeasurementsAndHandlesEmptyState() {
        val measurements = listOf(
            MeasurementPoint("1", "heart_rate_bpm", 70.0, "bpm", "2027-01-01T08:00:00Z", "manual"),
            MeasurementPoint("2", "heart_rate_bpm", 74.0, "bpm", "2027-01-02T08:00:00Z", "device"),
            MeasurementPoint("3", "fasting_glucose_mg_dl", 95.0, "mg/dL", "2027-01-02T08:00:00Z", "lab"),
        )
        val heartMetrics = AnatomyCatalog.metricsForOrgan("cardiovascular", "FMA7088", measurements)
        assertEquals(listOf("heart_rate_bpm", "systolic_mmhg", "diastolic_mmhg"), heartMetrics.map { it.metricType })
        assertEquals(74.0, heartMetrics[0].latest?.value ?: 0.0, 0.001)
        assertEquals(2, heartMetrics[0].count)
        assertNull(heartMetrics[1].latest)

        val reproMetrics = AnatomyCatalog.metricsForOrgan("reproductive", "FMA9600", measurements)
        assertTrue(reproMetrics.isEmpty())
    }
}
