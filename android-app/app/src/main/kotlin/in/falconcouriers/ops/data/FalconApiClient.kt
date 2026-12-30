package `in`.falconcouriers.ops.data

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.ByteArrayOutputStream
import java.io.DataOutputStream
import java.io.InputStreamReader
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.util.UUID

class ApiException(
  message: String,
  val statusCode: Int = 0,
  val fieldErrors: Map<String, String> = emptyMap(),
) : Exception(message)

class FalconApiClient(context: Context) {
  private val prefs = context.getSharedPreferences("falcon_ops_prefs", Context.MODE_PRIVATE)
  private val cookies = mutableMapOf<String, String>()
  private var csrfToken: String = ""

  companion object {
    const val BASE_URL = "https://falconlogistics-winj.vercel.app"
    private const val KEY_SERVER_URL = "server_url"
    private const val KEY_COOKIE_HEADER = "cookie_header"
    private const val KEY_CSRF = "csrf_token"
  }

  init {
    val previousUrl = prefs.getString(KEY_SERVER_URL, "") ?: ""
    if (previousUrl != BASE_URL) {
      prefs.edit()
        .putString(KEY_SERVER_URL, BASE_URL)
        .remove(KEY_COOKIE_HEADER)
        .remove(KEY_CSRF)
        .apply()
    } else {
      val savedCookie = prefs.getString(KEY_COOKIE_HEADER, "") ?: ""
      if (savedCookie.isNotBlank()) {
        savedCookie.split(";").forEach { part ->
          val idx = part.indexOf('=')
          if (idx > 0) {
            val k = part.substring(0, idx).trim()
            val v = part.substring(idx + 1).trim()
            if (k.isNotBlank()) cookies[k] = v
          }
        }
      }
      csrfToken = prefs.getString(KEY_CSRF, "") ?: ""
    }
  }

  fun getServerUrl(): String = BASE_URL

  private fun persistAuthCookies() {
    val header = cookies.entries.joinToString("; ") { "${it.key}=${it.value}" }
    prefs.edit()
      .putString(KEY_COOKIE_HEADER, header)
      .putString(KEY_CSRF, csrfToken)
      .apply()
  }

  private fun captureCookies(conn: HttpURLConnection) {
    val headers = conn.headerFields
    val setCookies = headers["Set-Cookie"] ?: headers["set-cookie"] ?: return
    for (raw in setCookies) {
      val kv = raw.substringBefore(";").trim()
      val eq = kv.indexOf('=')
      if (eq > 0) {
        val name = kv.substring(0, eq).trim()
        val value = kv.substring(eq + 1).trim()
        if (value.isEmpty() && raw.contains("Max-Age=0", ignoreCase = true)) {
          cookies.remove(name)
        } else {
          cookies[name] = value
        }
      }
    }
    persistAuthCookies()
  }

  private suspend fun requestJson(
    path: String,
    method: String = "GET",
    body: JSONObject? = null,
  ): JSONObject = withContext(Dispatchers.IO) {
    val url = URL("${getServerUrl()}$path")
    val conn = (url.openConnection() as HttpURLConnection).apply {
      requestMethod = method
      connectTimeout = 10_000
      readTimeout = 15_000
      instanceFollowRedirects = false
      setRequestProperty("Accept", "application/json")
      if (cookies.isNotEmpty()) {
        setRequestProperty("Cookie", cookies.entries.joinToString("; ") { "${it.key}=${it.value}" })
      }
      if (method in listOf("POST", "PUT", "PATCH", "DELETE")) {
        if (csrfToken.isNotBlank()) {
          setRequestProperty("X-CSRF-Token", csrfToken)
        }
        if (body != null) {
          doOutput = true
          setRequestProperty("Content-Type", "application/json; charset=utf-8")
        }
      }
    }

    try {
      if (body != null && conn.doOutput) {
        conn.outputStream.use { os ->
          os.write(body.toString().toByteArray(Charsets.UTF_8))
        }
      }

      val status = conn.responseCode
      captureCookies(conn)
      val stream = if (status in 200..299) conn.inputStream else (conn.errorStream ?: conn.inputStream)
      val raw = stream?.let { BufferedReader(InputStreamReader(it, Charsets.UTF_8)).readText() }.orEmpty()
      val json = if (raw.isNotBlank() && raw.trimStart().startsWith("{")) JSONObject(raw) else JSONObject()

      json.optString("csrf_token").takeIf { it.isNotBlank() }?.let {
        csrfToken = it
        persistAuthCookies()
      }

      if (status !in 200..299) {
        val errMsg = json.optString("error").ifBlank { "Server returned HTTP $status" }
        val fieldsObj = json.optJSONObject("fields")
        val fieldMap = buildMap<String, String> {
          if (fieldsObj != null) {
            fieldsObj.keys().forEach { k ->
              val v = fieldsObj.optString(k)
              if (v.isNotBlank()) put(k, v)
            }
          }
        }
        throw ApiException(errMsg, status, fieldMap)
      }
      json
    } finally {
      conn.disconnect()
    }
  }

