package `in`.falconcouriers.ops.ui

import android.Manifest
import android.content.pm.PackageManager
import android.util.Log
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.OptIn
import androidx.camera.core.CameraSelector
import androidx.camera.core.ExperimentalGetImage
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.mlkit.vision.barcode.BarcodeScannerOptions
import com.google.mlkit.vision.barcode.BarcodeScanning
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.common.InputImage
import `in`.falconcouriers.ops.ui.theme.FalconCoral
import `in`.falconcouriers.ops.ui.theme.FalconPurple
import `in`.falconcouriers.ops.ui.theme.FalconSurface
import java.util.concurrent.Executors

@OptIn(ExperimentalGetImage::class)
@Composable
fun CameraBarcodeScannerCard(
  isCameraActive: Boolean,
  onToggleCamera: (Boolean) -> Unit,
  onBarcodeDetected: (String) -> Unit,
) {
  val context = LocalContext.current
  val lifecycleOwner = LocalLifecycleOwner.current

  var hasPermission by remember {
    mutableStateOf(
      ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
        PackageManager.PERMISSION_GRANTED
    )
  }

  val permissionLauncher = rememberLauncherForActivityResult(
    ActivityResultContracts.RequestPermission()
  ) { granted ->
    hasPermission = granted
    if (granted) onToggleCamera(true)
  }

  var lastDetectedAt by remember { mutableLongStateOf(0L) }

  Surface(
    modifier = Modifier.fillMaxWidth(),
    shape = RoundedCornerShape(16.dp),
    color = FalconSurface,
    border = BorderStroke(1.dp, Color(0xFFE0DCEB)),
  ) {
    Column(modifier = Modifier.padding(14.dp)) {
      Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
      ) {
        Column(modifier = Modifier.weight(1f)) {
          Text("Camera AWB Barcode Scanner", fontWeight = FontWeight.Bold, fontSize = 15.sp)
          Text(
            "Point camera at Code 128 barcode on Invoice or Bill-T",
            fontSize = 12.sp,
            color = Color(0xFF5D5A78),
          )
        }
        if (isCameraActive && hasPermission) {
          OutlinedButton(onClick = { onToggleCamera(false) }) {
            Text("Pause")
          }
        } else {
          Button(
            onClick = {
              if (hasPermission) {
                onToggleCamera(true)
              } else {
                permissionLauncher.launch(Manifest.permission.CAMERA)
              }
            },
            colors = ButtonDefaults.buttonColors(containerColor = FalconCoral, contentColor = Color(0xFF18162B)),
          ) {
            Text(if (hasPermission) "Start Camera" else "Allow Camera", fontWeight = FontWeight.Bold)
          }
        }
      }

      if (isCameraActive && hasPermission) {
        Spacer(modifier = Modifier.height(12.dp))
        val cameraExecutor = remember { Executors.newSingleThreadExecutor() }
        val scanner = remember {
          val opts = BarcodeScannerOptions.Builder()
            .setBarcodeFormats(
              Barcode.FORMAT_CODE_128,
              Barcode.FORMAT_CODE_39,
              Barcode.FORMAT_CODE_93,
              Barcode.FORMAT_QR_CODE,
              Barcode.FORMAT_EAN_13,
              Barcode.FORMAT_ITF,
            )
            .build()
          BarcodeScanning.getClient(opts)
        }

        DisposableEffect(Unit) {
          onDispose {
            runCatching { cameraExecutor.shutdown() }
            runCatching { scanner.close() }
          }
        }

        Box(
          modifier = Modifier
            .fillMaxWidth()
            .height(220.dp)
            .clip(RoundedCornerShape(14.dp))
            .background(Color.Black),
          contentAlignment = Alignment.Center,
        ) {
          AndroidView(
            modifier = Modifier.fillMaxSize(),
            factory = { ctx ->
              val previewView = PreviewView(ctx)
              val providerFuture = ProcessCameraProvider.getInstance(ctx)
              providerFuture.addListener(
                {
                  val cameraProvider = providerFuture.get()
                  val preview = Preview.Builder().build().also {
                    it.surfaceProvider = previewView.surfaceProvider
                  }
                  val analyzer = ImageAnalysis.Builder()
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .build()
                    .also { analysis ->
                      analysis.setAnalyzer(cameraExecutor) { imageProxy ->
                        val mediaImage = imageProxy.image
                        if (mediaImage == null) {
                          imageProxy.close()
                          return@setAnalyzer
                        }
                        val img = InputImage.fromMediaImage(mediaImage, imageProxy.imageInfo.rotationDegrees)
                        scanner.process(img)
                          .addOnSuccessListener { barcodes ->
                            val now = System.currentTimeMillis()
                            val hit = barcodes.firstOrNull { !it.rawValue.isNullOrBlank() }?.rawValue?.trim()
                            if (hit != null && now - lastDetectedAt > 1800L) {
                              lastDetectedAt = now
                              onBarcodeDetected(hit)
                            }
                          }
                          .addOnFailureListener { e ->
                            Log.w("FalconScanner", "Barcode scan error", e)
                          }
                          .addOnCompleteListener {
                            imageProxy.close()
                          }
                      }
                    }

                  try {
                    cameraProvider.unbindAll()
                    cameraProvider.bindToLifecycle(
                      lifecycleOwner,
                      CameraSelector.DEFAULT_BACK_CAMERA,
                      preview,
                      analyzer,
                    )
                  } catch (exc: Exception) {
                    Log.e("FalconScanner", "Camera bind failed", exc)
                  }
                },
                ContextCompat.getMainExecutor(ctx),
              )
              previewView
            },
          )

          Box(
            modifier = Modifier
              .fillMaxWidth(0.76f)
              .height(82.dp)
              .border(2.dp, FalconCoral, RoundedCornerShape(10.dp)),
          )
        }
      } else if (!hasPermission) {
        Spacer(modifier = Modifier.height(6.dp))
        Text(
          "Camera permission is optional — tap Allow Camera above for barcode scanning or type an AWB below.",
          fontSize = 12.sp,
          color = FalconPurple,
        )
      }
    }
  }
}
