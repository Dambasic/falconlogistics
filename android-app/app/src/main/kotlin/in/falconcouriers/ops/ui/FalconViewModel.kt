package `in`.falconcouriers.ops.ui

import android.app.Application
import android.content.Context
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import `in`.falconcouriers.ops.data.ApiException
import `in`.falconcouriers.ops.data.AppOptions
import `in`.falconcouriers.ops.data.CreateShipmentDraft
import `in`.falconcouriers.ops.data.DashboardMetrics
import `in`.falconcouriers.ops.data.FalconApiClient
import `in`.falconcouriers.ops.data.InvoiceEntry
import `in`.falconcouriers.ops.data.PublicTrackingResult
import org.json.JSONObject
import `in`.falconcouriers.ops.data.ShipmentDetail
import `in`.falconcouriers.ops.data.ShipmentSummary
import `in`.falconcouriers.ops.data.UserSession
import `in`.falconcouriers.ops.data.WorkspaceSettings
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

enum class AppTab {
  OVERVIEW,
  SHIPMENTS,
  SCAN,
  SETTINGS,
}

data class FalconUiState(
  val initializing: Boolean = true,
  val user: UserSession? = null,
  val serverUrl: String = FalconApiClient.BASE_URL,
  val serverReachable: Boolean? = null,
  val serverStatusText: String = "",
  val activeTab: AppTab = AppTab.OVERVIEW,
  val options: AppOptions = AppOptions(),
  val settings: WorkspaceSettings = WorkspaceSettings(),
  val dashboard: DashboardMetrics? = null,
  val shipments: List<ShipmentSummary> = emptyList(),
  val searchQuery: String = "",
  val statusFilter: String = "",
  val showArchived: Boolean = false,
  val isSyncing: Boolean = false,
  val lastSyncedLabel: String = "",
  val selectedShipment: ShipmentDetail? = null,
  val scannedShipment: ShipmentDetail? = null,
  val previewPdfArtifact: GeneratedPdfArtifact? = null,
  val isGeneratingPdf: Boolean = false,
  val scanError: String? = null,
  val isLoadingScan: Boolean = false,
  val showCreateSheet: Boolean = false,
  val editingShipment: ShipmentDetail? = null,
  val shipmentFormFieldErrors: Map<String, String> = emptyMap(),
  val shipmentFormErrorText: String? = null,
  val authError: String? = null,
  val isSigningIn: Boolean = false,
  val publicTrackResult: PublicTrackingResult? = null,
  val publicTrackError: String? = null,
  val isPublicTracking: Boolean = false,
  val toastMessage: String? = null,
)

class FalconViewModel(application: Application) : AndroidViewModel(application) {
  private val api = FalconApiClient(application)
  private val _ui = MutableStateFlow(FalconUiState(serverUrl = api.getServerUrl()))
  val ui: StateFlow<FalconUiState> = _ui.asStateFlow()

  private var syncLoopJob: Job? = null

  init {
    restoreSession()
  }

  fun clearToast() {
    _ui.update { it.copy(toastMessage = null) }
  }

  fun showToast(msg: String) {
    _ui.update { it.copy(toastMessage = msg) }
  }

  fun testServerConnection() {
    viewModelScope.launch {
      _ui.update { it.copy(serverStatusText = "Checking live connection...") }
      try {
        val ok = api.healthCheck()
        _ui.update {
          it.copy(
            serverReachable = ok,
            serverStatusText = if (ok) "Connected to Falcon Cloud (Live)" else "Server returned unhealthy status",
          )
        }
      } catch (e: Exception) {
        _ui.update {
          it.copy(
            serverReachable = false,
            serverStatusText = "Unreachable: ${e.message ?: "Check internet connection"}",
          )
        }
      }
    }
  }

  private fun restoreSession() {
    viewModelScope.launch {
      _ui.update { it.copy(initializing = true) }
      try {
        val session = api.getSession()
        _ui.update { it.copy(user = session, serverReachable = true, initializing = false) }
        if (session != null) {
          onSignedIn()
        }
      } catch (_e: Exception) {
        _ui.update { it.copy(user = null, initializing = false) }
      }
    }
  }

  fun login(email: String, password: String) {
    if (email.isBlank() || password.isBlank()) {
      _ui.update { it.copy(authError = "Enter email and password.") }
      return
    }
    viewModelScope.launch {
      _ui.update { it.copy(isSigningIn = true, authError = null) }
      try {
        val user = api.login(email, password)
        _ui.update { it.copy(user = user, isSigningIn = false, serverReachable = true) }
        onSignedIn()
      } catch (e: Exception) {
        _ui.update {
          it.copy(
            isSigningIn = false,
            authError = e.message ?: "Sign-in failed. Check credentials & server URL.",
          )
        }
      }
    }
  }