  private suspend fun uploadMultipart(
    path: String,
    fieldName: String,
    filename: String,
    mimeType: String,
    bytes: ByteArray,
  ): JSONObject = withContext(Dispatchers.IO) {
    val boundary = "----FalconBoundary${UUID.randomUUID().toString().replace("-", "")}"
    val url = URL("${getServerUrl()}$path")
    val conn = (url.openConnection() as HttpURLConnection).apply {
      requestMethod = "POST"
      connectTimeout = 15_000
      readTimeout = 30_000
      doOutput = true
      setRequestProperty("Accept", "application/json")
      setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")
      if (cookies.isNotEmpty()) {
        setRequestProperty("Cookie", cookies.entries.joinToString("; ") { "${it.key}=${it.value}" })
      }
      if (csrfToken.isNotBlank()) {
        setRequestProperty("X-CSRF-Token", csrfToken)
      }
    }

    try {
      DataOutputStream(conn.outputStream).use { dos ->
        dos.writeBytes("--$boundary\r\n")
        dos.writeBytes("Content-Disposition: form-data; name=\"$fieldName\"; filename=\"$filename\"\r\n")
        dos.writeBytes("Content-Type: $mimeType\r\n\r\n")
        dos.write(bytes)
        dos.writeBytes("\r\n--$boundary--\r\n")
        dos.flush()
      }

      val status = conn.responseCode
      captureCookies(conn)
      val stream = if (status in 200..299) conn.inputStream else (conn.errorStream ?: conn.inputStream)
      val raw = stream?.let { BufferedReader(InputStreamReader(it, Charsets.UTF_8)).readText() }.orEmpty()
      val json = if (raw.isNotBlank() && raw.trimStart().startsWith("{")) JSONObject(raw) else JSONObject()
      if (status !in 200..299) {
        throw ApiException(json.optString("error").ifBlank { "Upload failed (HTTP $status)" }, status)
      }
      json
    } finally {
      conn.disconnect()
    }
  }

  suspend fun healthCheck(): Boolean {
    val res = requestJson("/api/health")
    return res.optString("status") == "ok"
  }

  suspend fun getSession(): UserSession? {
    val res = requestJson("/api/auth/session")
    if (!res.optBoolean("authenticated", false)) return null
    val u = res.optJSONObject("user") ?: return null
    return UserSession(
      id = u.optInt("id"),
      name = u.optString("name"),
      email = u.optString("email"),
      branch = u.optString("branch", "Pune"),
      role = u.optString("role", "operator"),
    )
  }

  suspend fun login(email: String, password: String): UserSession {
    // Ensure a session cookie + CSRF exists before posting login if required
    if (csrfToken.isBlank()) {
      runCatching { requestJson("/api/auth/session") }
    }
    val res = requestJson(
      "/api/auth/login",
      method = "POST",
      body = JSONObject().put("email", email.trim()).put("password", password),
    )
    val u = res.getJSONObject("user")
    return UserSession(
      id = u.optInt("id"),
      name = u.optString("name"),
      email = u.optString("email"),
      branch = u.optString("branch", "Pune"),
      role = u.optString("role", "operator"),
    )
  }

  suspend fun logout() {
    runCatching { requestJson("/api/auth/logout", method = "POST", body = JSONObject()) }
    cookies.clear()
    csrfToken = ""
    persistAuthCookies()
  }

