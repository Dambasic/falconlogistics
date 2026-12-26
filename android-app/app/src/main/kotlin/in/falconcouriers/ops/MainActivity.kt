package `in`.falconcouriers.ops

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import `in`.falconcouriers.ops.ui.FalconRootApp
import `in`.falconcouriers.ops.ui.FalconViewModel
import `in`.falconcouriers.ops.ui.theme.FalconLogisticsTheme

class MainActivity : ComponentActivity() {
  private val vm: FalconViewModel by viewModels()

  override fun onCreate(savedInstanceState: Bundle?) {
    super.onCreate(savedInstanceState)
    enableEdgeToEdge()
    setContent {
      FalconLogisticsTheme {
        FalconRootApp(vm = vm)
      }
    }
  }
}
