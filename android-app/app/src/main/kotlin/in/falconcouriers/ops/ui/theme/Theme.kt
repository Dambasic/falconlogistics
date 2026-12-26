package `in`.falconcouriers.ops.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

val FalconPurple = Color(0xFF383080)
val FalconPurpleDark = Color(0xFF231F4D)
val FalconCoral = Color(0xFFFB9662)
val FalconCoralDark = Color(0xFFD9531E)
val FalconBg = Color(0xFFFCFBFF)
val FalconSurface = Color(0xFFF4F2FA)
val FalconInk = Color(0xFF18162B)
val FalconMuted = Color(0xFF5D5A78)
val FalconBorder = Color(0xFFE0DCEB)
val FalconGreen = Color(0xFF177245)
val FalconGreenBg = Color(0xFFE8F7EF)
val FalconRed = Color(0xFFB42318)
val FalconRedBg = Color(0xFFFEECEB)
val FalconAmber = Color(0xFFB54708)
val FalconAmberBg = Color(0xFFFFF4E5)

private val LightColors = lightColorScheme(
  primary = FalconPurple,
  onPrimary = Color.White,
  primaryContainer = FalconSurface,
  onPrimaryContainer = FalconPurpleDark,
  secondary = FalconCoral,
  onSecondary = FalconInk,
  secondaryContainer = Color(0xFFFFEFE6),
  onSecondaryContainer = FalconInk,
  background = FalconBg,
  onBackground = FalconInk,
  surface = Color.White,
  onSurface = FalconInk,
  surfaceVariant = FalconSurface,
  onSurfaceVariant = FalconMuted,
  outline = FalconBorder,
  error = FalconRed,
  onError = Color.White,
)

private val FalconTypography = Typography(
  headlineSmall = TextStyle(fontSize = 22.sp, fontWeight = FontWeight.Bold, color = FalconInk),
  titleLarge = TextStyle(fontSize = 19.sp, fontWeight = FontWeight.Bold, color = FalconInk),
  titleMedium = TextStyle(fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = FalconInk),
  bodyMedium = TextStyle(fontSize = 14.sp, lineHeight = 20.sp, color = FalconInk),
  bodySmall = TextStyle(fontSize = 12.sp, lineHeight = 16.sp, color = FalconMuted),
  labelLarge = TextStyle(fontSize = 14.sp, fontWeight = FontWeight.SemiBold),
)

@Composable
fun FalconLogisticsTheme(content: @Composable () -> Unit) {
  MaterialTheme(
    colorScheme = LightColors,
    typography = FalconTypography,
    content = content,
  )
}