  suspend fun getOptions(): AppOptions {
    val res = requestJson("/api/options")
    fun arr(key: String, fallback: List<String>): List<String> {
      val a = res.optJSONArray(key) ?: return fallback
      return buildList {
        for (i in 0 until a.length()) {
          val v = a.optString(i)
          if (v.isNotBlank()) add(v)
        }
      }.ifEmpty { fallback }
    }
    val def = AppOptions()
    return AppOptions(
      bookingTypes = arr("booking_types", def.bookingTypes),
      shipmentTypes = arr("shipment_types", def.shipmentTypes),
      shipmentModes = arr("shipment_modes", def.shipmentModes),
      contentTypes = arr("content_types", def.contentTypes),
      serviceTypes = arr("service_types", def.serviceTypes),
      riskCoverTypes = arr("risk_cover_types", def.riskCoverTypes),
      statuses = arr("statuses", def.statuses),
      couriers = arr("couriers", def.couriers),
      vehicleTypes = arr("vehicle_types", def.vehicleTypes),
    )
  }

  suspend fun getSettings(): WorkspaceSettings {
    val res = requestJson("/api/settings")
    val s = res.optJSONObject("settings") ?: return WorkspaceSettings()
    val rawAddr = s.optString("support_address").trim()
    val resolvedAddr = if (rawAddr.isBlank() || rawAddr.contains("422/2217") || rawAddr.contains("tukaram", ignoreCase = true) || rawAddr.contains("kashish", ignoreCase = true)) {
      "Shop No 8, Wadhvani Plaza, Pimpri, Pune - 411018"
    } else {
      rawAddr
    }
    return WorkspaceSettings(
      workspaceName = s.optString("workspace_name").ifBlank { "Falcon Logistics" },
      supportEmail = s.optString("support_email").ifBlank { "contact@falconlogistic.in" },
      supportPhone = s.optString("support_phone").ifBlank { "+91 9028 63 7494" },
      supportAddress = resolvedAddr,
      awbPrintCopies = s.optInt("awb_print_copies", 3).coerceIn(3, 4),
    )
  }

  suspend fun getDashboard(): DashboardMetrics {
    val res = requestJson("/api/dashboard")
    val countsObj = res.optJSONObject("status_counts") ?: JSONObject()
    val counts = buildMap {
      val keys = countsObj.keys()
      while (keys.hasNext()) {
        val k = keys.next()
        put(k, countsObj.optInt(k, 0))
      }
    }
    val recentArr = res.optJSONArray("recent_shipments") ?: JSONArray()
    val recent = buildList {
      for (i in 0 until recentArr.length()) {
        val r = recentArr.getJSONObject(i)
        add(
          ShipmentSummary(
            id = r.optInt("id"),
            awb = r.optString("awb"),
            receiverName = r.optString("receiver_name"),
            route = r.optString("route"),
            courierCompany = r.optString("courier_company"),
            bookingDate = r.optString("booking_date"),
            status = r.optString("status"),
            rate = null,
          )
        )
      }
    }
    return DashboardMetrics(
      totalShipments = res.optInt("total_shipments"),
      inMotion = res.optInt("in_motion"),
      delivered = res.optInt("delivered"),
      monthRevenue = res.optDouble("month_revenue", 0.0),
      openCod = res.optDouble("open_cod", 0.0),
      totalWeightKg = res.optDouble("total_weight_kg", 0.0),
      statusCounts = counts,
      recentShipments = recent,
    )
  }

  suspend fun listShipments(query: String = "", status: String = "", archived: Boolean = false): List<ShipmentSummary> {
    val params = buildList {
      add("archived=${if (archived) "1" else "0"}")
      if (query.isNotBlank()) add("q=${URLEncoder.encode(query.trim(), "UTF-8")}")
      if (status.isNotBlank()) add("status=${URLEncoder.encode(status.trim(), "UTF-8")}")
    }.joinToString("&")
    val res = requestJson("/api/shipments?$params")
    val arr = res.optJSONArray("shipments") ?: JSONArray()
    return buildList {
      for (i in 0 until arr.length()) {
        val s = arr.getJSONObject(i)
        val origin = s.optString("consignor_city").ifBlank { s.optString("consignor_pincode") }
        val dest = s.optString("receiver_city").ifBlank { s.optString("receiver_pincode") }
        add(
          ShipmentSummary(
            id = s.optInt("id"),
            awb = s.optString("awb"),
            receiverName = s.optString("receiver_name"),
            route = "$origin → $dest",
            courierCompany = s.optString("courier_company"),
            bookingDate = s.optString("booking_date"),
            status = s.optString("status"),
            rate = if (s.isNull("rate")) null else s.optDouble("rate"),
            vehicleNumber = s.optString("vehicle_number"),
            vehicleType = s.optString("vehicle_type"),
            archivedAt = if (s.isNull("archived_at")) null else s.optString("archived_at").takeIf { it.isNotBlank() },
          )
        )
      }
    }
  }

