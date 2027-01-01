package com.lifeform.app.ui.anatomy

import android.annotation.SuppressLint
import android.view.Choreographer
import android.view.SurfaceView
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import com.google.android.filament.utils.ModelViewer
import com.google.android.filament.utils.Utils
import java.nio.ByteBuffer

/**
 * Native Google Filament 3D GLB viewer rendering CC BY 4.0 BodyParts3D assets on Android.
 */
@SuppressLint("ClickableViewAccessibility")
@Composable
fun FilamentAnatomyView(
    assetPath: String,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val surfaceView = remember { SurfaceView(context) }

    DisposableEffect(assetPath) {
        Utils.init()
        val modelViewer = ModelViewer(surfaceView)
        surfaceView.setOnTouchListener { _, event ->
            modelViewer.onTouchEvent(event)
            true
        }

        // Load requested GLB buffer from bundled assets (lazy per system)
        runCatching {
            context.assets.open(assetPath).use { stream ->
                val bytes = stream.readBytes()
                val buffer = ByteBuffer.allocateDirect(bytes.size).apply {
                    put(bytes)
                    rewind()
                }
                modelViewer.loadModelGlb(buffer)
                modelViewer.transformToUnitCube()
            }
        }

        modelViewer.scene.skybox = com.google.android.filament.Skybox.Builder()
            .color(0.95f, 0.97f, 0.99f, 1.0f)
            .build(modelViewer.engine)

        val choreographer = Choreographer.getInstance()
        val frameCallback = object : Choreographer.FrameCallback {
            override fun doFrame(frameTimeNanos: Long) {
                choreographer.postFrameCallback(this)
                modelViewer.render(frameTimeNanos)
            }
        }
        choreographer.postFrameCallback(frameCallback)

        onDispose {
            choreographer.removeFrameCallback(frameCallback)
        }
    }

    AndroidView(
        factory = { surfaceView },
        modifier = modifier,
    )
}