  fun logout() {
    syncLoopJob?.cancel()
    viewModelScope.launch {
      api.logout()
      _ui.update {
        FalconUiState(
          initializing = false,
          user = null,
          serverUrl = api.getServerUrl(),
          toastMessage = "Signed out.",
        )
      }
    }
  }

  private fun onSignedIn() {
    viewModelScope.launch {
      runCatching { api.getOptions() }.getOrNull()?.let { opts ->
        _ui.update { it.copy(options = opts) }
      }
      runCatching { api.getSettings() }.getOrNull()?.let { cfg ->
        _ui.update { it.copy(settings = cfg) }
      }
      refreshWorkspaceData()
      startAutoSyncLoop()
    }
  }

  private fun startAutoSyncLoop() {
    syncLoopJob?.cancel()
    syncLoopJob = viewModelScope.launch {
      while (isActive) {
        delay(15_000L)
        if (_ui.value.user != null) {
          refreshWorkspaceData(silent = true)
        }
      }
    }
  }

  fun setTab(tab: AppTab) {
    _ui.update { it.copy(activeTab = tab) }
    if (_ui.value.user != null && (tab == AppTab.OVERVIEW || tab == AppTab.SHIPMENTS)) {
      refreshWorkspaceData(silent = true)
    }
  }

  fun refreshWorkspaceData(silent: Boolean = false) {
    if (_ui.value.user == null) return
    viewModelScope.launch {
      if (!silent) _ui.update { it.copy(isSyncing = true) }
      try {
        val dash = api.getDashboard()
        val list = api.listShipments(_ui.value.searchQuery, _ui.value.statusFilter, _ui.value.showArchived)
        val timeStr = SimpleDateFormat("HH:mm:ss", Locale.getDefault()).format(Date())
        _ui.update {
          it.copy(
            dashboard = dash,
            shipments = list,
            isSyncing = false,
            serverReachable = true,
            lastSyncedLabel = "Synced $timeStr",
          )
        }
      } catch (e: ApiException) {
        if (e.statusCode == 401) {
          syncLoopJob?.cancel()
          _ui.update { it.copy(user = null, isSyncing = false, authError = "Session expired. Please sign in again.") }
        } else {
          _ui.update { it.copy(isSyncing = false) }
          if (!silent) showToast(e.message ?: "Sync failed")
        }
      } catch (e: Exception) {
        _ui.update { it.copy(isSyncing = false, serverReachable = false) }
        if (!silent) showToast(e.message ?: "Network error while syncing")
      }
    }
  }

  fun setSearchQuery(q: String) {
    _ui.update { it.copy(searchQuery = q) }
    refreshWorkspaceData(silent = true)
  }

  fun setStatusFilter(status: String) {
    _ui.update { it.copy(statusFilter = status) }
    refreshWorkspaceData(silent = true)
  }

  fun setShowArchived(archived: Boolean) {
    _ui.update { it.copy(showArchived = archived) }
    refreshWorkspaceData(silent = true)
  }

  fun archiveOrRestoreShipment(shipment: ShipmentDetail) {
    viewModelScope.launch {
      val wasArchived = !shipment.archivedAt.isNullOrBlank()
      try {
        if (wasArchived) {
          api.restoreShipment(shipment.id)
        } else {
          api.archiveShipment(shipment.id)
        }
        _ui.update {
          it.copy(
            selectedShipment = null,
            toastMessage = if (wasArchived) "${shipment.awb} restored to active shipments" else "${shipment.awb} moved to Archive",
          )
        }
        refreshWorkspaceData(silent = true)
      } catch (e: Exception) {
        showToast(e.message ?: "Action failed")
      }
    }
  }

  fun deleteShipmentPermanently(shipment: ShipmentDetail) {
    viewModelScope.launch {
      try {
        api.deleteShipmentPermanently(shipment.id)
        _ui.update {
          it.copy(
            selectedShipment = null,
            scannedShipment = if (it.scannedShipment?.id == shipment.id) null else it.scannedShipment,
            toastMessage = "${shipment.awb} permanently deleted",
          )
        }
        refreshWorkspaceData(silent = true)
      } catch (e: Exception) {
        showToast(e.message ?: "Permanent delete failed")
      }
    }
  }

  fun openShipmentDetail(id: Int) {
    viewModelScope.launch {
      try {
        val detail = api.getShipment(id)
        _ui.update { it.copy(selectedShipment = detail) }
      } catch (e: Exception) {
        showToast(e.message ?: "Could not load shipment details")
      }
    }
  }

  fun closeShipmentDetail() {
    _ui.update { it.copy(selectedShipment = null) }
  }