  suspend fun getShipment(id: Int): ShipmentDetail = parseShipmentDetail(requestJson("/api/shipments/$id"))

  suspend fun getShipmentByAwb(awb: String): ShipmentDetail {
    var cleaned = awb.replace(Regex("[\\u0000-\\u001F\\u007F]"), "").trim()
    if (cleaned.contains("awb=", ignoreCase = true) || cleaned.startsWith("http", ignoreCase = true)) {
      val m = Regex("""[?&]awb=([^&#]+)""", RegexOption.IGNORE_CASE).find(cleaned)
      cleaned = m?.groupValues?.getOrNull(1) ?: cleaned.substringAfterLast('/').substringBefore('?')
    }
    val clean = URLEncoder.encode(cleaned.trim().uppercase(), "UTF-8")
    return parseShipmentDetail(requestJson("/api/shipments/by-awb/$clean"))
  }

  suspend fun updateShipmentStatus(id: Int, status: String, location: String, note: String): ShipmentDetail {
    val body = JSONObject()
      .put("status", status)
      .put("location", location.trim())
      .put("note", note.trim())
    return parseShipmentDetail(requestJson("/api/shipments/$id/status", method = "POST", body = body))
  }

  private fun draftToJson(draft: CreateShipmentDraft): JSONObject = JSONObject().apply {
    put("awb", draft.awb.trim())
    put("tracking_number", draft.trackingNumber.trim())
    put("customer_reference", draft.customerReference.trim())
    put("booking_action", draft.bookingAction)
    put("booking_date", draft.bookingDate)
    put("booking_type", draft.bookingType)
    put("shipment_type", draft.shipmentType)
    put("courier_company", draft.courierCompany)
    put("shipment_mode", draft.shipmentMode)
    put("content_type", draft.contentType)
    put("service_type", draft.serviceType)
    put("vehicle_number", draft.vehicleNumber.trim())
    put("vehicle_type", draft.vehicleType.trim())
    put("status", draft.status)
    put("delivery_date", draft.deliveryDate.trim())
    put("branch", draft.branch)
    put("consignor_name", draft.consignorName.trim())
    put("consignor_phone", draft.consignorPhone.trim())
    put("consignor_city", draft.consignorCity.trim())
    put("consignor_state", draft.consignorState.trim())
    put("consignor_pincode", draft.consignorPincode.trim())
    put("consignor_address", draft.consignorAddress.trim())
    put("receiver_name", draft.receiverName.trim())
    put("receiver_phone", draft.receiverPhone.trim())
    put("receiver_city", draft.receiverCity.trim())
    put("receiver_state", draft.receiverState.trim())
    put("receiver_pincode", draft.receiverPincode.trim())
    put("receiver_address", draft.receiverAddress.trim())
    put("product_name", draft.productName.trim())
    put("pieces", draft.pieces)
    put("actual_weight", draft.actualWeight)
    val boxesArr = JSONArray()
    draft.boxDimensions.forEach { b ->
      if (b.length != null || b.width != null || b.height != null) {
        boxesArr.put(
          JSONObject().apply {
            if (b.length != null) put("length", b.length)
            if (b.width != null) put("width", b.width)
            if (b.height != null) put("height", b.height)
          }
        )
      }
    }
    put("box_dimensions", boxesArr)
    draft.boxDimensions.firstOrNull()?.let { first ->
      if (first.length != null) put("length", first.length)
      if (first.width != null) put("width", first.width)
      if (first.height != null) put("height", first.height)
    }
    put("risk_cover_type", draft.riskCoverType)
    if (draft.invoiceVal != null) put("invoice_val", draft.invoiceVal) else put("invoice_val", "")
    put("other_charges", draft.otherCharges)
    put("is_fuel_charge_applied", draft.isFuelChargeApplied)
    put("invoice_no", draft.invoiceNo.trim())
    put("eway_bill_no", draft.ewayBillNo.trim())
    if (draft.rate != null) put("rate", draft.rate) else put("rate", "")
    put("is_cod", draft.isCod)
    put("cod_amount", if (draft.isCod) draft.codAmount else 0.0)
    put("internal_note", draft.internalNote.trim())
    if (draft.invoices.isNotEmpty()) {
      val invArr = JSONArray()
      draft.invoices.forEach { inv ->
        val ewbArr = JSONArray()
        inv.ewayBills.filter { it.isNotBlank() }.forEach { ewbArr.put(it.trim()) }
        invArr.put(
          JSONObject()
            .put("invoice_number", inv.invoiceNumber.trim())
            .put("invoice_amount", inv.invoiceAmount)
            .put("eway_bills", ewbArr)
        )
      }
      put("invoices", invArr)
    }
    if (draft.parcels.isNotEmpty()) {
      val parcelArr = JSONArray()
      draft.parcels.forEach { p ->
        parcelArr.put(
          JSONObject()
            .put("length", p.length)
            .put("width", p.width)
            .put("height", p.height)
            .put("weight_per_box", p.weightPerBox)
            .put("box_count", p.boxCount)
        )
      }
      put("parcels", parcelArr)
    }
  }

