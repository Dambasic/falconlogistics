package `in`.falconcouriers.ops.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.ui.graphics.asImageBitmap
import android.graphics.Bitmap
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExposedDropdownMenuBox
import androidx.compose.material3.ExposedDropdownMenuDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.MenuAnchorType
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.core.content.ContextCompat
import kotlinx.coroutines.launch
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import org.json.JSONObject
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.core.content.FileProvider
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import `in`.falconcouriers.ops.R
import `in`.falconcouriers.ops.data.AppOptions
import `in`.falconcouriers.ops.data.BoxDimension
import `in`.falconcouriers.ops.data.CreateShipmentDraft
import `in`.falconcouriers.ops.data.FalconApiClient
import `in`.falconcouriers.ops.data.InvoiceEntry
import `in`.falconcouriers.ops.data.ParcelEntry
import `in`.falconcouriers.ops.data.ShipmentDetail
import `in`.falconcouriers.ops.data.ShipmentSummary
import `in`.falconcouriers.ops.ui.theme.FalconAmber
import `in`.falconcouriers.ops.ui.theme.FalconAmberBg
import `in`.falconcouriers.ops.ui.theme.FalconBg
import `in`.falconcouriers.ops.ui.theme.FalconBorder
import `in`.falconcouriers.ops.ui.theme.FalconCoral
import `in`.falconcouriers.ops.ui.theme.FalconGreen
import `in`.falconcouriers.ops.ui.theme.FalconGreenBg
import `in`.falconcouriers.ops.ui.theme.FalconInk
import `in`.falconcouriers.ops.ui.theme.FalconMuted
import `in`.falconcouriers.ops.ui.theme.FalconPurple
import `in`.falconcouriers.ops.ui.theme.FalconRed
import `in`.falconcouriers.ops.ui.theme.FalconRedBg
import `in`.falconcouriers.ops.ui.theme.FalconSurface
import java.io.File
import java.text.NumberFormat
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable
fun FalconRootApp(vm: FalconViewModel) {
  val state by vm.ui.collectAsState()
  val context = LocalContext.current
  val lifecycleOwner = LocalLifecycleOwner.current

  LaunchedEffect(state.toastMessage) {
    state.toastMessage?.let { msg ->
      Toast.makeText(context, msg, Toast.LENGTH_SHORT).show()
      vm.clearToast()
    }
  }

  DisposableEffect(lifecycleOwner, state.user) {
    val obs = LifecycleEventObserver { _, event ->
      if (event == Lifecycle.Event.ON_RESUME && state.user != null) {
        vm.refreshWorkspaceData(silent = true)
      }
    }
    lifecycleOwner.lifecycle.addObserver(obs)
    onDispose { lifecycleOwner.lifecycle.removeObserver(obs) }
  }

  if (state.initializing) {
    Box(modifier = Modifier.fillMaxSize().background(FalconBg), contentAlignment = Alignment.Center) {
      Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Image(
          painter = painterResource(R.drawable.falcon_logo),
          contentDescription = "Falcon Logistics",
          modifier = Modifier.size(84.dp),
        )
        Spacer(modifier = Modifier.height(14.dp))
        CircularProgressIndicator(color = FalconPurple)
        Spacer(modifier = Modifier.height(10.dp))
        Text("Syncing with Falcon Logistics...", color = FalconMuted, fontSize = 13.sp)
      }
    }
    return
  }

  if (state.user == null) {
    AuthAndTrackScreen(state = state, vm = vm)
  } else {
    WorkspaceScaffold(state = state, vm = vm)
  }

  state.selectedShipment?.let { detail ->
    ShipmentDetailDialog(
      shipment = detail,
      canWrite = state.user?.canWrite == true,
      statuses = state.options.statuses,
      serverUrl = state.serverUrl,
      isGeneratingPdf = state.isGeneratingPdf,
      onDismiss = { vm.closeShipmentDetail() },
      onEdit = { vm.openEditShipment(detail) },
      onUpdateStatus = { newStatus, loc, note ->
        vm.updateShipmentStatus(detail.id, newStatus, loc, note)
      },
      onUploadReceipt = { uri ->
        vm.uploadReceiptFromUri(detail.id, uri, context)
      },
      onOpenInvoice = { vm.exportShipmentDocument(detail, DocumentKind.INVOICE) },
      onOpenBillT = { vm.exportShipmentDocument(detail, DocumentKind.BILLT) },
      onDownloadSingleInvoicePdf = { idx, inv, ctx -> vm.exportSingleInvoicePdf(idx, inv, ctx) },
      onDownloadAllInvoicesZip = { invs, ctx -> vm.exportAllInvoicesZip(invs, ctx) },
      onToggleArchive = { vm.archiveOrRestoreShipment(detail) },
      onDeletePermanently = { vm.deleteShipmentPermanently(detail) },
    )
  }

  state.previewPdfArtifact?.let { artifact ->
    PdfPreviewDialog(
      artifact = artifact,
      onDismiss = { vm.closePdfPreview() },
    )
  }

  if (state.showCreateSheet) {
    key(state.editingShipment?.id ?: -1) {
      ShipmentFormDialog(
        existing = state.editingShipment,
        options = state.options,
        defaultBranch = state.user?.branch ?: "Pune",
        isGeneratingPdf = state.isGeneratingPdf,
        serverFieldErrors = state.shipmentFormFieldErrors,
        serverErrorMessage = state.shipmentFormErrorText,
        onClearServerError = { key -> vm.clearShipmentFieldError(key) },
        onDismiss = { vm.closeCreateShipment() },
        onSave = { draft -> vm.saveShipment(state.editingShipment?.id, draft) },
        onDownloadSingleInvoicePdf = { idx, inv, ctx -> vm.exportSingleInvoicePdf(idx, inv, ctx) },
        onDownloadAllInvoicesZip = { invs, ctx -> vm.exportAllInvoicesZip(invs, ctx) },
      )
    }
  }
}

@Composable
private fun AuthAndTrackScreen(state: FalconUiState, vm: FalconViewModel) {
  var email by remember { mutableStateOf("admin@falconlogistics.local") }
  var password by remember { mutableStateOf("") }
  var trackAwb by remember { mutableStateOf("") }

  Column(
    modifier = Modifier
      .fillMaxSize()
      .background(FalconBg)
      .verticalScroll(rememberScrollState())
      .padding(horizontal = 20.dp, vertical = 28.dp),
    verticalArrangement = Arrangement.spacedBy(16.dp),
  ) {
    Spacer(modifier = Modifier.height(8.dp))
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
      Surface(
        shape = RoundedCornerShape(14.dp),
        color = Color.White,
        border = BorderStroke(1.dp, FalconBorder),
        modifier = Modifier.size(62.dp),
      ) {
        Image(
          painter = painterResource(R.drawable.falcon_logo),
          contentDescription = "Falcon Logistics",
          modifier = Modifier.padding(6.dp),
          contentScale = ContentScale.Fit,
        )
      }
      Column {
        Text("Falcon Logistics", fontSize = 23.sp, fontWeight = FontWeight.ExtraBold, color = FalconPurple)
        Text("Mobile Operations & Scanner", fontSize = 13.sp, color = FalconMuted)
      }
    }

    // Sign-in card
    Surface(
      shape = RoundedCornerShape(18.dp),
      color = Color.White,
      border = BorderStroke(1.dp, FalconBorder),
      modifier = Modifier.fillMaxWidth(),
    ) {
      Column(modifier = Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("Team Sign-In", fontWeight = FontWeight.Bold, fontSize = 18.sp, color = FalconInk)
        Text(
          "Sign in with your Falcon team credentials. All bookings, scans, and POD receipts stay synced with the website.",
          fontSize = 12.sp,
          color = FalconMuted,
        )

        OutlinedTextField(
          value = email,
          onValueChange = { email = it },
          label = { Text("Email address") },
          singleLine = true,
          modifier = Modifier.fillMaxWidth(),
          keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email, imeAction = ImeAction.Next),
        )

        OutlinedTextField(
          value = password,
          onValueChange = { password = it },
          label = { Text("Password") },
          singleLine = true,
          visualTransformation = PasswordVisualTransformation(),
          modifier = Modifier.fillMaxWidth(),
          keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
          keyboardActions = KeyboardActions(onDone = { vm.login(email, password) }),
        )

        state.authError?.let { err ->
          Surface(color = FalconRedBg, shape = RoundedCornerShape(10.dp), modifier = Modifier.fillMaxWidth()) {
            Text(err, color = FalconRed, fontSize = 12.sp, modifier = Modifier.padding(10.dp))
          }
        }

        Button(
          onClick = { vm.login(email, password) },
          enabled = !state.isSigningIn,
          modifier = Modifier.fillMaxWidth().height(48.dp),
          colors = ButtonDefaults.buttonColors(containerColor = FalconPurple),
          shape = RoundedCornerShape(12.dp),
        ) {
          if (state.isSigningIn) {
            CircularProgressIndicator(modifier = Modifier.size(18.dp), color = Color.White, strokeWidth = 2.dp)
            Spacer(modifier = Modifier.width(8.dp))
          }
          Text("Sign in to Operations", fontWeight = FontWeight.Bold)
        }
      }
    }

    // Quick public tracking card
    Surface(
      shape = RoundedCornerShape(18.dp),
      color = FalconSurface,
      border = BorderStroke(1.dp, FalconBorder),
      modifier = Modifier.fillMaxWidth(),
    ) {
      Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Quick Customer Tracking", fontWeight = FontWeight.Bold, fontSize = 16.sp, color = FalconInk)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
          OutlinedTextField(
            value = trackAwb,
            onValueChange = { trackAwb = it },
            label = { Text("Enter AWB") },
            singleLine = true,
            modifier = Modifier.weight(1f),
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
            keyboardActions = KeyboardActions(onSearch = { vm.lookupPublicTrack(trackAwb) }),
          )
          Button(
            onClick = { vm.lookupPublicTrack(trackAwb) },
            enabled = !state.isPublicTracking,
            colors = ButtonDefaults.buttonColors(containerColor = FalconCoral, contentColor = FalconInk),
            modifier = Modifier.height(52.dp),
          ) {
            Text("Track", fontWeight = FontWeight.Bold)
          }
        }
        state.publicTrackError?.let { err ->
          Text(err, color = FalconRed, fontSize = 12.sp)
        }
        state.publicTrackResult?.let { tr ->
          Surface(color = Color.White, shape = RoundedCornerShape(12.dp), border = BorderStroke(1.dp, FalconBorder)) {
            Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
              Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text(tr.awb, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold)
                StatusBadgeChip(tr.status)
              }
              Text("${tr.origin} → ${tr.destination} · ${tr.courierCompany}", fontSize = 13.sp, color = FalconMuted)
              tr.events.forEach { ev ->
                Text("• ${ev.status} (${ev.location.ifBlank { "Hub" }}) — ${ev.note}", fontSize = 12.sp)
              }
            }
          }
        }
      }
    }
  }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun WorkspaceScaffold(state: FalconUiState, vm: FalconViewModel) {
  Scaffold(
    containerColor = FalconBg,
    topBar = {
      TopAppBar(
        colors = TopAppBarDefaults.topAppBarColors(containerColor = Color.White),
        title = {
          Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Image(
              painter = painterResource(R.drawable.falcon_logo),
              contentDescription = null,
              modifier = Modifier.size(34.dp),
              contentScale = ContentScale.Fit,
            )
            Column {
              Text("Falcon Logistics", fontWeight = FontWeight.ExtraBold, fontSize = 16.sp, color = FalconPurple)
              val sub = state.lastSyncedLabel.ifBlank { state.serverUrl }
              Text(
                sub,
                fontSize = 11.sp,
                color = if (state.serverReachable == false) FalconRed else FalconGreen,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
              )
            }
          }
        },
        actions = {
          OutlinedButton(
            onClick = { vm.setTab(AppTab.SCAN) },
            contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
            border = BorderStroke(1.dp, FalconCoral),
          ) {
            Text("Scan", fontSize = 12.sp, fontWeight = FontWeight.Bold, color = FalconInk)
          }
          IconButton(onClick = { vm.refreshWorkspaceData() }) {
            if (state.isSyncing) {
              CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp, color = FalconPurple)
            } else {
              Icon(Icons.Default.Refresh, contentDescription = "Sync now", tint = FalconPurple)
            }
          }
        },
      )
    },
    bottomBar = {
      NavigationBar(containerColor = Color.White) {
        val navColors = NavigationBarItemDefaults.colors(
          selectedIconColor = FalconPurple,
          selectedTextColor = FalconPurple,
          indicatorColor = FalconSurface,
        )
        NavigationBarItem(
          selected = state.activeTab == AppTab.OVERVIEW,
          onClick = { vm.setTab(AppTab.OVERVIEW) },
          icon = { Icon(Icons.Default.Home, contentDescription = null) },
          label = { Text("Overview") },
          colors = navColors,
        )
        NavigationBarItem(
          selected = state.activeTab == AppTab.SHIPMENTS,
          onClick = { vm.setTab(AppTab.SHIPMENTS) },
          icon = { Icon(Icons.AutoMirrored.Filled.List, contentDescription = null) },
          label = { Text("Shipments") },
          colors = navColors,
        )
        NavigationBarItem(
          selected = state.activeTab == AppTab.SCAN,
          onClick = { vm.setTab(AppTab.SCAN) },
          icon = { Icon(Icons.Default.Search, contentDescription = null) },
          label = { Text("Scan AWB") },
          colors = navColors,
        )
        NavigationBarItem(
          selected = state.activeTab == AppTab.SETTINGS,
          onClick = { vm.setTab(AppTab.SETTINGS) },
          icon = { Icon(Icons.Default.Settings, contentDescription = null) },
          label = { Text("Settings") },
          colors = navColors,
        )
      }
    },
    floatingActionButton = {
      if (state.activeTab == AppTab.SHIPMENTS && state.user?.canWrite == true) {
        FloatingActionButton(
          onClick = { vm.openCreateShipment() },
          containerColor = FalconPurple,
          contentColor = Color.White,
        ) {
          Icon(Icons.Default.Add, contentDescription = "Create shipment")
        }
      }
    },
  ) { innerPadding ->
    Box(modifier = Modifier.padding(innerPadding).fillMaxSize()) {
      when (state.activeTab) {
        AppTab.OVERVIEW -> OverviewTab(state = state, vm = vm)
        AppTab.SHIPMENTS -> ShipmentsTab(state = state, vm = vm)
        AppTab.SCAN -> ScanAwbTab(state = state, vm = vm)
        AppTab.SETTINGS -> SettingsTab(state = state, vm = vm)
      }
    }
  }
}