  fun lookupAwbForScan(awb: String) {
    val clean = awb.trim().uppercase()
    if (clean.isBlank()) return
    viewModelScope.launch {
      _ui.update { it.copy(isLoadingScan = true, scanError = null) }
      try {
        val detail = api.getShipmentByAwb(clean)
        _ui.update { it.copy(isLoadingScan = false, scannedShipment = detail, scanError = null) }
      } catch (e: Exception) {
        _ui.update { it.copy(isLoadingScan = false, scannedShipment = null, scanError = e.message ?: "Not found") }
      }
    }
  }

  fun clearScanResult() {
    _ui.update { it.copy(scannedShipment = null, scanError = null) }
  }

  fun updateShipmentStatus(id: Int, newStatus: String, location: String, note: String, onDone: (() -> Unit)? = null) {
    viewModelScope.launch {
      try {
        val updated = api.updateShipmentStatus(id, newStatus, location, note)
        _ui.update { state ->
          state.copy(
            selectedShipment = if (state.selectedShipment?.id == id) updated else state.selectedShipment,
            scannedShipment = if (state.scannedShipment?.id == id) updated else state.scannedShipment,
            toastMessage = "${updated.awb} updated to $newStatus",
          )
        }
        refreshWorkspaceData(silent = true)
        onDone?.invoke()
      } catch (e: Exception) {
        showToast(e.message ?: "Status update failed")
      }
    }
  }

  fun openCreateShipment() {
    _ui.update {
      it.copy(
        showCreateSheet = true,
        editingShipment = null,
        shipmentFormFieldErrors = emptyMap(),
        shipmentFormErrorText = null,
      )
    }
  }

  fun openEditShipment(shipment: ShipmentDetail) {
    _ui.update {
      it.copy(
        showCreateSheet = true,
        editingShipment = shipment,
        shipmentFormFieldErrors = emptyMap(),
        shipmentFormErrorText = null,
      )
    }
  }

  fun closeCreateShipment() {
    _ui.update {
      it.copy(
        showCreateSheet = false,
        editingShipment = null,
        shipmentFormFieldErrors = emptyMap(),
        shipmentFormErrorText = null,
      )
    }
  }

  fun clearShipmentFieldError(fieldKey: String) {
    _ui.update { state ->
      if (state.shipmentFormFieldErrors.isEmpty() && state.shipmentFormErrorText == null) {
        state
      } else {
        state.copy(
          shipmentFormFieldErrors = state.shipmentFormFieldErrors - fieldKey,
          shipmentFormErrorText = if ((state.shipmentFormFieldErrors - fieldKey).isEmpty()) null else state.shipmentFormErrorText,
        )
      }
    }
  }

  fun saveShipment(editingId: Int?, draft: CreateShipmentDraft) {
    _ui.update { it.copy(shipmentFormFieldErrors = emptyMap(), shipmentFormErrorText = null) }
    viewModelScope.launch {
      try {
        val saved = if (editingId != null) {
          api.updateShipment(editingId, draft)
        } else {
          api.createShipment(draft)
        }
        _ui.update { state ->
          val verb = when {
            draft.bookingAction == "save_and_book" -> "Saved & Booked"
            editingId != null -> "Updated"
            else -> "Saved"
          }
          state.copy(
            showCreateSheet = false,
            editingShipment = null,
            shipmentFormFieldErrors = emptyMap(),
            shipmentFormErrorText = null,
            selectedShipment = if (editingId == null || state.selectedShipment?.id == saved.id) saved else state.selectedShipment,
            scannedShipment = if (state.scannedShipment?.id == saved.id) saved else state.scannedShipment,
            toastMessage = "$verb ${saved.awb} (${saved.totalBoxes} boxes · ${saved.totalWeight} kg)",
          )
        }
        refreshWorkspaceData(silent = true)
      } catch (e: ApiException) {
        val firstSpecific = e.fieldErrors.values.firstOrNull() ?: e.message ?: "Could not save shipment"
        _ui.update {
          it.copy(
            shipmentFormFieldErrors = e.fieldErrors,
            shipmentFormErrorText = firstSpecific,
            toastMessage = firstSpecific,
          )
        }
      } catch (e: Exception) {
        showToast(e.message ?: "Could not save shipment")
      }
    }
  }

