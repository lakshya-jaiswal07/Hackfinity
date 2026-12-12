package com.crisisnet.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import com.crisisnet.app.ui.CrisisNetRoot
import com.crisisnet.app.ui.CrisisNetTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent { CrisisNetTheme { CrisisNetRoot() } }
    }
}