  private suspend fun requestBinary(
    path: String,
    method: String = "GET",
    body: JSONObject? = null,
  ): Pair<ByteArray, String?> = withContext(Dispatchers.IO) {
    val url = URL("${getServerUrl()}$path")
    val conn = (url.openConnection() as HttpURLConnection).apply {
      requestMethod = method
      connectTimeout = 15_000
      readTimeout = 30_000
      instanceFollowRedirects = false
      if (cookies.isNotEmpty()) {
        setRequestProperty("Cookie", cookies.entries.joinToString("; ") { "${it.key}=${it.value}" })
      }
      if (method in listOf("POST", "PUT", "PATCH", "DELETE")) {
        if (csrfToken.isNotBlank()) setRequestProperty("X-CSRF-Token", csrfToken)
        if (body != null) {
          doOutput = true
          setRequestProperty("Content-Type", "application/json; charset=utf-8")
        }
      }
    }
    try {
      if (body != null && conn.doOutput) {
        conn.outputStream.use { os -> os.write(body.toString().toByteArray(Charsets.UTF_8)) }
      }
      val status = conn.responseCode
      captureCookies(conn)
      val stream = if (status in 200..299) conn.inputStream else (conn.errorStream ?: conn.inputStream)
      val bytes = stream?.use { it.readBytes() } ?: ByteArray(0)
      if (status !in 200..299) {
        val raw = bytes.toString(Charsets.UTF_8)
        val msg = runCatching { JSONObject(raw).optString("error") }.getOrNull().orEmpty()
          .ifBlank { "Server returned HTTP $status" }
        throw ApiException(msg, status)
      }
      val disp = conn.getHeaderField("Content-Disposition")
      val fname = disp?.let { Regex("""filename="?([^";]+)"?""", RegexOption.IGNORE_CASE).find(it)?.groupValues?.getOrNull(1) }
      bytes to fname
    } finally {
      conn.disconnect()
    }
  }

  suspend fun downloadInvoicePdf(
    invoiceIndex: Int,
    invoice: InvoiceEntry,
    shipmentCtx: JSONObject,
  ): Pair<ByteArray, String> {
    val invObj = JSONObject()
      .put("invoice_number", invoice.invoiceNumber.trim())
      .put("invoice_amount", invoice.invoiceAmount)
      .put("eway_bills", JSONArray(invoice.ewayBills.filter { it.isNotBlank() }))
    val payload = JSONObject()
      .put("invoice_index", invoiceIndex)
      .put("invoice", invObj)
      .put("shipment", shipmentCtx)
    val (bytes, name) = requestBinary("/api/invoices/pdf", method = "POST", body = payload)
    val fallback = "Falcon_Invoice_${invoice.invoiceNumber.ifBlank { invoiceIndex.toString() }}.pdf"
    return bytes to (name ?: fallback)
  }

