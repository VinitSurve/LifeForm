package com.lifeform.app.ui.anatomy

import android.annotation.SuppressLint
import android.view.Choreographer
import android.view.SurfaceView
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.android.filament.Skybox
import com.google.android.filament.utils.ModelViewer
import com.google.android.filament.utils.Utils
import java.nio.ByteBuffer

/**
 * Native Google Filament 3D GLB viewer rendering CC BY 4.0 BodyParts3D assets on Android.
 * Reuses a single ModelViewer instance across system switches and pauses rendering off-screen.
 */
@SuppressLint("ClickableViewAccessibility")
@Composable
fun FilamentAnatomyView(
    assetPath: String,
    isDarkTheme: Boolean = false,
    onLoadError: (String?) -> Unit = {},
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val surfaceView = remember { SurfaceView(context) }

    val modelViewer = remember {
        Utils.init()
        ModelViewer(surfaceView).also { viewer ->
            surfaceView.setOnTouchListener { _, event ->
                viewer.onTouchEvent(event)
                true
            }
        }
    }

    LaunchedEffect(isDarkTheme) {
        val (r, g, b) = if (isDarkTheme) Triple(0.05f, 0.08f, 0.14f) else Triple(0.96f, 0.97f, 0.99f)
        val previousSkybox = modelViewer.scene.skybox
        modelViewer.scene.skybox = Skybox.Builder()
            .color(r, g, b, 1.0f)
            .build(modelViewer.engine)
        previousSkybox?.let { modelViewer.engine.destroySkybox(it) }
    }

    LaunchedEffect(assetPath) {
        runCatching {
            modelViewer.destroyModel()
            context.assets.open(assetPath).use { stream ->
                val bytes = stream.readBytes()
                val buffer = ByteBuffer.allocateDirect(bytes.size).apply {
                    put(bytes)
                    rewind()
                }
                modelViewer.loadModelGlb(buffer)
                modelViewer.transformToUnitCube()
            }
            onLoadError(null)
        }.onFailure { err ->
            onLoadError(err.message ?: "Unable to load 3D anatomical mesh.")
        }
    }

    DisposableEffect(lifecycleOwner) {
        val choreographer = Choreographer.getInstance()
        var running = false
        val frameCallback = object : Choreographer.FrameCallback {
            override fun doFrame(frameTimeNanos: Long) {
                if (!running) return
                choreographer.postFrameCallback(this)
                modelViewer.render(frameTimeNanos)
            }
        }
        fun startLoop() {
            if (!running) {
                running = true
                choreographer.postFrameCallback(frameCallback)
            }
        }
        fun stopLoop() {
            running = false
            choreographer.removeFrameCallback(frameCallback)
        }

        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_RESUME -> startLoop()
                Lifecycle.Event.ON_PAUSE, Lifecycle.Event.ON_STOP -> stopLoop()
                else -> Unit
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        if (lifecycleOwner.lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) {
            startLoop()
        }

        onDispose {
            stopLoop()
            lifecycleOwner.lifecycle.removeObserver(observer)
            modelViewer.destroyModel()
        }
    }

    AndroidView(
        factory = { surfaceView },
        modifier = modifier,
    )
}