@Composable
private fun OverviewTab(state: FalconUiState, vm: FalconViewModel) {
  val dash = state.dashboard
  val user = state.user
  LazyColumn(
    contentPadding = PaddingValues(16.dp),
    verticalArrangement = Arrangement.spacedBy(12.dp),
  ) {
    item {
      Column {
        Text("Hello, ${user?.name ?: "Team"}", fontSize = 21.sp, fontWeight = FontWeight.ExtraBold, color = FalconInk)
        Text("${user?.branch ?: "Pune"} Branch · Live Website Sync", fontSize = 13.sp, color = FalconMuted)
      }
    }

    item {
      Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Button(
          onClick = { vm.setTab(AppTab.SCAN) },
          modifier = Modifier.weight(1f).height(46.dp),
          colors = ButtonDefaults.buttonColors(containerColor = FalconCoral, contentColor = FalconInk),
          shape = RoundedCornerShape(12.dp),
        ) {
          Text("Scan AWB", fontWeight = FontWeight.Bold)
        }
        if (user?.canWrite == true) {
          Button(
            onClick = { vm.openCreateShipment() },
            modifier = Modifier.weight(1f).height(46.dp),
            colors = ButtonDefaults.buttonColors(containerColor = FalconPurple),
            shape = RoundedCornerShape(12.dp),
          ) {
            Text("+ Create", fontWeight = FontWeight.Bold)
          }
        }
      }
    }

    item {
      Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        KpiCard("Total Shipments", "${dash?.totalShipments ?: 0}", Modifier.weight(1f))
        KpiCard("In Motion", "${dash?.inMotion ?: 0}", Modifier.weight(1f), highlight = FalconCoral)
      }
    }

    item {
      Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        KpiCard("Delivered", "${dash?.delivered ?: 0}", Modifier.weight(1f), highlight = FalconGreen)
        KpiCard("Month Revenue", formatRupees(dash?.monthRevenue), Modifier.weight(1f))
      }
    }

    item {
      Surface(
        shape = RoundedCornerShape(14.dp),
        color = FalconSurface,
        border = BorderStroke(1.dp, FalconBorder),
        modifier = Modifier.fillMaxWidth(),
      ) {
        Row(
          modifier = Modifier.padding(14.dp),
          horizontalArrangement = Arrangement.SpaceBetween,
          verticalAlignment = Alignment.CenterVertically,
        ) {
          Column {
            Text("Open COD to Collect", fontSize = 12.sp, color = FalconMuted)
            Text(formatRupees(dash?.openCod), fontSize = 17.sp, fontWeight = FontWeight.Bold, color = FalconPurple)
          }
          Column(horizontalAlignment = Alignment.End) {
            Text("Total Parcel Weight", fontSize = 12.sp, color = FalconMuted)
            Text(
              String.format(Locale.US, "%.2f kg", dash?.totalWeightKg ?: 0.0),
              fontSize = 17.sp,
              fontWeight = FontWeight.Bold,
              color = FalconInk,
            )
          }
        }
      }
    }

    item {
      Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
        Text("Recent Shipments", fontSize = 17.sp, fontWeight = FontWeight.Bold)
        OutlinedButton(onClick = { vm.setTab(AppTab.SHIPMENTS) }) {
          Text("View All", fontSize = 12.sp)
        }
      }
    }

    val recent = dash?.recentShipments.orEmpty()
    if (recent.isEmpty()) {
      item {
        Surface(color = Color.White, shape = RoundedCornerShape(14.dp), border = BorderStroke(1.dp, FalconBorder), modifier = Modifier.fillMaxWidth()) {
          Text("No shipments recorded yet.", color = FalconMuted, modifier = Modifier.padding(18.dp))
        }
      }
    } else {
      items(recent, key = { it.id }) { s ->
        ShipmentListCard(s = s, onClick = { vm.openShipmentDetail(s.id) })
      }
    }
  }
}

@Composable
private fun KpiCard(label: String, value: String, modifier: Modifier = Modifier, highlight: Color = FalconPurple) {
  Surface(
    modifier = modifier,
    shape = RoundedCornerShape(14.dp),
    color = Color.White,
    border = BorderStroke(1.dp, FalconBorder),
  ) {
    Column(modifier = Modifier.padding(14.dp)) {
      Box(modifier = Modifier.width(28.dp).height(3.dp).background(highlight, RoundedCornerShape(2.dp)))
      Spacer(modifier = Modifier.height(8.dp))
      Text(label, fontSize = 12.sp, color = FalconMuted)
      Text(value, fontSize = 20.sp, fontWeight = FontWeight.ExtraBold, color = FalconInk)
    }
  }
}

@Composable
private fun ShipmentsTab(state: FalconUiState, vm: FalconViewModel) {
  var localQuery by remember(state.searchQuery) { mutableStateOf(state.searchQuery) }
  val statuses = listOf("") + state.options.statuses

  Column(modifier = Modifier.fillMaxSize()) {
    Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
      OutlinedTextField(
        value = localQuery,
        onValueChange = {
          localQuery = it
          vm.setSearchQuery(it)
        },
        placeholder = { Text("Search AWB, recipient, city...") },
        singleLine = true,
        modifier = Modifier.fillMaxWidth(),
        leadingIcon = { Icon(Icons.Default.Search, contentDescription = null) },
        trailingIcon = {
          if (localQuery.isNotBlank()) {
            IconButton(onClick = {
              localQuery = ""
              vm.setSearchQuery("")
            }) {
              Icon(Icons.Default.Close, contentDescription = "Clear search")
            }
          }
        },
      )

      Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        FilterChip(
          selected = !state.showArchived,
          onClick = { vm.setShowArchived(false) },
          label = { Text("Active", fontSize = 12.sp, fontWeight = FontWeight.SemiBold) },
          colors = FilterChipDefaults.filterChipColors(
            selectedContainerColor = FalconPurple,
            selectedLabelColor = Color.White,
          ),
        )
        FilterChip(
          selected = state.showArchived,
          onClick = { vm.setShowArchived(true) },
          label = { Text("Archived", fontSize = 12.sp, fontWeight = FontWeight.SemiBold) },
          colors = FilterChipDefaults.filterChipColors(
            selectedContainerColor = FalconCoral,
            selectedLabelColor = FalconInk,
          ),
        )
      }

      Row(
        modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
      ) {
        statuses.forEach { st ->
          val selected = state.statusFilter == st
          FilterChip(
            selected = selected,
            onClick = { vm.setStatusFilter(st) },
            label = { Text(if (st.isEmpty()) "All" else st, fontSize = 12.sp) },
            colors = FilterChipDefaults.filterChipColors(
              selectedContainerColor = FalconPurple,
              selectedLabelColor = Color.White,
            ),
          )
        }
      }
    }

    if (state.shipments.isEmpty()) {
      Box(modifier = Modifier.fillMaxSize().padding(24.dp), contentAlignment = Alignment.Center) {
        Text("No matching shipments found.", color = FalconMuted)
      }
    } else {
      LazyColumn(
        contentPadding = PaddingValues(start = 16.dp, end = 16.dp, bottom = 84.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
      ) {
        items(state.shipments, key = { it.id }) { s ->
          ShipmentListCard(s = s, onClick = { vm.openShipmentDetail(s.id) })
        }
      }
    }
  }
}

@Composable
private fun ShipmentListCard(s: ShipmentSummary, onClick: () -> Unit) {
  Surface(
    modifier = Modifier.fillMaxWidth().clickable(onClick = onClick),
    shape = RoundedCornerShape(14.dp),
    color = Color.White,
    border = BorderStroke(1.dp, FalconBorder),
  ) {
    Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
      Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
        Text(s.awb, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, fontSize = 15.sp, color = FalconPurple)
        StatusBadgeChip(s.status)
      }
      Text(s.receiverName, fontWeight = FontWeight.SemiBold, fontSize = 14.sp, color = FalconInk)
      Text(s.route, fontSize = 12.sp, color = FalconMuted)
      Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
        val meta = buildString {
          append(s.courierCompany)
          append(" · ")
          append(s.bookingDate)
          if (s.vehicleNumber.isNotBlank()) {
            append(" · Truck ")
            append(s.vehicleNumber)
          }
        }
        Text(meta, fontSize = 11.sp, color = FalconMuted, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
        if (s.rate != null) {
          Text(formatRupees(s.rate), fontWeight = FontWeight.Bold, fontSize = 13.sp, color = FalconInk)
        }
      }
    }
  }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ScanAwbTab(state: FalconUiState, vm: FalconViewModel) {
  var awbInput by remember { mutableStateOf("") }
  var cameraActive by remember { mutableStateOf(false) }
  var statusNote by remember { mutableStateOf("") }
  var statusLocation by remember { mutableStateOf(state.user?.branch ?: "Pune") }
  val context = LocalContext.current

  var pendingCameraUri by remember { mutableStateOf<Uri?>(null) }
  val takePictureLauncher = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { saved ->
    val detail = state.scannedShipment
    val uri = pendingCameraUri
    if (saved && detail != null && uri != null) {
      vm.uploadReceiptFromUri(detail.id, uri, context)
    }
  }
  val galleryLauncher = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
    val detail = state.scannedShipment
    if (uri != null && detail != null) {
      vm.uploadReceiptFromUri(detail.id, uri, context)
    }
  }

  Column(
    modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
    verticalArrangement = Arrangement.spacedBy(14.dp),
  ) {
    CameraBarcodeScannerCard(
      isCameraActive = cameraActive,
      onToggleCamera = { cameraActive = it },
      onBarcodeDetected = { detected ->
        awbInput = detected
        cameraActive = false
        vm.lookupAwbForScan(detected)
      },
    )

    // Manual & USB/Bluetooth Scanner input
    Surface(
      shape = RoundedCornerShape(16.dp),
      color = Color.White,
      border = BorderStroke(1.dp, FalconBorder),
      modifier = Modifier.fillMaxWidth(),
    ) {
      Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Manual / Scanner AWB Lookup", fontWeight = FontWeight.Bold, fontSize = 15.sp)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
          OutlinedTextField(
            value = awbInput,
            onValueChange = { awbInput = it },
            label = { Text("AWB Number") },
            singleLine = true,
            modifier = Modifier.weight(1f),
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
            keyboardActions = KeyboardActions(onSearch = { vm.lookupAwbForScan(awbInput) }),
          )
          Button(
            onClick = { vm.lookupAwbForScan(awbInput) },
            enabled = !state.isLoadingScan,
            colors = ButtonDefaults.buttonColors(containerColor = FalconPurple),
            modifier = Modifier.height(52.dp),
          ) {
            Text(if (state.isLoadingScan) "..." else "Find", fontWeight = FontWeight.Bold)
          }
        }

        state.scanError?.let { err ->
          Text(err, color = FalconRed, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
        }
      }
    }

    state.scannedShipment?.let { s ->
      LaunchedEffect(s.id) {
        statusLocation = s.receiverCity.ifBlank { s.branch }
        statusNote = ""
      }
      Surface(
        shape = RoundedCornerShape(16.dp),
        color = Color.White,
        border = BorderStroke(1.5.dp, FalconPurple),
        modifier = Modifier.fillMaxWidth(),
      ) {
        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
          Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            Column {
              Text(s.awb, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.ExtraBold, fontSize = 18.sp, color = FalconPurple)
              Text("${s.receiverName} · ${s.receiverCity}", fontSize = 13.sp, color = FalconMuted)
            }
            StatusBadgeChip(s.status)
          }

          if (s.vehicleNumber.isNotBlank() || s.vehicleType.isNotBlank()) {
            Text(
              "Vehicle: ${listOf(s.vehicleNumber, s.vehicleType).filter { it.isNotBlank() }.joinToString(" · ")}",
              fontSize = 12.sp,
              fontWeight = FontWeight.SemiBold,
              color = FalconPurple,
            )
          }
          if (s.isCod) {
            Surface(color = FalconAmberBg, shape = RoundedCornerShape(8.dp)) {
              Text(
                "COD to collect: ${formatRupees(s.codAmount)}",
                color = FalconAmber,
                fontWeight = FontWeight.Bold,
                fontSize = 12.sp,
                modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
              )
            }
          }

          if (state.user?.canWrite == true) {
            HorizontalDivider(color = FalconBorder)
            Text("One-Tap Delivery Status Sync", fontWeight = FontWeight.Bold, fontSize = 14.sp)
            OutlinedTextField(
              value = statusLocation,
              onValueChange = { statusLocation = it },
              label = { Text("Current Hub / Delivery Location") },
              singleLine = true,
              modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
              value = statusNote,
              onValueChange = { statusNote = it },
              label = { Text("Delivery / Scan Note (optional)") },
              singleLine = true,
              modifier = Modifier.fillMaxWidth(),
            )
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
              state.options.statuses.forEach { st ->
                val isCurrent = s.status == st
                Button(
                  onClick = { vm.updateShipmentStatus(s.id, st, statusLocation, statusNote) },
                  colors = ButtonDefaults.buttonColors(
                    containerColor = if (st == "Delivered") FalconGreen else if (st == "Exception" || st == "RTO") FalconRed else if (isCurrent) FalconCoral else FalconPurple,
                    contentColor = if (isCurrent && st != "Delivered" && st != "Exception" && st != "RTO") FalconInk else Color.White,
                  ),
                  contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                ) {
                  Text(if (isCurrent) "✓ $st" else st, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                }
              }
            }

            HorizontalDivider(color = FalconBorder)
            Text("Documents & Downloads", fontWeight = FontWeight.Bold, fontSize = 14.sp)
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
              Button(
                onClick = { vm.exportShipmentDocument(s, DocumentKind.INVOICE) },
                enabled = !state.isGeneratingPdf,
                colors = ButtonDefaults.buttonColors(containerColor = FalconPurple),
                modifier = Modifier.weight(1f),
              ) {
                Text(if (state.isGeneratingPdf) "..." else "Invoice PDF", fontSize = 12.sp, fontWeight = FontWeight.Bold)
              }
              Button(
                onClick = { vm.exportShipmentDocument(s, DocumentKind.BILLT) },
                enabled = !state.isGeneratingPdf,
                colors = ButtonDefaults.buttonColors(containerColor = FalconCoral, contentColor = FalconInk),
                modifier = Modifier.weight(1f),
              ) {
                Text(if (state.isGeneratingPdf) "..." else "Bill-T PDF", fontSize = 12.sp, fontWeight = FontWeight.Bold)
              }
            }

            HorizontalDivider(color = FalconBorder)
            Text(
              if (s.hasReceipt) "POD / Receipt attached (${s.receiptOriginalName ?: "file"})" else "Capture POD Receipt Photo",
              fontWeight = FontWeight.SemiBold,
              fontSize = 13.sp,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
              Button(
                onClick = {
                  val photoFile = File(context.cacheDir, "pod_${System.currentTimeMillis()}.jpg")
                  val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", photoFile)
                  pendingCameraUri = uri
                  takePictureLauncher.launch(uri)
                },
                colors = ButtonDefaults.buttonColors(containerColor = FalconCoral, contentColor = FalconInk),
                modifier = Modifier.weight(1f),
              ) {
                Text("Take POD Photo", fontSize = 12.sp, fontWeight = FontWeight.Bold)
              }
              OutlinedButton(
                onClick = { galleryLauncher.launch("*/*") },
                modifier = Modifier.weight(1f),
              ) {
                Text("Upload File", fontSize = 12.sp)
              }
            }
          }

          if (state.user?.canWrite != true) {
            HorizontalDivider(color = FalconBorder)
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
              Button(
                onClick = { vm.exportShipmentDocument(s, DocumentKind.INVOICE) },
                enabled = !state.isGeneratingPdf,
                colors = ButtonDefaults.buttonColors(containerColor = FalconPurple),
                modifier = Modifier.weight(1f),
              ) {
                Text("Invoice PDF", fontSize = 12.sp, fontWeight = FontWeight.Bold)
              }
              Button(
                onClick = { vm.exportShipmentDocument(s, DocumentKind.BILLT) },
                enabled = !state.isGeneratingPdf,
                colors = ButtonDefaults.buttonColors(containerColor = FalconCoral, contentColor = FalconInk),
                modifier = Modifier.weight(1f),
              ) {
                Text("Bill-T PDF", fontSize = 12.sp, fontWeight = FontWeight.Bold)
              }
            }
          }

          Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            if (state.user?.canWrite == true) {
              Button(
                onClick = { vm.openEditShipment(s) },
                colors = ButtonDefaults.buttonColors(containerColor = FalconPurple),
                modifier = Modifier.weight(1f),
              ) {
                Text("Edit Shipment", fontSize = 12.sp, fontWeight = FontWeight.Bold)
              }
            }
            OutlinedButton(
              onClick = { vm.openShipmentDetail(s.id) },
              modifier = Modifier.weight(1f),
            ) {
              Text("Full Details", fontSize = 12.sp)
            }
          }
        }
      }
    }
  }
}