  suspend fun downloadAllInvoicesZip(
    invoices: List<InvoiceEntry>,
    shipmentCtx: JSONObject,
  ): Pair<ByteArray, String> {
    val invArr = JSONArray()
    invoices.forEach { inv ->
      invArr.put(
        JSONObject()
          .put("invoice_number", inv.invoiceNumber.trim())
          .put("invoice_amount", inv.invoiceAmount)
          .put("eway_bills", JSONArray(inv.ewayBills.filter { it.isNotBlank() }))
      )
    }
    val payload = JSONObject()
      .put("invoices", invArr)
      .put("shipment", shipmentCtx)
    val (bytes, name) = requestBinary("/api/invoices/zip", method = "POST", body = payload)
    val awbClean = shipmentCtx.optString("awb").ifBlank { "Shipment" }
    return bytes to (name ?: "Falcon_Invoices_$awbClean.zip")
  }

  suspend fun createShipment(draft: CreateShipmentDraft): ShipmentDetail {
    return parseShipmentDetail(requestJson("/api/shipments", method = "POST", body = draftToJson(draft)))
  }

  suspend fun updateShipment(id: Int, draft: CreateShipmentDraft): ShipmentDetail {
    return parseShipmentDetail(requestJson("/api/shipments/$id", method = "PUT", body = draftToJson(draft)))
  }

  suspend fun uploadReceipt(id: Int, filename: String, mimeType: String, bytes: ByteArray): ShipmentDetail {
    val res = uploadMultipart("/api/shipments/$id/receipt", "receipt", filename, mimeType, bytes)
    val s = res.optJSONObject("shipment")
    return if (s != null) parseShipmentDetail(s) else getShipment(id)
  }

  suspend fun archiveShipment(id: Int) {
    requestJson("/api/shipments/$id/archive", method = "POST", body = JSONObject())
  }

  suspend fun restoreShipment(id: Int) {
    requestJson("/api/shipments/$id/restore", method = "POST", body = JSONObject())
  }

  suspend fun deleteShipmentPermanently(id: Int) {
    requestJson("/api/shipments/$id", method = "DELETE")
  }

  suspend fun publicTrack(awb: String): PublicTrackingResult {
    val clean = URLEncoder.encode(awb.trim().uppercase(), "UTF-8")
    val res = requestJson("/api/public/track/$clean")
    return PublicTrackingResult(
      awb = res.optString("awb"),
      status = res.optString("status"),
      origin = res.optString("origin"),
      destination = res.optString("destination"),
      courierCompany = res.optString("courier_company"),
      shipmentMode = res.optString("shipment_mode"),
      bookingDate = res.optString("booking_date"),
      hasReceipt = res.optBoolean("has_receipt", false),
      events = parseEvents(res.optJSONArray("events")),
    )
  }

  private fun parseEvents(arr: JSONArray?): List<StatusEvent> {
    if (arr == null) return emptyList()
    return buildList {
      for (i in 0 until arr.length()) {
        val e = arr.getJSONObject(i)
        add(
          StatusEvent(
            id = e.optInt("id"),
            status = e.optString("status"),
            location = e.optString("location"),
            note = e.optString("note"),
            eventAt = e.optString("event_at"),
          )
        )
      }
    }
  }

  private fun parseBoxDimensions(arr: JSONArray?): List<BoxDimension> {
    if (arr == null) return emptyList()
    return buildList {
      for (i in 0 until arr.length()) {
        val b = arr.optJSONObject(i) ?: continue
        add(
          BoxDimension(
            length = if (b.isNull("length")) null else b.optDouble("length"),
            width = if (b.isNull("width")) null else b.optDouble("width"),
            height = if (b.isNull("height")) null else b.optDouble("height"),
          )
        )
      }
    }
  }

  private fun parseInvoices(arr: JSONArray?): List<InvoiceEntry> {
    if (arr == null) return emptyList()
    return buildList {
      for (i in 0 until arr.length()) {
        val inv = arr.optJSONObject(i) ?: continue
        val ewbArr = inv.optJSONArray("eway_bills")
        val ewbs = buildList {
          if (ewbArr != null) {
            for (j in 0 until ewbArr.length()) {
              val v = ewbArr.optString(j).trim()
              if (v.isNotBlank()) add(v)
            }
          }
        }
        add(
          InvoiceEntry(
            id = if (inv.isNull("id")) null else inv.optInt("id"),
            position = inv.optInt("position", i + 1),
            invoiceNumber = inv.optString("invoice_number"),
            invoiceAmount = inv.optDouble("invoice_amount", 0.0),
            ewayBills = ewbs,
          )
        )
      }
    }
  }

