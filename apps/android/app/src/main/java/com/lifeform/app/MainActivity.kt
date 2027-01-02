package com.lifeform.app

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import com.lifeform.app.ui.LifeFormViewModel
import com.lifeform.app.ui.screens.*
import com.lifeform.app.ui.theme.LifeFormTheme

class MainActivity : ComponentActivity() {
    private val viewModel: LifeFormViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        viewModel.handleOAuthCallbackUri(intent?.data)

        setContent {
            LifeFormTheme {
                val state by viewModel.uiState.collectAsState()
                if (!state.isAuthenticated) {
                    AuthScreen(state = state, viewModel = viewModel)
                } else {
                    MainScaffold(viewModel = viewModel)
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        viewModel.handleOAuthCallbackUri(intent.data)
    }
}

@Composable
private fun MainScaffold(viewModel: LifeFormViewModel) {
    val state by viewModel.uiState.collectAsState()
    val navController = rememberNavController()
    val backStack by navController.currentBackStackEntryAsState()
    val currentRoute = backStack?.destination?.route ?: "overview"

    val tabs = listOf(
        Triple("overview", "Overview", Icons.Default.Home),
        Triple("anatomy", "3D Twin", Icons.Default.AccessibilityNew),
        Triple("records", "Records", Icons.Default.Description),
        Triple("simulator", "What If?", Icons.Default.Science),
        Triple("profile", "Profile", Icons.Default.Person),
    )

    Scaffold(
        bottomBar = {
            NavigationBar {
                tabs.forEach { (route, label, icon) ->
                    NavigationBarItem(
                        selected = currentRoute == route,
                        onClick = {
                            navController.navigate(route) {
                                popUpTo("overview") { saveState = true }
                                launchSingleTop = true
                                restoreState = true
                            }
                        },
                        icon = { Icon(icon, contentDescription = label) },
                        label = { Text(label) },
                    )
                }
            }
        },
    ) { padding ->
        NavHost(
            navController = navController,
            startDestination = "overview",
            modifier = Modifier.padding(padding),
        ) {
            composable("overview") { OverviewScreen(state = state, viewModel = viewModel) }
            composable("anatomy") { AnatomyScreen(state = state) }
            composable("records") { RecordsScreen(state = state, viewModel = viewModel) }
            composable("simulator") { SimulatorScreen() }
            composable("profile") { ProfileScreen(state = state, viewModel = viewModel) }
        }
    }
}