@Composable
private fun SettingsTab(state: FalconUiState, vm: FalconViewModel) {
  val context = LocalContext.current
  val user = state.user

  Column(
    modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
    verticalArrangement = Arrangement.spacedBy(14.dp),
  ) {
    Surface(
      shape = RoundedCornerShape(16.dp),
      color = Color.White,
      border = BorderStroke(1.dp, FalconBorder),
      modifier = Modifier.fillMaxWidth(),
    ) {
      Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text("Signed-In Operator", fontWeight = FontWeight.Bold, fontSize = 16.sp, color = FalconPurple)
        Text(user?.name ?: "—", fontWeight = FontWeight.Bold, fontSize = 15.sp)
        Text(user?.email ?: "—", fontSize = 13.sp, color = FalconMuted)
        Text("Role: ${user?.role?.uppercase() ?: "—"} · Branch: ${user?.branch ?: "—"}", fontSize = 12.sp, color = FalconMuted)
      }
    }

    Surface(
      shape = RoundedCornerShape(16.dp),
      color = Color.White,
      border = BorderStroke(1.dp, FalconBorder),
      modifier = Modifier.fillMaxWidth(),
    ) {
      Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Live Cloud Sync", fontWeight = FontWeight.Bold, fontSize = 16.sp, color = FalconPurple)
        Text(
          "This app is synced directly with the live Falcon Logistics portal. Every booking, scan update, and POD photo appears immediately on the web.",
          fontSize = 12.sp,
          color = FalconMuted,
        )
        Button(
          onClick = { vm.testServerConnection() },
          colors = ButtonDefaults.buttonColors(containerColor = FalconPurple),
        ) {
          Text("Check Connection", fontSize = 12.sp)
        }
        if (state.serverStatusText.isNotBlank()) {
          Text(
            state.serverStatusText,
            fontSize = 12.sp,
            color = if (state.serverReachable == true) FalconGreen else FalconRed,
            fontWeight = FontWeight.SemiBold,
          )
        }
      }
    }

    Button(
      onClick = {
        val intent = Intent(Intent.ACTION_VIEW, Uri.parse("${FalconApiClient.BASE_URL}/app"))
        context.startActivity(intent)
      },
      colors = ButtonDefaults.buttonColors(containerColor = FalconCoral, contentColor = FalconInk),
      modifier = Modifier.fillMaxWidth().height(48.dp),
      shape = RoundedCornerShape(12.dp),
    ) {
      Text("Open Web Portal (Print Invoice & Bill-T)", fontWeight = FontWeight.Bold)
    }

    OutlinedButton(
      onClick = { vm.logout() },
      modifier = Modifier.fillMaxWidth().height(48.dp),
      shape = RoundedCornerShape(12.dp),
      border = BorderStroke(1.dp, FalconRed),
    ) {
      Text("Sign Out", color = FalconRed, fontWeight = FontWeight.Bold)
    }
  }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ShipmentDetailDialog(
  shipment: ShipmentDetail,
  canWrite: Boolean,
  statuses: List<String>,
  serverUrl: String,
  isGeneratingPdf: Boolean,
  onDismiss: () -> Unit,
  onEdit: () -> Unit,
  onUpdateStatus: (String, String, String) -> Unit,
  onUploadReceipt: (Uri) -> Unit,
  onOpenInvoice: () -> Unit,
  onOpenBillT: () -> Unit,
  onDownloadSingleInvoicePdf: (Int, InvoiceEntry, JSONObject) -> Unit,
  onDownloadAllInvoicesZip: (List<InvoiceEntry>, JSONObject) -> Unit,
  onToggleArchive: () -> Unit,
  onDeletePermanently: () -> Unit,
) {
  val context = LocalContext.current
  val isArchived = !shipment.archivedAt.isNullOrBlank()
  var selectedStatus by remember(shipment.id, shipment.status) { mutableStateOf(shipment.status) }
  var locInput by remember(shipment.id) { mutableStateOf(shipment.branch) }
  var noteInput by remember(shipment.id) { mutableStateOf("") }
  var confirmPermanentDelete by remember(shipment.id) { mutableStateOf(false) }

  var pendingPhotoUri by remember { mutableStateOf<Uri?>(null) }
  val cameraLauncher = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
    val uri = pendingPhotoUri
    if (ok && uri != null) onUploadReceipt(uri)
  }
  val fileLauncher = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
    if (uri != null) onUploadReceipt(uri)
  }

  Dialog(
    onDismissRequest = onDismiss,
    properties = DialogProperties(usePlatformDefaultWidth = false),
  ) {
    Surface(
      modifier = Modifier.fillMaxSize().padding(12.dp),
      shape = RoundedCornerShape(20.dp),
      color = FalconBg,
    ) {
      Column(modifier = Modifier.fillMaxSize()) {
        // Header bar
        Row(
          modifier = Modifier.fillMaxWidth().background(Color.White).padding(horizontal = 16.dp, vertical = 12.dp),
          horizontalArrangement = Arrangement.SpaceBetween,
          verticalAlignment = Alignment.CenterVertically,
        ) {
          Column(modifier = Modifier.weight(1f)) {
            Text(shipment.awb, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.ExtraBold, fontSize = 18.sp, color = FalconPurple)
            Text("${shipment.courierCompany} · ${shipment.shipmentMode} · ${shipment.bookingDate}", fontSize = 12.sp, color = FalconMuted)
          }
          if (canWrite) {
            OutlinedButton(
              onClick = onEdit,
              contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp),
            ) {
              Text("Edit", fontSize = 12.sp, fontWeight = FontWeight.Bold, color = FalconPurple)
            }
          }
          IconButton(onClick = onDismiss) {
            Icon(Icons.Default.Close, contentDescription = "Close")
          }
        }
        HorizontalDivider(color = FalconBorder)

        Column(
          modifier = Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(16.dp),
          verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
          Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            StatusBadgeChip(shipment.status)
            Text("${shipment.bookingType} (${shipment.shipmentType})", fontSize = 12.sp, color = FalconMuted)
          }

          // Sender & Receiver
          Surface(color = Color.White, shape = RoundedCornerShape(14.dp), border = BorderStroke(1.dp, FalconBorder)) {
            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
              Text("Sender: ${shipment.consignorName}", fontWeight = FontWeight.Bold, fontSize = 14.sp)
              Text(
                listOf(shipment.consignorAddress, shipment.consignorCity, shipment.consignorPincode, shipment.consignorPhone)
                  .filter { it.isNotBlank() }.joinToString(" · "),
                fontSize = 12.sp, color = FalconMuted,
              )
              HorizontalDivider(color = FalconBorder)
              Text("Recipient: ${shipment.receiverName}", fontWeight = FontWeight.Bold, fontSize = 14.sp)
              Text(
                listOf(shipment.receiverAddress, shipment.receiverCity, shipment.receiverPincode, shipment.receiverPhone)
                  .filter { it.isNotBlank() }.joinToString(" · "),
                fontSize = 12.sp, color = FalconMuted,
              )
            }
          }

          // Package, Parcels & Vehicle Meta
          Surface(color = Color.White, shape = RoundedCornerShape(14.dp), border = BorderStroke(1.dp, FalconBorder)) {
            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
              Text(
                "Boxes & Weight: ${shipment.totalBoxes} boxes · ${shipment.totalWeight} kg   |   Charge: ${formatRupees(shipment.rate)}",
                fontSize = 13.sp,
                fontWeight = FontWeight.SemiBold,
              )
              if (shipment.parcels.isNotEmpty()) {
                shipment.parcels.forEachIndexed { idx, p ->
                  Text(
                    "Parcel #${idx + 1}: ${p.length}×${p.width}×${p.height} cm · ${p.weightPerBox} kg × ${p.boxCount} = ${p.totalWeight} kg",
                    fontSize = 12.sp,
                    color = FalconMuted,
                  )
                }
              }
              Text(
                "Vehicle / Truck: ${
                  listOf(shipment.vehicleNumber, shipment.vehicleType).filter { it.isNotBlank() }.joinToString(" · ").ifBlank { "Not assigned" }
                }",
                fontSize = 13.sp,
                color = FalconPurple,
                fontWeight = FontWeight.SemiBold,
              )
              if (shipment.customerReference.isNotBlank()) {
                Text("Customer Ref: ${shipment.customerReference}", fontSize = 12.sp, color = FalconMuted)
              }
              if (shipment.isCod) {
                Text("COD Collectable: ${formatRupees(shipment.codAmount)}", fontSize = 13.sp, color = FalconAmber, fontWeight = FontWeight.Bold)
              }
            }
          }

          // Multiple Invoices & E-Way Bills Card
          val detailInvoices = remember(shipment.id, shipment.invoices) {
            shipment.invoices.filter { it.invoiceNumber.isNotBlank() || it.invoiceAmount > 0.0 }
          }
          if (detailInvoices.isNotEmpty()) {
            val detailCtx = remember(shipment) {
              JSONObject()
                .put("awb", shipment.awb)
                .put("tracking_number", shipment.trackingNumber)
                .put("customer_reference", shipment.customerReference)
                .put("booking_date", shipment.bookingDate)
                .put("booking_type", shipment.bookingType)
                .put("courier_company", shipment.courierCompany)
                .put("shipment_mode", shipment.shipmentMode)
                .put("service_type", shipment.serviceType)
                .put("content_type", shipment.contentType)
                .put("product_name", shipment.productName)
                .put("branch", shipment.branch)
                .put("consignor_name", shipment.consignorName)
                .put("consignor_city", shipment.consignorCity)
                .put("consignor_pincode", shipment.consignorPincode)
                .put("consignor_phone", shipment.consignorPhone)
                .put("consignor_address", shipment.consignorAddress)
                .put("receiver_name", shipment.receiverName)
                .put("receiver_city", shipment.receiverCity)
                .put("receiver_pincode", shipment.receiverPincode)
                .put("receiver_phone", shipment.receiverPhone)
                .put("receiver_address", shipment.receiverAddress)
                .put("total_boxes", shipment.totalBoxes)
                .put("total_weight", shipment.totalWeight)
            }
            Surface(color = Color.White, shape = RoundedCornerShape(14.dp), border = BorderStroke(1.dp, FalconBorder)) {
              Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(
                  modifier = Modifier.fillMaxWidth(),
                  horizontalArrangement = Arrangement.SpaceBetween,
                  verticalAlignment = Alignment.CenterVertically,
                ) {
                  Column(modifier = Modifier.weight(1f)) {
                    Text("Invoices (${detailInvoices.size})", fontWeight = FontWeight.Bold, fontSize = 14.sp, color = FalconPurple)
                    Text("Total: ${formatRupees(shipment.totalInvoiceAmount)}", fontSize = 12.sp, fontWeight = FontWeight.Bold, color = FalconGreen)
                  }
                  OutlinedButton(
                    onClick = { onDownloadAllInvoicesZip(detailInvoices, detailCtx) },
                    enabled = !isGeneratingPdf,
                    contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                  ) {
                    Text("Download All (ZIP)", fontSize = 11.sp, fontWeight = FontWeight.Bold)
                  }
                }
                detailInvoices.forEachIndexed { idx, inv ->
                  Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                  ) {
                    Column(modifier = Modifier.weight(1f)) {
                      Text(
                        "#${idx + 1} · ${inv.invoiceNumber.ifBlank { "Untitled" }} — ${formatRupees(inv.invoiceAmount)}",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.SemiBold,
                      )
                      Text(
                        "EWB: ${inv.ewayBills.joinToString(", ").ifBlank { "None" }}",
                        fontSize = 11.sp,
                        color = FalconMuted,
                      )
                    }
                    OutlinedButton(
                      onClick = { onDownloadSingleInvoicePdf(idx + 1, inv, detailCtx) },
                      enabled = !isGeneratingPdf,
                      contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                    ) {
                      Text("PDF", fontSize = 11.sp, fontWeight = FontWeight.Bold, color = FalconPurple)
                    }
                  }
                }
              }
            }
          }

          // Receipt / POD Card
          Surface(color = Color.White, shape = RoundedCornerShape(14.dp), border = BorderStroke(1.dp, FalconBorder)) {
            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
              Text("Customer-Visible Receipt / POD", fontWeight = FontWeight.Bold, fontSize = 14.sp)
              Text(
                if (shipment.hasReceipt) "Attached: ${shipment.receiptOriginalName ?: "Receipt file"}" else "No receipt uploaded yet.",
                fontSize = 12.sp,
                color = if (shipment.hasReceipt) FalconGreen else FalconMuted,
              )
              if (canWrite) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                  Button(
                    onClick = {
                      val file = File(context.cacheDir, "pod_${System.currentTimeMillis()}.jpg")
                      val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", file)
                      pendingPhotoUri = uri
                      cameraLauncher.launch(uri)
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = FalconCoral, contentColor = FalconInk),
                    modifier = Modifier.weight(1f),
                  ) {
                    Text("Camera POD", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                  }
                  OutlinedButton(
                    onClick = { fileLauncher.launch("*/*") },
                    modifier = Modifier.weight(1f),
                  ) {
                    Text("Pick File", fontSize = 12.sp)
                  }
                }
              }
            }
          }

          // Update status section
          if (canWrite) {
            Surface(color = Color.White, shape = RoundedCornerShape(14.dp), border = BorderStroke(1.dp, FalconBorder)) {
              Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Update Delivery Status", fontWeight = FontWeight.Bold, fontSize = 14.sp)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                  statuses.forEach { st ->
                    FilterChip(
                      selected = selectedStatus == st,
                      onClick = { selectedStatus = st },
                      label = { Text(st, fontSize = 12.sp) },
                      colors = FilterChipDefaults.filterChipColors(
                        selectedContainerColor = FalconPurple,
                        selectedLabelColor = Color.White,
                      ),
                    )
                  }
                }
                OutlinedTextField(
                  value = locInput,
                  onValueChange = { locInput = it },
                  label = { Text("Location / Hub") },
                  singleLine = true,
                  modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                  value = noteInput,
                  onValueChange = { noteInput = it },
                  label = { Text("Note (optional)") },
                  singleLine = true,
                  modifier = Modifier.fillMaxWidth(),
                )
                Button(
                  onClick = { onUpdateStatus(selectedStatus, locInput, noteInput) },
                  colors = ButtonDefaults.buttonColors(containerColor = FalconPurple),
                  modifier = Modifier.fillMaxWidth(),
                ) {
                  Text("Save & Sync Status", fontWeight = FontWeight.Bold)
                }
              }
            }
          }

          // Documents: Invoice & Bill-T
          Surface(color = Color.White, shape = RoundedCornerShape(14.dp), border = BorderStroke(1.dp, FalconBorder)) {
            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
              Text("Documents & Downloads", fontWeight = FontWeight.Bold, fontSize = 14.sp)
              Text(
                "Generates & saves print-ready PDFs directly to your phone Downloads folder.",
                fontSize = 12.sp,
                color = FalconMuted,
              )
              Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Button(
                  onClick = onOpenInvoice,
                  enabled = !isGeneratingPdf,
                  colors = ButtonDefaults.buttonColors(containerColor = FalconPurple),
                  modifier = Modifier.weight(1f),
                ) {
                  Text(if (isGeneratingPdf) "..." else "Invoice PDF", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                }
                Button(
                  onClick = onOpenBillT,
                  enabled = !isGeneratingPdf,
                  colors = ButtonDefaults.buttonColors(containerColor = FalconCoral, contentColor = FalconInk),
                  modifier = Modifier.weight(1f),
                ) {
                  Text(if (isGeneratingPdf) "..." else "Bill-T PDF", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                }
              }
            }
          }

          // Timeline events
          Surface(color = Color.White, shape = RoundedCornerShape(14.dp), border = BorderStroke(1.dp, FalconBorder)) {
            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
              Text("Status Timeline", fontWeight = FontWeight.Bold, fontSize = 14.sp)
              if (shipment.events.isEmpty()) {
                Text("No timeline events recorded yet.", fontSize = 12.sp, color = FalconMuted)
              } else {
                shipment.events.forEachIndexed { idx, ev ->
                  Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.Top) {
                    Box(
                      modifier = Modifier
                        .padding(top = 4.dp)
                        .size(10.dp)
                        .clip(CircleShape)
                        .background(if (idx == shipment.events.lastIndex) FalconCoral else FalconPurple),
                    )
                    Column {
                      Text(ev.status, fontWeight = FontWeight.Bold, fontSize = 13.sp)
                      Text(
                        "${ev.location.ifBlank { shipment.branch }} — ${ev.note}",
                        fontSize = 12.sp,
                        color = FalconInk,
                      )
                      Text(ev.eventAt, fontSize = 11.sp, color = FalconMuted)
                    }
                  }
                }
              }
            }
          }

          OutlinedButton(
            onClick = {
              val intent = Intent(Intent.ACTION_VIEW, Uri.parse("$serverUrl/track?awb=${Uri.encode(shipment.awb)}"))
              context.startActivity(intent)
            },
            modifier = Modifier.fillMaxWidth(),
          ) {
            Text("Open Public Tracking on Web")
          }

          if (canWrite) {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
              OutlinedButton(
                onClick = onToggleArchive,
                modifier = Modifier.weight(1f),
              ) {
                Text(if (isArchived) "Restore" else "Archive", fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
              }
              Button(
                onClick = { confirmPermanentDelete = true },
                colors = ButtonDefaults.buttonColors(containerColor = FalconRed, contentColor = Color.White),
                modifier = Modifier.weight(1f),
              ) {
                Text("Delete Shipment", fontSize = 12.sp, fontWeight = FontWeight.Bold)
              }
            }
          }
        }
      }
    }
  }

  if (confirmPermanentDelete) {
    AlertDialog(
      onDismissRequest = { confirmPermanentDelete = false },
      title = { Text("Delete Permanently?") },
      text = {
        Text("Permanently delete ${shipment.awb}? This erases the shipment, status timeline, and any uploaded receipt forever and cannot be undone.")
      },
      confirmButton = {
        Button(
          onClick = {
            confirmPermanentDelete = false
            onDeletePermanently()
          },
          colors = ButtonDefaults.buttonColors(containerColor = FalconRed, contentColor = Color.White),
        ) {
          Text("Delete Forever")
        }
      },
      dismissButton = {
        TextButton(onClick = { confirmPermanentDelete = false }) {
          Text("Cancel")
        }
      },
    )
  }
}