  private fun parseParcels(arr: JSONArray?): List<ParcelEntry> {
    if (arr == null) return emptyList()
    return buildList {
      for (i in 0 until arr.length()) {
        val p = arr.optJSONObject(i) ?: continue
        add(
          ParcelEntry(
            id = if (p.isNull("id")) null else p.optInt("id"),
            position = p.optInt("position", i + 1),
            length = p.optDouble("length", 0.0),
            width = p.optDouble("width", 0.0),
            height = p.optDouble("height", 0.0),
            weightPerBox = p.optDouble("weight_per_box", 0.0),
            boxCount = p.optInt("box_count", 1),
            totalWeight = p.optDouble("total_weight", 0.0),
          )
        )
      }
    }
  }

  private fun parseShipmentDetail(s: JSONObject): ShipmentDetail {
    val parsedParcels = parseParcels(s.optJSONArray("parcels"))
    val parsedInvoices = parseInvoices(s.optJSONArray("invoices"))
    val pcs = s.optInt("pieces", 1)
    val wt = s.optDouble("actual_weight", 0.5)
    val invVal = if (s.isNull("invoice_val")) null else s.optDouble("invoice_val")
    return ShipmentDetail(
      id = s.optInt("id"),
      awb = s.optString("awb"),
      trackingNumber = s.optString("tracking_number"),
      customerReference = s.optString("customer_reference"),
      bookingDate = s.optString("booking_date"),
      bookingType = s.optString("booking_type"),
      shipmentType = s.optString("shipment_type"),
      courierCompany = s.optString("courier_company"),
      shipmentMode = s.optString("shipment_mode"),
      contentType = s.optString("content_type"),
      serviceType = s.optString("service_type"),
      vehicleNumber = s.optString("vehicle_number"),
      vehicleType = s.optString("vehicle_type"),
      status = s.optString("status"),
      deliveryDate = s.optString("delivery_date"),
      branch = s.optString("branch"),
      consignorName = s.optString("consignor_name"),
      consignorPhone = s.optString("consignor_phone"),
      consignorCity = s.optString("consignor_city"),
      consignorState = s.optString("consignor_state"),
      consignorPincode = s.optString("consignor_pincode"),
      consignorAddress = s.optString("consignor_address"),
      receiverName = s.optString("receiver_name"),
      receiverPhone = s.optString("receiver_phone"),
      receiverCity = s.optString("receiver_city"),
      receiverState = s.optString("receiver_state"),
      receiverPincode = s.optString("receiver_pincode"),
      receiverAddress = s.optString("receiver_address"),
      productName = s.optString("product_name"),
      pieces = s.optInt("pieces", 1),
      actualWeight = s.optDouble("actual_weight", 0.5),
      length = if (s.isNull("length")) null else s.optDouble("length"),
      width = if (s.isNull("width")) null else s.optDouble("width"),
      height = if (s.isNull("height")) null else s.optDouble("height"),
      boxDimensions = parseBoxDimensions(s.optJSONArray("box_dimensions")),
      parcels = parsedParcels,
      invoices = parsedInvoices,
      totalBoxes = s.optInt("total_boxes", pcs),
      totalWeight = s.optDouble("total_weight", wt),
      totalInvoiceAmount = s.optDouble("total_invoice_amount", invVal ?: 0.0),
      riskCoverType = s.optString("risk_cover_type", "Company"),
      invoiceVal = if (s.isNull("invoice_val")) null else s.optDouble("invoice_val"),
      otherCharges = s.optDouble("other_charges", 0.0),
      isFuelChargeApplied = s.optBoolean("is_fuel_charge_applied", false),
      invoiceNo = s.optString("invoice_no"),
      ewayBillNo = s.optString("eway_bill_no"),
      rate = if (s.isNull("rate")) null else s.optDouble("rate"),
      isCod = s.optBoolean("is_cod", false),
      codAmount = s.optDouble("cod_amount", 0.0),
      internalNote = s.optString("internal_note"),
      hasReceipt = s.optBoolean("has_receipt", false),
      receiptOriginalName = if (s.isNull("receipt_original_name")) null else s.optString("receipt_original_name"),
      receiptUrl = if (s.isNull("receipt_url")) null else s.optString("receipt_url"),
      archivedAt = if (s.isNull("archived_at")) null else s.optString("archived_at").takeIf { it.isNotBlank() },
      events = parseEvents(s.optJSONArray("events")),
    )
  }
}
