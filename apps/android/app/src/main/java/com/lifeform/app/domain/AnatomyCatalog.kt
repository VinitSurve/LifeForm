package com.lifeform.app.domain

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

@Serializable
data class AnatomyOrganRecord(
    @SerialName("fma_id") val fmaId: String,
    @SerialName("node_name") val nodeName: String,
    val name: String,
    val description: String = "",
    @SerialName("mesh_ids") val meshIds: List<String> = emptyList(),
    @SerialName("face_count") val faceCount: Int = 0,
    @SerialName("center_m") val centerM: List<Double> = emptyList(),
)

@Serializable
data class AnatomySystemRecord(
    @SerialName("asset_id") val assetId: String,
    @SerialName("body_system") val bodySystem: String,
    @SerialName("anatomy_structure") val anatomyStructure: String = "",
    val description: String = "",
    val attribution: String = "BodyParts3D, DBCLS (CC BY 4.0)",
    @SerialName("web_public_path") val webPublicPath: String = "",
    @SerialName("size_kb") val sizeKb: Double = 0.0,
    val organs: List<AnatomyOrganRecord> = emptyList(),
) {
    val assetFileName: String
        get() = webPublicPath.substringAfterLast('/')

    val androidAssetPath: String
        get() = "anatomy/$assetFileName"
}

@Serializable
data class AnatomyManifestDocument(
    val schemaVersion: String = "1.0.0",
    val modelNotice: String = "",
    val assets: List<AnatomySystemRecord> = emptyList(),
)

data class AnatomyCoverageInfo(
    val tier: String,
    val summary: String,
    val limitation: String? = null,
)

data class LinkedHealthMetric(
    val metricType: String,
    val label: String,
    val latest: MeasurementPoint?,
    val count: Int,
)

object AnatomyCatalog {
    private val jsonParser = Json { ignoreUnknownKeys = true }

    private val systemMetrics = mapOf(
        "cardiovascular" to listOf(
            "heart_rate_bpm" to "Heart Rate",
            "systolic_mmhg" to "Systolic BP",
            "diastolic_mmhg" to "Diastolic BP",
            "total_cholesterol_mg_dl" to "Total Cholesterol",
        ),
        "digestive" to listOf(
            "fasting_glucose_mg_dl" to "Fasting Glucose",
            "hba1c_pct" to "HbA1c",
            "total_cholesterol_mg_dl" to "Total Cholesterol",
        ),
        "skeletal" to listOf(
            "weight_kg" to "Body Weight",
            "height_cm" to "Height",
            "daily_steps" to "Daily Steps",
        ),
        "muscular" to listOf(
            "weight_kg" to "Body Weight",
            "daily_steps" to "Daily Steps",
            "sleep_hours" to "Sleep Duration",
        ),
        "nervous" to listOf(
            "sleep_hours" to "Sleep Duration",
            "heart_rate_bpm" to "Heart Rate",
        ),
        "respiratory" to listOf(
            "daily_steps" to "Daily Steps",
            "heart_rate_bpm" to "Heart Rate",
        ),
        "urinary" to listOf(
            "systolic_mmhg" to "Systolic BP",
            "diastolic_mmhg" to "Diastolic BP",
        ),
        "reproductive" to emptyList(),
    )

    private val organOverrides = mapOf(
        "FMA7088" to listOf("heart_rate_bpm" to "Heart Rate", "systolic_mmhg" to "Systolic BP", "diastolic_mmhg" to "Diastolic BP"),
        "FMA3734" to listOf("systolic_mmhg" to "Systolic BP", "diastolic_mmhg" to "Diastolic BP", "total_cholesterol_mg_dl" to "Total Cholesterol"),
        "FMA7198" to listOf("fasting_glucose_mg_dl" to "Fasting Glucose", "hba1c_pct" to "HbA1c"),
        "FMA7197" to listOf("total_cholesterol_mg_dl" to "Total Cholesterol", "fasting_glucose_mg_dl" to "Fasting Glucose"),
        "FMA50801" to listOf("sleep_hours" to "Sleep Duration"),
    )

    fun parseManifest(rawJson: String): AnatomyManifestDocument =
        jsonParser.decodeFromString(AnatomyManifestDocument.serializer(), rawJson)

    fun filterBundledSystems(
        manifest: AnatomyManifestDocument,
        availableAssetFiles: Set<String>,
    ): List<AnatomySystemRecord> =
        manifest.assets.filter { availableAssetFiles.contains(it.assetFileName) }

    fun coverageFor(system: AnatomySystemRecord): AnatomyCoverageInfo = when (system.bodySystem) {
        "skeletal" -> AnatomyCoverageInfo("Full Frame", "${system.organs.size} structural bones", "Hands and feet omitted to keep GLB compact.")
        "cardiovascular" -> AnatomyCoverageInfo("Core", "${system.organs.size} heart, great vessels & major arteries", "Capillary beds and minor veins omitted for mobile LOD.")
        "respiratory" -> AnatomyCoverageInfo("Core", "${system.organs.size} airways, bronchi & lungs", "Larynx and pharynx omitted in source subset.")
        "digestive" -> AnatomyCoverageInfo("Core", "${system.organs.size} GI & hepatobiliary organs", "Sigmoid colon and spleen omitted.")
        "urinary" -> AnatomyCoverageInfo("Core", "${system.organs.size} upper & lower urinary structures (male reference urethra)")
        "nervous" -> AnatomyCoverageInfo("Partial", "${system.organs.size} cranial CNS & brainstem structures", "Spinal cord mesh covers upper cervical segment only.")
        "muscular" -> AnatomyCoverageInfo("Partial", "${system.organs.size} thoracic & trunk muscles", "Major limb muscle groups absent in subset.")
        "reproductive" -> AnatomyCoverageInfo("Minimal", "${system.organs.size} structure", "Contains prostate only; non-comprehensive reference.")
        else -> AnatomyCoverageInfo("Partial", "${system.organs.size} structures")
    }

    fun metricsForOrgan(
        bodySystem: String,
        fmaId: String?,
        measurements: List<MeasurementPoint>,
    ): List<LinkedHealthMetric> {
        val defs = (fmaId?.let { organOverrides[it] }) ?: systemMetrics[bodySystem].orEmpty()
        return defs.map { (type, label) ->
            val matching = measurements
                .filter { it.metricType == type }
                .sortedBy { it.recordedAtIso }
            LinkedHealthMetric(
                metricType = type,
                label = label,
                latest = matching.lastOrNull(),
                count = matching.size,
            )
        }
    }
}