private data class UiInvoiceDraft(
  val number: String = "",
  val amount: String = "",
  val ewayBills: List<String> = listOf(""),
)

private data class UiParcelDraft(
  val length: String = "",
  val width: String = "",
  val height: String = "",
  val weightPerBox: String = "",
  val boxes: String = "1",
)

private fun cleanNumStr(v: Double): String {
  if (!v.isFinite() || v <= 0.0) return "0"
  return if (v % 1.0 == 0.0) v.toInt().toString() else String.format(Locale.US, "%.2f", v).trimEnd('0').trimEnd('.')
}

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class, ExperimentalFoundationApi::class)
@Composable
private fun ShipmentFormDialog(
  existing: ShipmentDetail?,
  options: AppOptions,
  defaultBranch: String,
  isGeneratingPdf: Boolean,
  serverFieldErrors: Map<String, String> = emptyMap(),
  serverErrorMessage: String? = null,
  onClearServerError: (String) -> Unit = {},
  onDismiss: () -> Unit,
  onSave: (CreateShipmentDraft) -> Unit,
  onDownloadSingleInvoicePdf: (Int, InvoiceEntry, JSONObject) -> Unit,
  onDownloadAllInvoicesZip: (List<InvoiceEntry>, JSONObject) -> Unit,
) {
  val isEditing = existing != null
  val today = remember { SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date()) }
  fun generateAutoAwb(): String =
    "FLC-" + (System.currentTimeMillis() % 1_000_000L).toString().padStart(6, '0') + (100..999).random().toString()

  var awb by remember { mutableStateOf(existing?.awb ?: generateAutoAwb()) }
  var trackingNumber by remember { mutableStateOf(existing?.trackingNumber ?: "") }
  var customerReference by remember { mutableStateOf(existing?.customerReference ?: "") }
  var bookingDate by remember { mutableStateOf(existing?.bookingDate ?: today) }
  var bookingType by remember { mutableStateOf(existing?.bookingType ?: (options.bookingTypes.firstOrNull() ?: "Cash")) }
  var shipmentType by remember { mutableStateOf(existing?.shipmentType ?: (options.shipmentTypes.firstOrNull() ?: "Domestic")) }
  var mode by remember { mutableStateOf(existing?.shipmentMode ?: (options.shipmentModes.firstOrNull() ?: "Air")) }
  var courier by remember { mutableStateOf(existing?.courierCompany ?: (options.couriers.firstOrNull() ?: "Falcon")) }
  var contentType by remember { mutableStateOf(existing?.contentType ?: (options.contentTypes.firstOrNull() ?: "NDOX")) }
  var serviceType by remember { mutableStateOf(existing?.serviceType ?: (options.serviceTypes.firstOrNull() ?: "Fasttrack")) }
  var status by remember { mutableStateOf(existing?.status ?: "Booked") }
  var branch by remember { mutableStateOf(existing?.branch ?: defaultBranch) }
  var vehicleNumber by remember { mutableStateOf(existing?.vehicleNumber ?: "") }
  var vehicleType by remember { mutableStateOf(existing?.vehicleType ?: "") }

  var consignorName by remember { mutableStateOf(existing?.consignorName ?: "") }
  var consignorCity by remember { mutableStateOf(existing?.consignorCity ?: defaultBranch) }
  var consignorPincode by remember { mutableStateOf(existing?.consignorPincode ?: "") }
  var consignorPhone by remember { mutableStateOf(existing?.consignorPhone ?: "") }
  var consignorAddress by remember { mutableStateOf(existing?.consignorAddress ?: "") }

  var receiverName by remember { mutableStateOf(existing?.receiverName ?: "") }
  var receiverCity by remember { mutableStateOf(existing?.receiverCity ?: "") }
  var receiverPincode by remember { mutableStateOf(existing?.receiverPincode ?: "") }
  var receiverPhone by remember { mutableStateOf(existing?.receiverPhone ?: "") }
  var receiverAddress by remember { mutableStateOf(existing?.receiverAddress ?: "") }

  var invoiceRows by remember {
    mutableStateOf(
      if (existing != null && existing.invoices.isNotEmpty()) {
        existing.invoices.map { inv ->
          UiInvoiceDraft(
            number = inv.invoiceNumber,
            amount = cleanNumStr(inv.invoiceAmount),
            ewayBills = inv.ewayBills.ifEmpty { listOf("") },
          )
        }
      } else if (existing != null && (existing.invoiceNo.isNotBlank() || existing.invoiceVal != null || existing.ewayBillNo.isNotBlank())) {
        val ewbs = existing.ewayBillNo.split(",").map { it.trim() }.filter { it.isNotBlank() }
        listOf(
          UiInvoiceDraft(
            number = existing.invoiceNo,
            amount = existing.invoiceVal?.let { cleanNumStr(it) } ?: "0",
            ewayBills = ewbs.ifEmpty { listOf("") },
          )
        )
      } else {
        listOf(UiInvoiceDraft())
      }
    )
  }

  var parcelRows by remember {
    mutableStateOf(
      if (existing != null && existing.parcels.isNotEmpty()) {
        existing.parcels.map { p ->
          UiParcelDraft(
            length = cleanNumStr(p.length),
            width = cleanNumStr(p.width),
            height = cleanNumStr(p.height),
            weightPerBox = cleanNumStr(p.weightPerBox),
            boxes = p.boxCount.toString(),
          )
        }
      } else if (existing != null) {
        val b = existing.boxDimensions.firstOrNull()
        val pcs = existing.pieces.coerceAtLeast(1)
        val perBox = existing.actualWeight / pcs.toDouble()
        listOf(
          UiParcelDraft(
            length = (existing.length ?: b?.length)?.let { cleanNumStr(it) } ?: "",
            width = (existing.width ?: b?.width)?.let { cleanNumStr(it) } ?: "",
            height = (existing.height ?: b?.height)?.let { cleanNumStr(it) } ?: "",
            weightPerBox = cleanNumStr(perBox),
            boxes = pcs.toString(),
          )
        )
      } else {
        listOf(UiParcelDraft())
      }
    )
  }

  var rate by remember { mutableStateOf(existing?.rate?.let { cleanNumStr(it) } ?: "") }
  var isCod by remember { mutableStateOf(existing?.isCod ?: false) }
  var codAmount by remember { mutableStateOf(if (existing != null && existing.codAmount > 0) cleanNumStr(existing.codAmount) else "") }
  var internalNote by remember { mutableStateOf(existing?.internalNote ?: "") }

  var productName by remember { mutableStateOf(existing?.productName ?: "") }
  var otherCharges by remember { mutableStateOf(if (existing != null && existing.otherCharges > 0) cleanNumStr(existing.otherCharges) else "0") }
  var riskCoverType by remember { mutableStateOf(existing?.riskCoverType ?: "Company") }
  var isFuelCharge by remember { mutableStateOf(existing?.isFuelChargeApplied ?: false) }
  var validationErr by remember { mutableStateOf<String?>(null) }
  var localFieldErrors by remember { mutableStateOf<Map<String, String>>(emptyMap()) }
  var showClearConfirm by remember { mutableStateOf(false) }
  var activeAddressScanTarget by remember { mutableStateOf<String?>(null) }
  val formContext = LocalContext.current
  val formScope = rememberCoroutineScope()

  val bringRequesters = remember { mutableMapOf<String, BringIntoViewRequester>() }
  val focusRequesters = remember { mutableMapOf<String, FocusRequester>() }
  fun bringReq(key: String): BringIntoViewRequester = bringRequesters.getOrPut(key) { BringIntoViewRequester() }
  fun focusReq(key: String): FocusRequester = focusRequesters.getOrPut(key) { FocusRequester() }
  fun clearFieldErr(vararg keys: String) {
    if (localFieldErrors.isNotEmpty()) {
      localFieldErrors = localFieldErrors - keys.toSet()
    }
    keys.forEach { onClearServerError(it) }
  }

  val activeErrors = remember(localFieldErrors, serverFieldErrors) { localFieldErrors + serverFieldErrors }
  val redFieldColors = OutlinedTextFieldDefaults.colors(
    errorBorderColor = FalconRed,
    errorLabelColor = FalconRed,
    errorSupportingTextColor = FalconRed,
    errorContainerColor = Color(0xFFFFF5F5),
  )

  suspend fun scrollToFirstError(errs: Map<String, String>) {
    if (errs.isEmpty()) return
    val ordered = buildList {
      add("awb")
      add("booking_date")
      add("vehicle_number")
      invoiceRows.indices.forEach { idx ->
        add("invoice_${idx}_number")
        add("invoice_${idx}_amount")
      }
      add("invoices")
      parcelRows.indices.forEach { idx ->
        add("parcel_${idx}_length")
        add("parcel_${idx}_width")
        add("parcel_${idx}_height")
        add("parcel_${idx}_weight")
        add("parcel_${idx}_boxes")
      }
      add("parcels")
      add("consignor_name")
      add("consignor_city")
      add("consignor_pincode")
      add("consignor_phone")
      add("receiver_name")
      add("receiver_city")
      add("receiver_pincode")
      add("receiver_phone")
      add("rate")
      add("cod_amount")
    }
    val targetKey = ordered.firstOrNull { errs.containsKey(it) } ?: errs.keys.firstOrNull() ?: return
    val mappedKey = when {
      targetKey == "invoices" -> "invoice_0_number"
      targetKey == "parcels" -> "parcel_0_length"
      else -> targetKey
    }
    bringRequesters[mappedKey]?.bringIntoView()
    runCatching { focusRequesters[mappedKey]?.requestFocus() }
  }

  LaunchedEffect(serverFieldErrors, serverErrorMessage) {
    if (serverFieldErrors.isNotEmpty()) {
      validationErr = serverErrorMessage ?: serverFieldErrors.values.firstOrNull()
      scrollToFirstError(serverFieldErrors)
    } else if (!serverErrorMessage.isNullOrBlank()) {
      validationErr = serverErrorMessage
    }
  }

  // Live Calculated Totals
  val totalBoxes = parcelRows.sumOf { (it.boxes.trim().toIntOrNull() ?: 0).coerceAtLeast(0) }
  val totalWeightKg = parcelRows.sumOf { p ->
    val w = p.weightPerBox.trim().toDoubleOrNull() ?: 0.0
    val b = p.boxes.trim().toIntOrNull() ?: 0
    if (w > 0 && b >= 1) w * b else 0.0
  }
  val totalInvoiceInr = invoiceRows.sumOf { inv ->
    val a = inv.amount.trim().toDoubleOrNull() ?: 0.0
    if (a >= 0) a else 0.0
  }

  val greenAddColor = Color(0xFF15803D)
  val redRemColor = Color(0xFFDC2626)

  fun buildShipmentCtxJson(): JSONObject = JSONObject()
    .put("awb", awb.trim())
    .put("tracking_number", trackingNumber.trim())
    .put("customer_reference", customerReference.trim())
    .put("booking_date", bookingDate.ifBlank { today })
    .put("booking_type", bookingType)
    .put("courier_company", courier)
    .put("shipment_mode", mode)
    .put("service_type", serviceType)
    .put("content_type", contentType)
    .put("product_name", productName.trim())
    .put("branch", branch.ifBlank { defaultBranch })
    .put("consignor_name", consignorName.trim())
    .put("consignor_phone", consignorPhone.trim())
    .put("consignor_city", consignorCity.trim())
    .put("consignor_pincode", consignorPincode.trim())
    .put("consignor_address", consignorAddress.trim())
    .put("receiver_name", receiverName.trim())
    .put("receiver_phone", receiverPhone.trim())
    .put("receiver_city", receiverCity.trim())
    .put("receiver_pincode", receiverPincode.trim())
    .put("receiver_address", receiverAddress.trim())
    .put("total_boxes", totalBoxes)
    .put("total_weight", totalWeightKg)

  fun submitWithAction(action: String) {
    val foundErrors = linkedMapOf<String, String>()

    if (isEditing && awb.isBlank()) {
      foundErrors["awb"] = "AWB number is required when editing."
    }

    // Validate ALL Invoices so every pending invoice field highlights red
    val seenInvNos = mutableSetOf<String>()
    val parsedInvoices = mutableListOf<InvoiceEntry>()
    for ((idx, inv) in invoiceRows.withIndex()) {
      val no = inv.number.trim()
      val amt = inv.amount.trim().toDoubleOrNull()
      var rowValid = true
      if (no.isBlank()) {
        foundErrors["invoice_${idx}_number"] = "Enter Invoice #${idx + 1} number."
        rowValid = false
      } else if (!seenInvNos.add(no.lowercase(Locale.US))) {
        foundErrors["invoice_${idx}_number"] = "Duplicate invoice number '$no'."
        rowValid = false
      }
      if (amt == null || amt < 0.0) {
        foundErrors["invoice_${idx}_amount"] = "Enter valid Invoice #${idx + 1} amount (>= 0)."
        rowValid = false
      }
      if (rowValid && amt != null) {
        parsedInvoices.add(
          InvoiceEntry(
            position = idx + 1,
            invoiceNumber = no,
            invoiceAmount = amt,
            ewayBills = inv.ewayBills.map { it.trim().uppercase(Locale.US) }.filter { it.isNotBlank() },
          )
        )
      }
    }

    // Validate ALL Parcels so every missing L/W/H/Weight/Boxes highlights red
    val parsedParcels = mutableListOf<ParcelEntry>()
    for ((idx, p) in parcelRows.withIndex()) {
      val l = p.length.trim().toDoubleOrNull()
      val w = p.width.trim().toDoubleOrNull()
      val h = p.height.trim().toDoubleOrNull()
      val wt = p.weightPerBox.trim().toDoubleOrNull()
      val boxes = p.boxes.trim().toIntOrNull()
      var rowValid = true
      if (l == null || l <= 0) {
        foundErrors["parcel_${idx}_length"] = "Enter L > 0"
        rowValid = false
      }
      if (w == null || w <= 0) {
        foundErrors["parcel_${idx}_width"] = "Enter W > 0"
        rowValid = false
      }
      if (h == null || h <= 0) {
        foundErrors["parcel_${idx}_height"] = "Enter H > 0"
        rowValid = false
      }
      if (wt == null || wt <= 0) {
        foundErrors["parcel_${idx}_weight"] = "Enter Weight > 0"
        rowValid = false
      }
      if (boxes == null || boxes < 1) {
        foundErrors["parcel_${idx}_boxes"] = "Enter Boxes >= 1"
        rowValid = false
      }
      if (rowValid && l != null && w != null && h != null && wt != null && boxes != null) {
        parsedParcels.add(
          ParcelEntry(
            position = idx + 1,
            length = l,
            width = w,
            height = h,
            weightPerBox = wt,
            boxCount = boxes,
            totalWeight = wt * boxes,
          )
        )
      }
    }

    val rateNum = rate.trim().takeIf { it.isNotEmpty() }?.toDoubleOrNull()
    val otherNum = otherCharges.trim().takeIf { it.isNotEmpty() }?.toDoubleOrNull() ?: 0.0
    val codNum = codAmount.toDoubleOrNull() ?: 0.0

    if (consignorName.isBlank()) foundErrors["consignor_name"] = "Sender name is required."
    if (consignorCity.isBlank() && consignorPincode.isBlank()) {
      foundErrors["consignor_city"] = "Sender city or pincode is required."
    }
    if (consignorPincode.isNotBlank() && !Regex("""^[1-9]\d{5}$""").matches(consignorPincode.trim())) {
      foundErrors["consignor_pincode"] = "Enter valid 6-digit Indian pincode."
    }
    if (receiverName.isBlank()) foundErrors["receiver_name"] = "Recipient name is required."
    if (receiverCity.isBlank() && receiverPincode.isBlank()) {
      foundErrors["receiver_city"] = "Recipient city or pincode is required."
    }
    if (receiverPincode.isNotBlank() && !Regex("""^[1-9]\d{5}$""").matches(receiverPincode.trim())) {
      foundErrors["receiver_pincode"] = "Enter valid 6-digit Indian pincode."
    }
    if (isCod && codNum <= 0) foundErrors["cod_amount"] = "Enter valid COD amount (> 0)."

    if (foundErrors.isNotEmpty()) {
      localFieldErrors = foundErrors
      val firstMsg = foundErrors.values.first()
      validationErr = "Pending: $firstMsg"
      Toast.makeText(formContext, firstMsg, Toast.LENGTH_SHORT).show()
      formScope.launch { scrollToFirstError(foundErrors) }
      return
    }

    localFieldErrors = emptyMap()
    validationErr = null
    val finalAwb = awb.trim().ifBlank { generateAutoAwb() }
    val effectiveStatus = if (action == "save_and_book") "Booked" else status
    onSave(
      CreateShipmentDraft(
        awb = finalAwb,
        trackingNumber = trackingNumber,
        customerReference = customerReference,
        bookingAction = action,
        bookingDate = bookingDate.ifBlank { today },
        bookingType = bookingType,
        shipmentType = shipmentType,
        courierCompany = courier,
        shipmentMode = mode,
        contentType = contentType,
        serviceType = serviceType,
        vehicleNumber = vehicleNumber,
        vehicleType = vehicleType,
        status = effectiveStatus,
        deliveryDate = existing?.deliveryDate ?: "",
        branch = branch.ifBlank { defaultBranch },
        consignorName = consignorName,
        consignorPhone = consignorPhone,
        consignorCity = consignorCity,
        consignorState = existing?.consignorState ?: "",
        consignorPincode = consignorPincode,
        consignorAddress = consignorAddress,
        receiverName = receiverName,
        receiverPhone = receiverPhone,
        receiverCity = receiverCity,
        receiverState = existing?.receiverState ?: "",
        receiverPincode = receiverPincode,
        receiverAddress = receiverAddress,
        productName = productName,
        pieces = parsedParcels.sumOf { it.boxCount },
        actualWeight = parsedParcels.sumOf { it.totalWeight },
        boxDimensions = parsedParcels.map { BoxDimension(it.length, it.width, it.height) },
        parcels = parsedParcels,
        invoices = parsedInvoices,
        riskCoverType = riskCoverType,
        invoiceVal = parsedInvoices.sumOf { it.invoiceAmount },
        otherCharges = otherNum,
        isFuelChargeApplied = isFuelCharge,
        invoiceNo = parsedInvoices.joinToString(", ") { it.invoiceNumber },
        ewayBillNo = parsedInvoices.flatMap { it.ewayBills }.joinToString(", "),
        rate = rateNum,
        isCod = isCod,
        codAmount = codNum,
        internalNote = internalNote,
      )
    )
  }

  Dialog(
    onDismissRequest = onDismiss,
    properties = DialogProperties(usePlatformDefaultWidth = false),
  ) {
    Surface(
      modifier = Modifier.fillMaxSize().padding(10.dp),
      shape = RoundedCornerShape(20.dp),
      color = FalconBg,
    ) {
      Column(modifier = Modifier.fillMaxSize()) {
        // Title Bar
        Row(
          modifier = Modifier.fillMaxWidth().background(Color.White).padding(horizontal = 16.dp, vertical = 10.dp),
          horizontalArrangement = Arrangement.SpaceBetween,
          verticalAlignment = Alignment.CenterVertically,
        ) {
          Text(
            if (isEditing) "Edit ${existing?.awb}" else "Create Shipment",
            fontWeight = FontWeight.ExtraBold,
            fontSize = 18.sp,
            color = FalconPurple,
          )
          IconButton(onClick = onDismiss) { Icon(Icons.Default.Close, contentDescription = "Close") }
        }

        // Sticky Blue-to-Green Gradient Live Summary Header
        Box(
          modifier = Modifier
            .fillMaxWidth()
            .background(
              Brush.horizontalGradient(
                listOf(Color(0xFF1D4ED8), Color(0xFF0D9488), Color(0xFF15803D))
              )
            )
            .padding(horizontal = 14.dp, vertical = 9.dp),
        ) {
          Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(
              "BOXES: $totalBoxes  |  INV. (INR): ${formatRupees(totalInvoiceInr)}  |  WT. (KG): ${cleanNumStr(totalWeightKg)}",
              color = Color.White,
              fontWeight = FontWeight.ExtraBold,
              fontSize = 13.sp,
            )
            Text(
              "${invoiceRows.size} invoice${if (invoiceRows.size > 1) "s" else ""} · ${parcelRows.size} parcel entr${if (parcelRows.size > 1) "ies" else "y"}",
              color = Color.White.copy(alpha = 0.88f),
              fontSize = 11.sp,
              fontWeight = FontWeight.Medium,
            )
          }
        }

        Column(
          modifier = Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(14.dp),
          verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
          Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(
              value = awb,
              onValueChange = { awb = it; clearFieldErr("awb") },
              label = { Text(if (isEditing) "AWB Number *" else "AWB Number (Auto-generated)") },
              singleLine = true,
              isError = activeErrors["awb"] != null,
              supportingText = activeErrors["awb"]?.let { err -> { Text(err, color = FalconRed, fontSize = 11.sp) } },
              colors = redFieldColors,
              modifier = Modifier.weight(1.2f).bringIntoViewRequester(bringReq("awb")).focusRequester(focusReq("awb")),
            )
            OutlinedTextField(
              value = bookingDate,
              onValueChange = { bookingDate = it; clearFieldErr("booking_date") },
              label = { Text("Date (YYYY-MM-DD)") },
              singleLine = true,
              isError = activeErrors["booking_date"] != null,
              supportingText = activeErrors["booking_date"]?.let { err -> { Text(err, color = FalconRed, fontSize = 11.sp) } },
              colors = redFieldColors,
              modifier = Modifier.weight(1f).bringIntoViewRequester(bringReq("booking_date")).focusRequester(focusReq("booking_date")),
            )
          }

          Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(modifier = Modifier.weight(1f)) {
              SimpleDropdownField("Booking Type", bookingType, options.bookingTypes) { bookingType = it }
            }
            Box(modifier = Modifier.weight(1f)) {
              SimpleDropdownField("Shipment Type", shipmentType, options.shipmentTypes) { shipmentType = it }
            }
          }
          Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(modifier = Modifier.weight(1f)) {
              SimpleDropdownField("Mode", mode, options.shipmentModes) { mode = it }
            }
            Box(modifier = Modifier.weight(1f)) {
              SimpleDropdownField("Courier", courier, options.couriers) { courier = it }
            }
          }
          Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(modifier = Modifier.weight(1f)) {
              SimpleDropdownField("Content", contentType, options.contentTypes) { contentType = it }
            }
            Box(modifier = Modifier.weight(1f)) {
              SimpleDropdownField("Service", serviceType, options.serviceTypes) { serviceType = it }
            }
          }
          if (isEditing) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
              Box(modifier = Modifier.weight(1f)) {
                SimpleDropdownField("Status", status, options.statuses) { status = it }
              }
              OutlinedTextField(
                value = branch,
                onValueChange = { branch = it },
                label = { Text("Branch") },
                singleLine = true,
                modifier = Modifier.weight(1f),
              )
            }
          }

          Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(
              value = vehicleNumber,
              onValueChange = { vehicleNumber = it.uppercase(); clearFieldErr("vehicle_number") },
              label = { Text("Truck / Vehicle No") },
              placeholder = { Text("MH12AB1234") },
              singleLine = true,
              isError = activeErrors["vehicle_number"] != null,
              supportingText = activeErrors["vehicle_number"]?.let { err -> { Text(err, color = FalconRed, fontSize = 11.sp) } },
              colors = redFieldColors,
              modifier = Modifier.weight(1f).bringIntoViewRequester(bringReq("vehicle_number")).focusRequester(focusReq("vehicle_number")),
            )
            Box(modifier = Modifier.weight(1f)) {
              SimpleDropdownField(
                label = "Vehicle Type",
                value = vehicleType,
                options = listOf("") + options.vehicleTypes,
                displayMapper = { if (it.isBlank()) "Optional" else it },
                onSelect = { vehicleType = it },
              )
            }
          }
          Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(
              value = trackingNumber,
              onValueChange = { trackingNumber = it.uppercase() },
              label = { Text("Tracking No") },
              singleLine = true,
              modifier = Modifier.weight(1f),
            )
            OutlinedTextField(
              value = customerReference,
              onValueChange = { customerReference = it },
              label = { Text("Customer Ref") },
              singleLine = true,
              modifier = Modifier.weight(1f),
            )
          }

          // ---------- Multiple Invoices White Card ----------
          Surface(color = Color.White, shape = RoundedCornerShape(14.dp), border = BorderStroke(1.dp, FalconBorder)) {
            Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
              Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
              ) {
                Text("Multiple Invoices", fontWeight = FontWeight.ExtraBold, fontSize = 14.sp, color = FalconPurple)
                Button(
                  onClick = { invoiceRows = invoiceRows + UiInvoiceDraft() },
                  colors = ButtonDefaults.buttonColors(containerColor = greenAddColor, contentColor = Color.White),
                  contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                ) {
                  Text("+ Add Invoice", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                }
              }

              // Calculated Invoice Summary Strip
              Surface(color = FalconSurface, shape = RoundedCornerShape(10.dp), border = BorderStroke(1.dp, FalconBorder)) {
                Column(modifier = Modifier.fillMaxWidth().padding(10.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                  FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    invoiceRows.forEachIndexed { idx, inv ->
                      val amtVal = (inv.amount.trim().toDoubleOrNull() ?: 0.0).coerceAtLeast(0.0)
                      Text(
                        "Invoice #${idx + 1} = ${formatRupees(amtVal)}",
                        fontSize = 12.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = FalconInk,
                      )
                    }
                  }
                  Text(
                    "Total Invoice Amount = ${formatRupees(totalInvoiceInr)}",
                    fontSize = 13.sp,
                    fontWeight = FontWeight.ExtraBold,
                    color = greenAddColor,
                  )
                }
              }

              invoiceRows.forEachIndexed { idx, inv ->
                Surface(color = FalconBg, shape = RoundedCornerShape(12.dp), border = BorderStroke(1.dp, FalconBorder)) {
                  Column(modifier = Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(
                      modifier = Modifier.fillMaxWidth(),
                      horizontalArrangement = Arrangement.SpaceBetween,
                      verticalAlignment = Alignment.CenterVertically,
                    ) {
                      Text("Invoice #${idx + 1}", fontWeight = FontWeight.ExtraBold, fontSize = 13.sp, color = FalconPurple)
                      Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                        OutlinedButton(
                          enabled = !isGeneratingPdf,
                          onClick = {
                            val no = inv.number.trim()
                            val amt = inv.amount.trim().toDoubleOrNull()
                            when {
                              no.isBlank() -> validationErr = "Enter Invoice #${idx + 1} number before downloading PDF."
                              amt == null || amt < 0 -> validationErr = "Enter valid Invoice #${idx + 1} amount (>= 0)."
                              else -> {
                                validationErr = null
                                onDownloadSingleInvoicePdf(
                                  idx + 1,
                                  InvoiceEntry(
                                    position = idx + 1,
                                    invoiceNumber = no,
                                    invoiceAmount = amt,
                                    ewayBills = inv.ewayBills.map { it.trim().uppercase(Locale.US) }.filter { it.isNotBlank() },
                                  ),
                                  buildShipmentCtxJson(),
                                )
                              }
                            }
                          },
                          contentPadding = PaddingValues(horizontal = 8.dp, vertical = 2.dp),
                        ) {
                          Text("Download PDF", fontSize = 11.sp, fontWeight = FontWeight.Bold, color = FalconPurple)
                        }
                        Button(
                          onClick = {
                            if (invoiceRows.size > 1) {
                              invoiceRows = invoiceRows.toMutableList().also { it.removeAt(idx) }
                            }
                          },
                          enabled = invoiceRows.size > 1,
                          colors = ButtonDefaults.buttonColors(containerColor = redRemColor, contentColor = Color.White),
                          contentPadding = PaddingValues(horizontal = 10.dp, vertical = 2.dp),
                        ) {
                          Text("−", fontWeight = FontWeight.ExtraBold, fontSize = 14.sp)
                        }
                      }
                    }

                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                      val invNoKey = "invoice_${idx}_number"
                      val invAmtKey = "invoice_${idx}_amount"
                      OutlinedTextField(
                        value = inv.number,
                        onValueChange = { v ->
                          invoiceRows = invoiceRows.toMutableList().also { it[idx] = inv.copy(number = v) }
                          clearFieldErr(invNoKey, "invoices")
                        },
                        label = { Text("Invoice No *") },
                        singleLine = true,
                        isError = activeErrors[invNoKey] != null || (idx == 0 && activeErrors["invoices"] != null),
                        supportingText = activeErrors[invNoKey]?.let { err -> { Text(err, color = FalconRed, fontSize = 11.sp) } },
                        colors = redFieldColors,
                        modifier = Modifier.weight(1f).bringIntoViewRequester(bringReq(invNoKey)).focusRequester(focusReq(invNoKey)),
                      )
                      OutlinedTextField(
                        value = inv.amount,
                        onValueChange = { v ->
                          invoiceRows = invoiceRows.toMutableList().also { it[idx] = inv.copy(amount = v) }
                          clearFieldErr(invAmtKey, "invoices")
                        },
                        label = { Text("Amount (₹) *") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                        isError = activeErrors[invAmtKey] != null,
                        supportingText = activeErrors[invAmtKey]?.let { err -> { Text(err, color = FalconRed, fontSize = 11.sp) } },
                        colors = redFieldColors,
                        modifier = Modifier.weight(1f).bringIntoViewRequester(bringReq(invAmtKey)).focusRequester(focusReq(invAmtKey)),
                      )
                    }

                    Row(
                      modifier = Modifier.fillMaxWidth(),
                      horizontalArrangement = Arrangement.SpaceBetween,
                      verticalAlignment = Alignment.CenterVertically,
                    ) {
                      Text("E-Way Bills", fontSize = 12.sp, fontWeight = FontWeight.Bold, color = FalconMuted)
                      Button(
                        onClick = {
                          invoiceRows = invoiceRows.toMutableList().also {
                            it[idx] = inv.copy(ewayBills = inv.ewayBills + "")
                          }
                        },
                        colors = ButtonDefaults.buttonColors(containerColor = greenAddColor, contentColor = Color.White),
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 2.dp),
                      ) {
                        Text("+ E-Way Bill", fontSize = 11.sp, fontWeight = FontWeight.Bold)
                      }
                    }

                    inv.ewayBills.forEachIndexed { eIdx, ewbVal ->
                      Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                        OutlinedTextField(
                          value = ewbVal,
                          onValueChange = { v ->
                            val nextEwbs = inv.ewayBills.toMutableList().also { it[eIdx] = v }
                            invoiceRows = invoiceRows.toMutableList().also { it[idx] = inv.copy(ewayBills = nextEwbs) }
                          },
                          label = { Text("E-Way Bill #${eIdx + 1}") },
                          singleLine = true,
                          modifier = Modifier.weight(1f),
                        )
                        Button(
                          onClick = {
                            val nextEwbs = if (inv.ewayBills.size > 1) {
                              inv.ewayBills.toMutableList().also { it.removeAt(eIdx) }
                            } else {
                              listOf("")
                            }
                            invoiceRows = invoiceRows.toMutableList().also { it[idx] = inv.copy(ewayBills = nextEwbs) }
                          },
                          enabled = inv.ewayBills.size > 1 || ewbVal.isNotBlank(),
                          colors = ButtonDefaults.buttonColors(containerColor = redRemColor, contentColor = Color.White),
                          contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                        ) {
                          Text("−", fontWeight = FontWeight.ExtraBold, fontSize = 14.sp)
                        }
                      }
                    }
                  }
                }
              }

              OutlinedButton(
                enabled = !isGeneratingPdf,
                onClick = {
                  val seen = mutableSetOf<String>()
                  val entries = mutableListOf<InvoiceEntry>()
                  for ((i, inv) in invoiceRows.withIndex()) {
                    val no = inv.number.trim()
                    val amt = inv.amount.trim().toDoubleOrNull()
                    if (no.isBlank() || !seen.add(no.lowercase(Locale.US)) || amt == null || amt < 0) {
                      validationErr = "Fix empty/duplicate invoice number or negative amount before downloading ZIP."
                      return@OutlinedButton
                    }
                    entries.add(
                      InvoiceEntry(
                        position = i + 1,
                        invoiceNumber = no,
                        invoiceAmount = amt,
                        ewayBills = inv.ewayBills.map { it.trim().uppercase(Locale.US) }.filter { it.isNotBlank() },
                      )
                    )
                  }
                  validationErr = null
                  onDownloadAllInvoicesZip(entries, buildShipmentCtxJson())
                },
                modifier = Modifier.fillMaxWidth(),
              ) {
                Text("Download All Invoices (ZIP)", fontWeight = FontWeight.Bold, color = FalconPurple)
              }
            }
          }

          // ---------- Multiple Parcel Dimensions White Card ----------
          Surface(color = Color.White, shape = RoundedCornerShape(14.dp), border = BorderStroke(1.dp, FalconBorder)) {
            Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
              Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
              ) {
                Column(modifier = Modifier.weight(1f)) {
                  Text("Parcel Dimensions", fontWeight = FontWeight.ExtraBold, fontSize = 14.sp, color = FalconPurple)
                  Text("Weight is per ONE box. Total = Weight × Boxes.", fontSize = 11.sp, color = FalconMuted)
                }
                Button(
                  onClick = { parcelRows = parcelRows + UiParcelDraft() },
                  colors = ButtonDefaults.buttonColors(containerColor = greenAddColor, contentColor = Color.White),
                  contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                ) {
                  Text("+ Add Parcel", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                }
              }

              parcelRows.forEachIndexed { idx, p ->
                val rowW = p.weightPerBox.trim().toDoubleOrNull() ?: 0.0
                val rowB = p.boxes.trim().toIntOrNull() ?: 0
                val rowTotal = if (rowW > 0 && rowB >= 1) rowW * rowB else 0.0
                Surface(color = FalconBg, shape = RoundedCornerShape(12.dp), border = BorderStroke(1.dp, FalconBorder)) {
                  Column(modifier = Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Row(
                      modifier = Modifier.fillMaxWidth(),
                      horizontalArrangement = Arrangement.SpaceBetween,
                      verticalAlignment = Alignment.CenterVertically,
                    ) {
                      Text("Parcel Dimensions #${idx + 1}", fontWeight = FontWeight.ExtraBold, fontSize = 13.sp, color = FalconPurple)
                      Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                        Surface(color = FalconGreenBg, shape = RoundedCornerShape(8.dp)) {
                          Text(
                            "${cleanNumStr(rowTotal)} KG",
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
                            fontSize = 11.sp,
                            fontWeight = FontWeight.ExtraBold,
                            color = greenAddColor,
                          )
                        }
                        Button(
                          onClick = {
                            if (parcelRows.size > 1) {
                              parcelRows = parcelRows.toMutableList().also { it.removeAt(idx) }
                            }
                          },
                          enabled = parcelRows.size > 1,
                          colors = ButtonDefaults.buttonColors(containerColor = redRemColor, contentColor = Color.White),
                          contentPadding = PaddingValues(horizontal = 10.dp, vertical = 2.dp),
                        ) {
                          Text("−", fontWeight = FontWeight.ExtraBold, fontSize = 14.sp)
                        }
                      }
                    }
                    val pLKey = "parcel_${idx}_length"
                    val pWKey = "parcel_${idx}_width"
                    val pHKey = "parcel_${idx}_height"
                    val pWtKey = "parcel_${idx}_weight"
                    val pBoxKey = "parcel_${idx}_boxes"
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                      OutlinedTextField(
                        value = p.length,
                        onValueChange = { v ->
                          parcelRows = parcelRows.toMutableList().also { it[idx] = p.copy(length = v) }
                          clearFieldErr(pLKey, "parcels")
                        },
                        label = { Text("L (cm)") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                        isError = activeErrors[pLKey] != null || (idx == 0 && activeErrors["parcels"] != null),
                        supportingText = activeErrors[pLKey]?.let { err -> { Text(err, color = FalconRed, fontSize = 10.sp) } },
                        colors = redFieldColors,
                        modifier = Modifier.weight(1f).bringIntoViewRequester(bringReq(pLKey)).focusRequester(focusReq(pLKey)),
                      )
                      OutlinedTextField(
                        value = p.width,
                        onValueChange = { v ->
                          parcelRows = parcelRows.toMutableList().also { it[idx] = p.copy(width = v) }
                          clearFieldErr(pWKey, "parcels")
                        },
                        label = { Text("W (cm)") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                        isError = activeErrors[pWKey] != null,
                        supportingText = activeErrors[pWKey]?.let { err -> { Text(err, color = FalconRed, fontSize = 10.sp) } },
                        colors = redFieldColors,
                        modifier = Modifier.weight(1f).bringIntoViewRequester(bringReq(pWKey)).focusRequester(focusReq(pWKey)),
                      )
                      OutlinedTextField(
                        value = p.height,
                        onValueChange = { v ->
                          parcelRows = parcelRows.toMutableList().also { it[idx] = p.copy(height = v) }
                          clearFieldErr(pHKey, "parcels")
                        },
                        label = { Text("H (cm)") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                        isError = activeErrors[pHKey] != null,
                        supportingText = activeErrors[pHKey]?.let { err -> { Text(err, color = FalconRed, fontSize = 10.sp) } },
                        colors = redFieldColors,
                        modifier = Modifier.weight(1f).bringIntoViewRequester(bringReq(pHKey)).focusRequester(focusReq(pHKey)),
                      )
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                      OutlinedTextField(
                        value = p.weightPerBox,
                        onValueChange = { v ->
                          parcelRows = parcelRows.toMutableList().also { it[idx] = p.copy(weightPerBox = v) }
                          clearFieldErr(pWtKey, "parcels")
                        },
                        label = { Text("Weight / Box (KG)") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                        isError = activeErrors[pWtKey] != null,
                        supportingText = activeErrors[pWtKey]?.let { err -> { Text(err, color = FalconRed, fontSize = 10.sp) } },
                        colors = redFieldColors,
                        modifier = Modifier.weight(1f).bringIntoViewRequester(bringReq(pWtKey)).focusRequester(focusReq(pWtKey)),
                      )
                      OutlinedTextField(
                        value = p.boxes,
                        onValueChange = { v ->
                          parcelRows = parcelRows.toMutableList().also { it[idx] = p.copy(boxes = v) }
                          clearFieldErr(pBoxKey, "parcels")
                        },
                        label = { Text("Boxes") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        isError = activeErrors[pBoxKey] != null,
                        supportingText = activeErrors[pBoxKey]?.let { err -> { Text(err, color = FalconRed, fontSize = 10.sp) } },
                        colors = redFieldColors,
                        modifier = Modifier.weight(1f).bringIntoViewRequester(bringReq(pBoxKey)).focusRequester(focusReq(pBoxKey)),
                      )
                    }
                  }
                }
              }

              Surface(color = FalconSurface, shape = RoundedCornerShape(10.dp), border = BorderStroke(1.dp, FalconBorder)) {
                Row(
                  modifier = Modifier.fillMaxWidth().padding(10.dp),
                  horizontalArrangement = Arrangement.SpaceBetween,
                  verticalAlignment = Alignment.CenterVertically,
                ) {
                  Text("Total Boxes: $totalBoxes", fontWeight = FontWeight.Bold, fontSize = 13.sp, color = FalconPurple)
                  Text("Total Weight: ${cleanNumStr(totalWeightKg)} KG", fontWeight = FontWeight.ExtraBold, fontSize = 13.sp, color = greenAddColor)
                }
              }
            }
          }

          HorizontalDivider(color = FalconBorder)
          Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
          ) {
            Text("Sender (Consignor)", fontWeight = FontWeight.Bold, color = FalconPurple)
            OutlinedButton(
              onClick = { activeAddressScanTarget = "consignor" },
              contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
            ) {
              Text("Scan Address", fontSize = 11.sp, color = FalconPurple)
            }
          }
          OutlinedTextField(
            value = consignorName,
            onValueChange = { consignorName = it; clearFieldErr("consignor_name") },
            label = { Text("Sender Name *") },
            singleLine = true,
            isError = activeErrors["consignor_name"] != null,
            supportingText = activeErrors["consignor_name"]?.let { err -> { Text(err, color = FalconRed, fontSize = 11.sp) } },
            colors = redFieldColors,
            modifier = Modifier.fillMaxWidth().bringIntoViewRequester(bringReq("consignor_name")).focusRequester(focusReq("consignor_name")),
          )
          Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(
              value = consignorCity,
              onValueChange = { consignorCity = it; clearFieldErr("consignor_city") },
              label = { Text("Sender City *") },
              singleLine = true,
              isError = activeErrors["consignor_city"] != null,
              supportingText = activeErrors["consignor_city"]?.let { err -> { Text(err, color = FalconRed, fontSize = 11.sp) } },
              colors = redFieldColors,
              modifier = Modifier.weight(1f).bringIntoViewRequester(bringReq("consignor_city")).focusRequester(focusReq("consignor_city")),
            )
            OutlinedTextField(
              value = consignorPincode,
              onValueChange = { consignorPincode = it; clearFieldErr("consignor_pincode", "consignor_city") },
              label = { Text("Sender Pincode") },
              singleLine = true,
              isError = activeErrors["consignor_pincode"] != null,
              supportingText = activeErrors["consignor_pincode"]?.let { err -> { Text(err, color = FalconRed, fontSize = 11.sp) } },
              colors = redFieldColors,
              modifier = Modifier.weight(1f).bringIntoViewRequester(bringReq("consignor_pincode")).focusRequester(focusReq("consignor_pincode")),
            )
          }
          OutlinedTextField(
            value = consignorPhone,
            onValueChange = { consignorPhone = it; clearFieldErr("consignor_phone") },
            label = { Text("Sender Phone") },
            singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
            isError = activeErrors["consignor_phone"] != null,
            supportingText = activeErrors["consignor_phone"]?.let { err -> { Text(err, color = FalconRed, fontSize = 11.sp) } },
            colors = redFieldColors,
            modifier = Modifier.fillMaxWidth().bringIntoViewRequester(bringReq("consignor_phone")).focusRequester(focusReq("consignor_phone")),
          )
          OutlinedTextField(value = consignorAddress, onValueChange = { consignorAddress = it }, label = { Text("Sender Address") }, modifier = Modifier.fillMaxWidth())

          HorizontalDivider(color = FalconBorder)
          Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
          ) {
            Text("Recipient (Consignee)", fontWeight = FontWeight.Bold, color = FalconPurple)
            OutlinedButton(
              onClick = { activeAddressScanTarget = "receiver" },
              contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
            ) {
              Text("Scan Address", fontSize = 11.sp, color = FalconPurple)
            }
          }
          OutlinedTextField(
            value = receiverName,
            onValueChange = { receiverName = it; clearFieldErr("receiver_name") },
            label = { Text("Recipient Name *") },
            singleLine = true,
            isError = activeErrors["receiver_name"] != null,
            supportingText = activeErrors["receiver_name"]?.let { err -> { Text(err, color = FalconRed, fontSize = 11.sp) } },
            colors = redFieldColors,
            modifier = Modifier.fillMaxWidth().bringIntoViewRequester(bringReq("receiver_name")).focusRequester(focusReq("receiver_name")),
          )
          Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(
              value = receiverCity,
              onValueChange = { receiverCity = it; clearFieldErr("receiver_city") },
              label = { Text("Recipient City *") },
              singleLine = true,
              isError = activeErrors["receiver_city"] != null,
              supportingText = activeErrors["receiver_city"]?.let { err -> { Text(err, color = FalconRed, fontSize = 11.sp) } },
              colors = redFieldColors,
              modifier = Modifier.weight(1f).bringIntoViewRequester(bringReq("receiver_city")).focusRequester(focusReq("receiver_city")),
            )
            OutlinedTextField(
              value = receiverPincode,
              onValueChange = { receiverPincode = it; clearFieldErr("receiver_pincode", "receiver_city") },
              label = { Text("Recipient Pincode") },
              singleLine = true,
              isError = activeErrors["receiver_pincode"] != null,
              supportingText = activeErrors["receiver_pincode"]?.let { err -> { Text(err, color = FalconRed, fontSize = 11.sp) } },
              colors = redFieldColors,
              modifier = Modifier.weight(1f).bringIntoViewRequester(bringReq("receiver_pincode")).focusRequester(focusReq("receiver_pincode")),
            )
          }
          OutlinedTextField(
            value = receiverPhone,
            onValueChange = { receiverPhone = it; clearFieldErr("receiver_phone") },
            label = { Text("Recipient Phone") },
            singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
            isError = activeErrors["receiver_phone"] != null,
            supportingText = activeErrors["receiver_phone"]?.let { err -> { Text(err, color = FalconRed, fontSize = 11.sp) } },
            colors = redFieldColors,
            modifier = Modifier.fillMaxWidth().bringIntoViewRequester(bringReq("receiver_phone")).focusRequester(focusReq("receiver_phone")),
          )
          OutlinedTextField(value = receiverAddress, onValueChange = { receiverAddress = it }, label = { Text("Recipient Address") }, modifier = Modifier.fillMaxWidth())

          HorizontalDivider(color = FalconBorder)
          Text("Charges, Product & COD", fontWeight = FontWeight.Bold, color = FalconPurple)
          Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(
              value = rate,
              onValueChange = { rate = it; clearFieldErr("rate") },
              label = { Text("Freight Charge (₹, optional)") },
              singleLine = true,
              keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
              isError = activeErrors["rate"] != null,
              supportingText = activeErrors["rate"]?.let { err -> { Text(err, color = FalconRed, fontSize = 11.sp) } },
              colors = redFieldColors,
              modifier = Modifier.weight(1f).bringIntoViewRequester(bringReq("rate")).focusRequester(focusReq("rate")),
            )
            OutlinedTextField(value = otherCharges, onValueChange = { otherCharges = it }, label = { Text("Other / Hamali (₹)") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal), modifier = Modifier.weight(1f))
          }
          OutlinedTextField(value = productName, onValueChange = { productName = it }, label = { Text("Product / Material Description") }, singleLine = true, modifier = Modifier.fillMaxWidth())
          SimpleDropdownField("Risk Cover", riskCoverType, options.riskCoverTypes) { riskCoverType = it }

          Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween, modifier = Modifier.fillMaxWidth()) {
            Text("Fuel surcharge applied", fontWeight = FontWeight.SemiBold)
            Switch(checked = isFuelCharge, onCheckedChange = { isFuelCharge = it })
          }
          Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween, modifier = Modifier.fillMaxWidth()) {
            Text("Collect COD on delivery", fontWeight = FontWeight.SemiBold)
            Switch(checked = isCod, onCheckedChange = { isCod = it; if (!it) clearFieldErr("cod_amount") })
          }
          if (isCod) {
            OutlinedTextField(
              value = codAmount,
              onValueChange = { codAmount = it; clearFieldErr("cod_amount") },
              label = { Text("COD Amount (₹) *") },
              singleLine = true,
              keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
              isError = activeErrors["cod_amount"] != null,
              supportingText = activeErrors["cod_amount"]?.let { err -> { Text(err, color = FalconRed, fontSize = 11.sp) } },
              colors = redFieldColors,
              modifier = Modifier.fillMaxWidth().bringIntoViewRequester(bringReq("cod_amount")).focusRequester(focusReq("cod_amount")),
            )
          }
          OutlinedTextField(value = internalNote, onValueChange = { internalNote = it }, label = { Text("Internal Note") }, modifier = Modifier.fillMaxWidth())

          validationErr?.let { Text(it, color = FalconRed, fontSize = 12.sp, fontWeight = FontWeight.SemiBold) }
        }

        // Bottom Sticky Action Bar: Clear | Save | Save and Book
        HorizontalDivider(color = FalconBorder)
        Row(
          modifier = Modifier.fillMaxWidth().background(Color.White).padding(horizontal = 12.dp, vertical = 10.dp),
          horizontalArrangement = Arrangement.spacedBy(8.dp),
          verticalAlignment = Alignment.CenterVertically,
        ) {
          OutlinedButton(
            onClick = { showClearConfirm = true },
            colors = ButtonDefaults.outlinedButtonColors(contentColor = redRemColor),
            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 10.dp),
          ) {
            Text("Clear", fontWeight = FontWeight.Bold, fontSize = 13.sp)
          }
          OutlinedButton(
            onClick = { submitWithAction("save") },
            modifier = Modifier.weight(1f),
            contentPadding = PaddingValues(horizontal = 10.dp, vertical = 10.dp),
          ) {
            Text("Save", fontWeight = FontWeight.Bold, fontSize = 13.sp, color = FalconPurple)
          }
          Button(
            onClick = { submitWithAction("save_and_book") },
            colors = ButtonDefaults.buttonColors(containerColor = FalconPurple),
            modifier = Modifier.weight(1.3f),
            shape = RoundedCornerShape(10.dp),
            contentPadding = PaddingValues(horizontal = 10.dp, vertical = 10.dp),
          ) {
            Icon(Icons.Default.Check, contentDescription = null, modifier = Modifier.size(16.dp))
            Spacer(modifier = Modifier.width(4.dp))
            Text("Save & Book", fontWeight = FontWeight.Bold, fontSize = 13.sp)
          }
        }
      }
    }
  }

  if (showClearConfirm) {
    AlertDialog(
      onDismissRequest = { showClearConfirm = false },
      title = { Text("Clear Shipment Form?") },
      text = { Text("Reset all fields, invoices, E-Way bills, parcel dimensions, and calculated totals back to zero?") },
      confirmButton = {
        Button(
          onClick = {
            showClearConfirm = false
            awb = if (isEditing) existing?.awb.orEmpty() else generateAutoAwb()
            trackingNumber = ""
            customerReference = ""
            bookingDate = today
            vehicleNumber = ""
            vehicleType = ""
            consignorName = ""
            consignorPhone = ""
            consignorPincode = ""
            consignorAddress = ""
            receiverName = ""
            receiverCity = ""
            receiverPincode = ""
            receiverPhone = ""
            receiverAddress = ""
            productName = ""
            rate = ""
            otherCharges = "0"
            isCod = false
            codAmount = ""
            isFuelCharge = false
            internalNote = ""
            validationErr = null
            localFieldErrors = emptyMap()
            invoiceRows = listOf(UiInvoiceDraft())
            parcelRows = listOf(UiParcelDraft())
          },
          colors = ButtonDefaults.buttonColors(containerColor = redRemColor, contentColor = Color.White),
        ) {
          Text("Clear All")
        }
      },
      dismissButton = {
        TextButton(onClick = { showClearConfirm = false }) { Text("Cancel") }
      },
    )
  }

  activeAddressScanTarget?.let { target ->
    AddressScanCropDialog(
      title = if (target == "receiver") "Scan & Crop Recipient Address" else "Scan & Crop Sender Address",
      defaultBranch = branch.ifBlank { defaultBranch },
      onDismiss = { activeAddressScanTarget = null },
      onScanned = { res ->
        if (target == "receiver") {
          if (res.name.isNotBlank()) receiverName = res.name
          if (res.city.isNotBlank()) receiverCity = res.city
          if (res.pincode.isNotBlank()) receiverPincode = res.pincode
          if (res.phone.isNotBlank()) receiverPhone = res.phone
          if (res.address.isNotBlank()) receiverAddress = res.address
        } else {
          if (res.name.isNotBlank()) consignorName = res.name
          if (res.city.isNotBlank()) consignorCity = res.city
          if (res.pincode.isNotBlank()) consignorPincode = res.pincode
          if (res.phone.isNotBlank()) consignorPhone = res.phone
          if (res.address.isNotBlank()) consignorAddress = res.address
        }
        val who = if (target == "receiver") "Recipient" else "Sender"
        Toast.makeText(formContext, "Filled $who address (${res.filledCount} fields)", Toast.LENGTH_SHORT).show()
        activeAddressScanTarget = null
      },
    )
  }
}