  fun uploadReceiptFromUri(shipmentId: Int, uri: Uri, context: Context) {
    viewModelScope.launch {
      try {
        val (bytes, mime, name) = withContext(Dispatchers.IO) {
          val resolver = context.contentResolver
          val detectedMime = resolver.getType(uri) ?: "image/jpeg"
          val ext = when {
            detectedMime.contains("png") -> "png"
            detectedMime.contains("webp") -> "webp"
            detectedMime.contains("pdf") -> "pdf"
            else -> "jpg"
          }
          val out = ByteArrayOutputStream()
          resolver.openInputStream(uri)?.use { input ->
            input.copyTo(out)
          } ?: throw IllegalStateException("Cannot read selected file")
          Triple(out.toByteArray(), detectedMime, "pod_${System.currentTimeMillis()}.$ext")
        }
        if (bytes.size > 5 * 1024 * 1024) {
          showToast("Receipt file exceeds 5 MB limit.")
          return@launch
        }
        val updated = api.uploadReceipt(shipmentId, name, mime, bytes)
        _ui.update { state ->
          state.copy(
            selectedShipment = if (state.selectedShipment?.id == shipmentId) updated else state.selectedShipment,
            scannedShipment = if (state.scannedShipment?.id == shipmentId) updated else state.scannedShipment,
            toastMessage = "Receipt uploaded for ${updated.awb}",
          )
        }
        refreshWorkspaceData(silent = true)
      } catch (e: Exception) {
        showToast(e.message ?: "Receipt upload failed")
      }
    }
  }

  fun closePdfPreview() {
    _ui.update { it.copy(previewPdfArtifact = null) }
  }

  fun exportSingleInvoicePdf(
    invoiceIndex: Int,
    invoice: InvoiceEntry,
    shipmentCtx: JSONObject,
  ) {
    if (_ui.value.isGeneratingPdf) return
    viewModelScope.launch {
      _ui.update { it.copy(isGeneratingPdf = true) }
      try {
        val (pdfBytes, fileName) = api.downloadInvoicePdf(invoiceIndex, invoice, shipmentCtx)
        val awb = shipmentCtx.optString("awb").ifBlank { "Draft" }
        val artifact = withContext(Dispatchers.IO) {
          FalconPdfExporter.saveExternalPdf(getApplication(), awb, fileName, pdfBytes)
        }
        _ui.update {
          it.copy(
            isGeneratingPdf = false,
            previewPdfArtifact = artifact,
            toastMessage = if (artifact.savedToDownloads) "Saved ${artifact.fileName} to Downloads" else "Generated ${artifact.fileName}",
          )
        }
      } catch (e: Exception) {
        _ui.update { it.copy(isGeneratingPdf = false) }
        showToast(e.message ?: "Could not download invoice PDF")
      }
    }
  }

  fun exportAllInvoicesZip(
    invoices: List<InvoiceEntry>,
    shipmentCtx: JSONObject,
  ) {
    if (_ui.value.isGeneratingPdf) return
    viewModelScope.launch {
      _ui.update { it.copy(isGeneratingPdf = true) }
      try {
        val (zipBytes, fileName) = api.downloadAllInvoicesZip(invoices, shipmentCtx)
        val saved = withContext(Dispatchers.IO) {
          FalconPdfExporter.saveAndShareZip(getApplication(), fileName, zipBytes)
        }
        _ui.update {
          it.copy(
            isGeneratingPdf = false,
            toastMessage = if (saved) "Saved $fileName to Downloads" else "Packaged $fileName",
          )
        }
      } catch (e: Exception) {
        _ui.update { it.copy(isGeneratingPdf = false) }
        showToast(e.message ?: "Could not package invoices ZIP")
      }
    }
  }

  fun exportShipmentDocument(shipment: ShipmentDetail, kind: DocumentKind) {
    if (_ui.value.isGeneratingPdf) return
    viewModelScope.launch {
      _ui.update { it.copy(isGeneratingPdf = true) }
      try {
        val latestSettings = runCatching { api.getSettings() }.getOrNull() ?: _ui.value.settings
        val artifact = withContext(Dispatchers.IO) {
          FalconPdfExporter.exportPdf(getApplication(), shipment, latestSettings, kind)
        }
        val msg = if (artifact.savedToDownloads) {
          "Saved ${artifact.fileName} to Downloads"
        } else {
          "Generated ${artifact.fileName}"
        }
        _ui.update {
          it.copy(
            settings = latestSettings,
            isGeneratingPdf = false,
            previewPdfArtifact = artifact,
            toastMessage = msg,
          )
        }
      } catch (e: Exception) {
        _ui.update { it.copy(isGeneratingPdf = false) }
        showToast(e.message ?: "Could not generate PDF")
      }
    }
  }

  fun lookupPublicTrack(awb: String) {
    val clean = awb.trim().uppercase()
    if (clean.isBlank()) {
      _ui.update { it.copy(publicTrackError = "Enter an AWB number to track.") }
      return
    }
    viewModelScope.launch {
      _ui.update { it.copy(isPublicTracking = true, publicTrackError = null) }
      try {
        val res = api.publicTrack(clean)
        _ui.update { it.copy(isPublicTracking = false, publicTrackResult = res, publicTrackError = null) }
      } catch (e: Exception) {
        _ui.update { it.copy(isPublicTracking = false, publicTrackResult = null, publicTrackError = e.message ?: "Not found") }
      }
    }
  }

  override fun onCleared() {
    super.onCleared()
    syncLoopJob?.cancel()
  }
}