@Composable
private fun AddressScanCropDialog(
  title: String,
  defaultBranch: String,
  onDismiss: () -> Unit,
  onScanned: (ParsedAddressResult) -> Unit,
) {
  val context = LocalContext.current
  val scope = rememberCoroutineScope()
  var sourceBitmap by remember { mutableStateOf<Bitmap?>(null) }
  var pendingCameraUri by remember { mutableStateOf<Uri?>(null) }
  var isScanning by remember { mutableStateOf(false) }
  var statusMsg by remember { mutableStateOf<String?>("Choose Camera or Upload Photo, crop the address, then tap Done.") }

  // Normalized crop rectangle [0..1]
  var cropLeft by remember { mutableStateOf(0.08f) }
  var cropTop by remember { mutableStateOf(0.15f) }
  var cropRight by remember { mutableStateOf(0.92f) }
  var cropBottom by remember { mutableStateOf(0.80f) }
  var containerSize by remember { mutableStateOf(IntSize.Zero) }

  fun loadImageUri(uri: Uri) {
    try {
      sourceBitmap = decodeBitmapForCrop(context, uri)
      cropLeft = 0.08f
      cropTop = 0.15f
      cropRight = 0.92f
      cropBottom = 0.80f
      statusMsg = "Drag box or corners around ONLY the address, then tap Done."
    } catch (e: Exception) {
      statusMsg = e.message ?: "Could not load selected image."
    }
  }

  val cameraLauncher = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { saved ->
    val uri = pendingCameraUri
    if (saved && uri != null) loadImageUri(uri)
  }
  val galleryLauncher = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
    if (uri != null) loadImageUri(uri)
  }
  val camPermLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
    if (granted) {
      val f = File(context.cacheDir, "addr_scan_${System.currentTimeMillis()}.jpg")
      val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", f)
      pendingCameraUri = uri
      cameraLauncher.launch(uri)
    } else {
      statusMsg = "Camera permission denied. Use Upload Photo instead."
    }
  }

  Dialog(
    onDismissRequest = onDismiss,
    properties = DialogProperties(usePlatformDefaultWidth = false),
  ) {
    Surface(
      modifier = Modifier.fillMaxWidth().padding(14.dp),
      shape = RoundedCornerShape(18.dp),
      color = FalconBg,
    ) {
      Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(
          modifier = Modifier.fillMaxWidth(),
          horizontalArrangement = Arrangement.SpaceBetween,
          verticalAlignment = Alignment.CenterVertically,
        ) {
          Text(title, fontWeight = FontWeight.ExtraBold, fontSize = 16.sp, color = FalconPurple)
          IconButton(onClick = onDismiss) { Icon(Icons.Default.Close, contentDescription = "Close") }
        }

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
          Button(
            onClick = {
              val granted = ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
              if (granted) {
                val f = File(context.cacheDir, "addr_scan_${System.currentTimeMillis()}.jpg")
                val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", f)
                pendingCameraUri = uri
                cameraLauncher.launch(uri)
              } else {
                camPermLauncher.launch(Manifest.permission.CAMERA)
              }
            },
            enabled = !isScanning,
            colors = ButtonDefaults.buttonColors(containerColor = FalconPurple),
            modifier = Modifier.weight(1f),
          ) {
            Text("Camera", fontSize = 12.sp)
          }
          OutlinedButton(
            onClick = { galleryLauncher.launch("image/*") },
            enabled = !isScanning,
            modifier = Modifier.weight(1f),
          ) {
            Text("Upload Photo", fontSize = 12.sp)
          }
        }

        val bmp = sourceBitmap
        if (bmp != null) {
          val aspectRatio = (bmp.width.toFloat() / bmp.height.coerceAtLeast(1).toFloat()).coerceIn(0.45f, 2.2f)
          Box(
            modifier = Modifier
              .fillMaxWidth()
              .height(290.dp)
              .clip(RoundedCornerShape(12.dp))
              .background(Color(0xFF0F172A))
              .onSizeChanged { containerSize = it },
          ) {
            Image(
              bitmap = bmp.asImageBitmap(),
              contentDescription = "Captured address image",
              contentScale = ContentScale.Fit,
              modifier = Modifier.fillMaxSize(),
            )
            // Compute actual fitted image rect inside ContentScale.Fit box
            val boxW = containerSize.width.toFloat().coerceAtLeast(1f)
            val boxH = containerSize.height.toFloat().coerceAtLeast(1f)
            val imgRatio = bmp.width.toFloat() / bmp.height.coerceAtLeast(1).toFloat()
            val boxRatio = boxW / boxH
            val drawW: Float
            val drawH: Float
            val offX: Float
            val offY: Float
            if (imgRatio > boxRatio) {
              drawW = boxW
              drawH = boxW / imgRatio
              offX = 0f
              offY = (boxH - drawH) / 2f
            } else {
              drawH = boxH
              drawW = boxH * imgRatio
              offY = 0f
              offX = (boxW - drawW) / 2f
            }

            var dragMode by remember { mutableStateOf("") }
            Canvas(
              modifier = Modifier
                .fillMaxSize()
                .pointerInput(bmp, containerSize) {
                  detectDragGestures(
                    onDragStart = { pos ->
                      val lx = offX + cropLeft * drawW
                      val ty = offY + cropTop * drawH
                      val rx = offX + cropRight * drawW
                      val by = offY + cropBottom * drawH
                      val hitR = 44f
                      dragMode = when {
                        (pos - Offset(lx, ty)).getDistance() <= hitR -> "nw"
                        (pos - Offset(rx, ty)).getDistance() <= hitR -> "ne"
                        (pos - Offset(lx, by)).getDistance() <= hitR -> "sw"
                        (pos - Offset(rx, by)).getDistance() <= hitR -> "se"
                        pos.x in lx..rx && pos.y in ty..by -> "move"
                        else -> ""
                      }
                    },
                    onDragEnd = { dragMode = "" },
                    onDragCancel = { dragMode = "" },
                    onDrag = { change, drag ->
                      change.consume()
                      val dx = drag.x / drawW.coerceAtLeast(1f)
                      val dy = drag.y / drawH.coerceAtLeast(1f)
                      val minSpan = 0.08f
                      when (dragMode) {
                        "move" -> {
                          val w = cropRight - cropLeft
                          val h = cropBottom - cropTop
                          val nl = (cropLeft + dx).coerceIn(0f, 1f - w)
                          val nt = (cropTop + dy).coerceIn(0f, 1f - h)
                          cropLeft = nl
                          cropTop = nt
                          cropRight = nl + w
                          cropBottom = nt + h
                        }
                        "nw" -> {
                          cropLeft = (cropLeft + dx).coerceIn(0f, cropRight - minSpan)
                          cropTop = (cropTop + dy).coerceIn(0f, cropBottom - minSpan)
                        }
                        "ne" -> {
                          cropRight = (cropRight + dx).coerceIn(cropLeft + minSpan, 1f)
                          cropTop = (cropTop + dy).coerceIn(0f, cropBottom - minSpan)
                        }
                        "sw" -> {
                          cropLeft = (cropLeft + dx).coerceIn(0f, cropRight - minSpan)
                          cropBottom = (cropBottom + dy).coerceIn(cropTop + minSpan, 1f)
                        }
                        "se" -> {
                          cropRight = (cropRight + dx).coerceIn(cropLeft + minSpan, 1f)
                          cropBottom = (cropBottom + dy).coerceIn(cropTop + minSpan, 1f)
                        }
                      }
                    },
                  )
                },
            ) {
              val lx = offX + cropLeft * drawW
              val ty = offY + cropTop * drawH
              val rx = offX + cropRight * drawW
              val by = offY + cropBottom * drawH
              val scrim = Color.Black.copy(alpha = 0.54f)
              // 4 scrim bands outside crop box
              drawRect(scrim, topLeft = Offset.Zero, size = Size(size.width, ty.coerceAtLeast(0f)))
              drawRect(scrim, topLeft = Offset(0f, by), size = Size(size.width, (size.height - by).coerceAtLeast(0f)))
              drawRect(scrim, topLeft = Offset(0f, ty), size = Size(lx.coerceAtLeast(0f), (by - ty).coerceAtLeast(0f)))
              drawRect(scrim, topLeft = Offset(rx, ty), size = Size((size.width - rx).coerceAtLeast(0f), (by - ty).coerceAtLeast(0f)))
              // Crop rectangle & corner handles
              drawRect(Color.White, topLeft = Offset(lx, ty), size = Size(rx - lx, by - ty), style = Stroke(width = 3f))
              listOf(Offset(lx, ty), Offset(rx, ty), Offset(lx, by), Offset(rx, by)).forEach { pt ->
                drawCircle(FalconCoral, radius = 14f, center = pt)
                drawCircle(Color.White, radius = 14f, center = pt, style = Stroke(width = 3f))
              }
            }
          }

          Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            OutlinedButton(
              onClick = {
                cropLeft = 0.03f
                cropTop = 0.03f
                cropRight = 0.97f
                cropBottom = 0.97f
              },
              enabled = !isScanning,
              modifier = Modifier.weight(0.9f),
            ) {
              Text("Reset Crop", fontSize = 12.sp)
            }
            Button(
              onClick = {
                isScanning = true
                statusMsg = "Reading cropped address..."
                scope.launch {
                  try {
                    val sx = (cropLeft * bmp.width).toInt().coerceIn(0, bmp.width - 1)
                    val sy = (cropTop * bmp.height).toInt().coerceIn(0, bmp.height - 1)
                    val sw = ((cropRight - cropLeft) * bmp.width).toInt().coerceIn(1, bmp.width - sx)
                    val sh = ((cropBottom - cropTop) * bmp.height).toInt().coerceIn(1, bmp.height - sy)
                    val cropped = Bitmap.createBitmap(bmp, sx, sy, sw, sh)
                    val parsed = scanAddressFromBitmap(cropped, defaultBranch)
                    if (parsed.filledCount > 0) {
                      onScanned(parsed)
                    } else {
                      statusMsg = "Could not detect address fields in crop. Adjust corners and tap Done."
                    }
                  } catch (e: Exception) {
                    statusMsg = e.message ?: "Scan failed. Try again."
                  } finally {
                    isScanning = false
                  }
                }
              },
              enabled = !isScanning,
              colors = ButtonDefaults.buttonColors(containerColor = FalconPurple),
              modifier = Modifier.weight(1.3f),
            ) {
              Text(if (isScanning) "Scanning..." else "Done — Scan Address", fontSize = 12.sp, fontWeight = FontWeight.Bold)
            }
          }
        }

        if (!statusMsg.isNullOrBlank()) {
          Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (isScanning) CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
            Text(statusMsg ?: "", fontSize = 12.sp, color = FalconPurple, fontWeight = FontWeight.SemiBold)
          }
        }
      }
    }
  }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SimpleDropdownField(
  label: String,
  value: String,
  options: List<String>,
  displayMapper: (String) -> String = { it },
  onSelect: (String) -> Unit,
) {
  var expanded by remember { mutableStateOf(false) }
  ExposedDropdownMenuBox(expanded = expanded, onExpandedChange = { expanded = !expanded }) {
    OutlinedTextField(
      value = displayMapper(value),
      onValueChange = {},
      readOnly = true,
      singleLine = true,
      label = { Text(label) },
      trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = expanded) },
      modifier = Modifier.menuAnchor(MenuAnchorType.PrimaryNotEditable).fillMaxWidth(),
    )
    ExposedDropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
      options.forEach { opt ->
        DropdownMenuItem(
          text = { Text(displayMapper(opt)) },
          onClick = {
            onSelect(opt)
            expanded = false
          },
        )
      }
    }
  }
}

@Composable
private fun StatusBadgeChip(status: String) {
  val (bg, fg) = when (status) {
    "Delivered" -> FalconGreenBg to FalconGreen
    "Exception", "RTO" -> FalconRedBg to FalconRed
    "Out for Delivery", "In Transit", "Picked Up" -> FalconAmberBg to FalconAmber
    else -> FalconSurface to FalconPurple
  }
  Surface(color = bg, shape = RoundedCornerShape(999.dp)) {
    Text(
      status,
      color = fg,
      fontSize = 11.sp,
      fontWeight = FontWeight.Bold,
      modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
    )
  }
}

@Composable
private fun PdfPreviewDialog(
  artifact: GeneratedPdfArtifact,
  onDismiss: () -> Unit,
) {
  val context = LocalContext.current
  var pages by remember(artifact.cacheFile.absolutePath) { mutableStateOf<List<Bitmap>>(emptyList()) }

  LaunchedEffect(artifact.cacheFile.absolutePath) {
    pages = runCatching { FalconPdfExporter.renderPagesToBitmaps(artifact.cacheFile) }.getOrDefault(emptyList())
  }

  Dialog(
    onDismissRequest = onDismiss,
    properties = DialogProperties(usePlatformDefaultWidth = false),
  ) {
    Surface(
      modifier = Modifier.fillMaxSize().padding(10.dp),
      shape = RoundedCornerShape(20.dp),
      color = FalconBg,
    ) {
      Column(modifier = Modifier.fillMaxSize()) {
        Row(
          modifier = Modifier.fillMaxWidth().background(Color.White).padding(horizontal = 16.dp, vertical = 12.dp),
          horizontalArrangement = Arrangement.SpaceBetween,
          verticalAlignment = Alignment.CenterVertically,
        ) {
          Column(modifier = Modifier.weight(1f)) {
            Text(
              if (artifact.kind == DocumentKind.BILLT) "Bill-T · ${artifact.awb}" else "Invoice · ${artifact.awb}",
              fontWeight = FontWeight.ExtraBold,
              fontSize = 17.sp,
              color = FalconPurple,
            )
            Text(
              if (artifact.savedToDownloads) "Saved to Downloads/${artifact.fileName}" else artifact.fileName,
              fontSize = 11.sp,
              color = FalconGreen,
              maxLines = 1,
              overflow = TextOverflow.Ellipsis,
            )
          }
          IconButton(onClick = onDismiss) {
            Icon(Icons.Default.Close, contentDescription = "Close")
          }
        }
        HorizontalDivider(color = FalconBorder)

        if (pages.isEmpty()) {
          Box(modifier = Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
            CircularProgressIndicator(color = FalconPurple)
          }
        } else {
          LazyColumn(
            modifier = Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
          ) {
            items(pages.size) { idx ->
              Surface(
                shape = RoundedCornerShape(10.dp),
                color = Color.White,
                border = BorderStroke(1.dp, FalconBorder),
                modifier = Modifier.fillMaxWidth(),
              ) {
                Column(modifier = Modifier.padding(6.dp)) {
                  Image(
                    bitmap = pages[idx].asImageBitmap(),
                    contentDescription = "Page ${idx + 1}",
                    modifier = Modifier.fillMaxWidth(),
                    contentScale = ContentScale.FillWidth,
                  )
                }
              }
            }
          }
        }

        HorizontalDivider(color = FalconBorder)
        Row(
          modifier = Modifier.fillMaxWidth().background(Color.White).padding(12.dp),
          horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
          OutlinedButton(
            onClick = {
              runCatching { FalconPdfExporter.openPdfExternal(context, artifact) }
                .onFailure { Toast.makeText(context, "Saved in Downloads/${artifact.fileName}", Toast.LENGTH_SHORT).show() }
            },
            modifier = Modifier.weight(1f),
          ) {
            Text("Open PDF", fontSize = 12.sp)
          }
          Button(
            onClick = { FalconPdfExporter.printPdf(context, artifact) },
            colors = ButtonDefaults.buttonColors(containerColor = FalconPurple),
            modifier = Modifier.weight(1f),
          ) {
            Text("Print", fontSize = 12.sp, fontWeight = FontWeight.Bold)
          }
          Button(
            onClick = {
              runCatching { FalconPdfExporter.sharePdfExternal(context, artifact) }
            },
            colors = ButtonDefaults.buttonColors(containerColor = FalconCoral, contentColor = FalconInk),
            modifier = Modifier.weight(1f),
          ) {
            Text("Share", fontSize = 12.sp, fontWeight = FontWeight.Bold)
          }
        }
      }
    }
  }
}

private fun formatRupees(amount: Double?): String {
  if (amount == null) return "Quotation"
  val nf = NumberFormat.getNumberInstance(Locale.Builder().setLanguage("en").setRegion("IN").build()).apply {
    maximumFractionDigits = 2
    minimumFractionDigits = 0
  }
  return "₹${nf.format(amount)}"
}
