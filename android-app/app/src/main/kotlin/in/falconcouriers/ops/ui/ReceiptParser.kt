package `in`.falconcouriers.ops.ui

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.net.Uri
import android.os.Build
import com.google.android.gms.tasks.Task
import com.google.mlkit.vision.barcode.BarcodeScannerOptions
import com.google.mlkit.vision.barcode.BarcodeScanning
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.latin.TextRecognizerOptions
import java.text.SimpleDateFormat
import java.util.Locale
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import kotlinx.coroutines.suspendCancellableCoroutine

data class ParsedInvoiceDraft(
  val invoiceNumber: String,
  val invoiceAmount: Double,
  val ewayBills: List<String>,
)

data class ParsedParcelDraft(
  val length: Double,
  val width: Double,
  val height: Double,
  val weightPerBox: Double,
  val boxCount: Int,
)

data class ParsedReceiptResult(
  val awb: String = "",
  val trackingNumber: String = "",
  val bookingDate: String = "",
  val bookingType: String = "",
  val courierCompany: String = "",
  val shipmentMode: String = "",
  val serviceType: String = "",
  val contentType: String = "",
  val vehicleNumber: String = "",
  val vehicleType: String = "",
  val branch: String = "",
  val consignorName: String = "",
  val consignorPhone: String = "",
  val consignorCity: String = "",
  val consignorPincode: String = "",
  val consignorAddress: String = "",
  val receiverName: String = "",
  val receiverPhone: String = "",
  val receiverCity: String = "",
  val receiverPincode: String = "",
  val receiverAddress: String = "",
  val rate: Double? = null,
  val productName: String = "",
  val isCod: Boolean? = null,
  val codAmount: Double? = null,
  val invoices: List<ParsedInvoiceDraft> = emptyList(),
  val parcels: List<ParsedParcelDraft> = emptyList(),
  val filledCount: Int = 0,
)

data class ParsedAddressResult(
  val name: String = "",
  val phone: String = "",
  val city: String = "",
  val pincode: String = "",
  val state: String = "",
  val address: String = "",
  val filledCount: Int = 0,
)

object ReceiptParser {
  private val INDIAN_STATES = listOf(
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Delhi", "Goa",
    "Gujarat", "Haryana", "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka",
    "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland",
    "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "TamilNadu", "Telangana",
    "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal", "Chandigarh", "Puducherry",
  )

  private val PIN_RE = Regex("""\b([1-9]\d{5})\b""")
  private val PHONE_RE = Regex("""(?:\+?91[-\s]?)?\b([6-9]\d{9})\b""")
  private val VEH_RE = Regex("""\b([A-Z]{2})[\s-]?([0-9O]{1,2})[\s-]?([A-Z]{0,3})[\s-]?([0-9O]{3,4})\b""")
  private val DIM_RE = Regex("""(\d+(?:\.\d+)?)\s*[xX×*]\s*(\d+(?:\.\d+)?)\s*[xX×*]\s*(\d+(?:\.\d+)?)\s*(?:cm|CM)?""")

  private val COURIERS = listOf("Falcon", "Blue Dart", "DTDC", "Delhivery", "FedEx", "DHL", "Safexpress", "Trackon")
  private val VEHICLE_TYPES = listOf("Pickup", "Tempo", "3-Wheeler", "LCV", "14ft Truck", "17ft Truck", "20ft Container", "32ft Container", "Trailer", "Two-Wheeler")

  private fun cleanStr(raw: String?): String =
    (raw ?: "").replace(Regex("""\s+"""), " ").trim()

  private fun normalizeDate(raw: String): String {
    val s = cleanStr(raw).replace("/", "-")
    val formats = listOf("dd-MM-yyyy", "yyyy-MM-dd", "dd-MM-yy", "MM-dd-yyyy", "MMM d, yyyy", "d MMM yyyy", "MMMM d, yyyy")
    val out = SimpleDateFormat("yyyy-MM-dd", Locale.US)
    for (fmt in formats) {
      try {
        val sdf = SimpleDateFormat(fmt, Locale.US).apply { isLenient = false }
        val dt = sdf.parse(if (fmt.contains("MMM")) cleanStr(raw) else s) ?: continue
        val iso = out.format(dt)
        val yr = iso.take(4).toIntOrNull() ?: 0
        if (yr in 2000..2100) return iso
      } catch (_: Exception) {
      }
    }
    return ""
  }

  private fun cleanVehicle(m: MatchResult): String {
    val st = m.groupValues[1]
    val dist = m.groupValues[2].replace('O', '0')
    val series = m.groupValues[3].replace(Regex("[^A-Z]"), "")
    val num = m.groupValues[4].replace('O', '0')
    val cand = "$st$dist$series$num"
    return if (cand.length in 6..11 && num.any { it.isDigit() }) cand else ""
  }

  private fun extractState(block: String): String {
    val compact = block.lowercase(Locale.US).replace(Regex("[^a-z]"), "")
    for (st in INDIAN_STATES) {
      if (st.lowercase(Locale.US).replace(Regex("[^a-z]"), "") in compact) {
        return if (st.equals("TamilNadu", ignoreCase = true)) "Tamil Nadu" else st
      }
    }
    return ""
  }

  private data class PartyInfo(
    val name: String = "",
    val phone: String = "",
    val pincode: String = "",
    val state: String = "",
    val city: String = "",
    val address: String = "",
  )

  private fun cleanPartyChunk(chunk: String, knownCity: String = ""): PartyInfo {
    val rawLines = chunk.lines().map { cleanStr(it).trim('|', '-', '\\', '/', ' ') }.filter { it.isNotBlank() }
    if (rawLines.isEmpty()) return PartyInfo(city = knownCity)

    val firstRaw = rawLines[0].replace(
      Regex("""^(?:CONSIGNOR|CONSIGNEE|SENDER|SHIPPER|RECEIVER|RECIPIENT|BILL\s*TO|SHIP\s*TO)(?:\s+NAME)?(?:\s*(?:&|AND)\s*ADDRESS)?\s*[:-]*\s*""", RegexOption.IGNORE_CASE),
      "",
    ).trim()
    val restLines = if (firstRaw.isBlank() && rawLines.size > 1) rawLines.drop(2) else rawLines.drop(1)
    val first = if (firstRaw.isBlank() && rawLines.size > 1) rawLines[1] else firstRaw
    val joinedAll = (listOf(first) + restLines).joinToString(" ").trim()
    val joinedRest = if (restLines.isNotEmpty()) restLines.joinToString(" ").trim() else first

    val phone = PHONE_RE.find(joinedAll)?.groupValues?.get(1) ?: ""
    val pincode = PIN_RE.findAll(joinedAll).lastOrNull()?.groupValues?.get(1) ?: ""
    val state = extractState(joinedAll)

    var city = cleanStr(knownCity)
    if (city.isBlank() && state.isNotBlank()) {
      val statePat = state.replace(" ", "").map { Regex.escape(it.toString()) }.joinToString("""\s*""")
      val mCity = Regex("""([A-Za-z][A-Za-z ]{2,22})\s*,?\s*$statePat""", RegexOption.IGNORE_CASE).find(joinedAll)
      val cand = cleanStr(mCity?.groupValues?.get(1)?.split(',')?.lastOrNull())
      if (cand.length >= 3 && !listOf("road", "cross", "street", "plot", "nagar").any { it in cand.lowercase(Locale.US) }) {
        city = cand.split(" ").joinToString(" ") { w -> w.lowercase(Locale.US).replaceFirstChar { it.uppercase() } }
      }
    }
    if (city.isBlank() && pincode.isNotBlank()) {
      val mPinCity = Regex("""([A-Za-z][A-Za-z ]{2,20})\s*,?\s*$pincode""").find(joinedAll)
      val cand = cleanStr(mPinCity?.groupValues?.get(1)?.split(',')?.lastOrNull())
      if (cand.length >= 3 && cand.lowercase(Locale.US) !in setOf("pin", "india", "maharashtra", "tamilnadu")) {
        city = cand.split(" ").joinToString(" ") { w -> w.lowercase(Locale.US).replaceFirstChar { it.uppercase() } }
      }
    }

    val addrClean = joinedRest
      .replace(Regex("""\b(?:Mob|Mobile|Phone|Ph|Tel)\.?\s*[:-]?\s*(?:\+?\d[\d\-\s]{6,15})?""", RegexOption.IGNORE_CASE), "")
      .replace(Regex("""\s*[,·]+\s*$"""), "")
      .trim()

    return PartyInfo(
      name = first.take(100),
      phone = phone,
      pincode = pincode,
      state = state,
      city = city,
      address = addrClean.take(240),
    )
  }

  private fun findSectionSlice(lines: List<String>, starts: List<Regex>, stops: List<Regex>): String {
    val startIdx = lines.indexOfFirst { ln -> starts.any { it.containsMatchIn(ln) } }
    if (startIdx < 0) return ""
    val out = mutableListOf(lines[startIdx])
    val upper = minOf(lines.size, startIdx + 6)
    for (idx in (startIdx + 1) until upper) {
      val ln = lines[idx]
      if (stops.any { it.containsMatchIn(ln) }) break
      out.add(ln)
    }
    return out.joinToString("\n")
  }

  fun parse(rawText: String, barcodeValue: String = "", defaultBranch: String = "Pune"): ParsedReceiptResult {
    val text = rawText
    val lines = text.lines().map { cleanStr(it) }.filter { it.isNotBlank() }

    var awb = ""
    var trackingNumber = ""
    var cleanBc = cleanStr(barcodeValue).uppercase(Locale.US)
    if (cleanBc.isNotBlank()) {
      if ("awb=" in cleanBc.lowercase(Locale.US) || cleanBc.startsWith("HTTP")) {
        val mUrl = Regex("""[?&]AWB=([^&#\s]+)""", RegexOption.IGNORE_CASE).find(cleanBc)
        if (mUrl != null) cleanBc = mUrl.groupValues[1].uppercase(Locale.US)
      }
      awb = cleanBc.take(40)
      trackingNumber = cleanBc.take(40)
    }

    if (awb.isBlank()) {
      val mLr = Regex("""(?:LR\s*(?:NO|NUMBER)|AWB\s*(?:NO|NUMBER)?|DOCKET\s*(?:NO|NUMBER)|CN\s*NO)\s*[:-]?\s*([A-Z0-9][A-Z0-9\-_/]{3,32})""", RegexOption.IGNORE_CASE).find(text)
      val cand = mLr?.groupValues?.get(1)?.uppercase(Locale.US)?.trim('.', '-') ?: ""
      if (cand.any { it.isDigit() }) awb = cand
    }

    val mTrk = Regex("""TRACKING\s*(?:NO|NUMBER)?\s*[:-]?\s*([A-Z0-9][A-Z0-9\-_/]{3,32})""", RegexOption.IGNORE_CASE).find(text)
    val trkCand = mTrk?.groupValues?.get(1)?.uppercase(Locale.US)?.trim('.', '-') ?: ""
    if (trkCand.any { it.isDigit() }) {
      trackingNumber = trkCand
      if (awb.isBlank()) awb = trkCand
    }

    var bookingDate = ""
    val mDate = Regex("""(?:BOOKING\s*DATE|LR\s*DATE|INVOICE\s*DATE|DATE)\s*[:-]?\s*(\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{4}[-/]\d{1,2}[-/]\d{1,2}|[A-Za-z]{3,9}\s+\d{1,2},\s*\d{4})""", RegexOption.IGNORE_CASE).find(text)
    if (mDate != null) {
      bookingDate = normalizeDate(mDate.groupValues[1])
    } else {
      for (dm in Regex("""\b(\d{2}[-/]\d{2}[-/]\d{4}|\d{4}[-/]\d{2}[-/]\d{2})\b""").findAll(text)) {
        val iso = normalizeDate(dm.groupValues[1])
        if (iso.isNotBlank()) {
          bookingDate = iso
          break
        }
      }
    }

    var vehicleNumber = ""
    val mTruck = Regex("""(?:TRUCK|VEHICLE)\s*(?:NO|NUMBER)?\s*[:-]?\s*([A-Z0-9 \-]{6,16})""", RegexOption.IGNORE_CASE).find(text)
    if (mTruck != null) {
      val vm = VEH_RE.find(mTruck.groupValues[1].uppercase(Locale.US))
      if (vm != null) vehicleNumber = cleanVehicle(vm)
    }
    if (vehicleNumber.isBlank()) {
      for (vm in VEH_RE.findAll(text.uppercase(Locale.US))) {
        val v = cleanVehicle(vm)
        if (v.isNotBlank() && !v.startsWith("IN") && !v.startsWith("NO") && !v.startsWith("TO")) {
          vehicleNumber = v
          break
        }
      }
    }
    val vehicleType = VEHICLE_TYPES.firstOrNull { it.lowercase(Locale.US) in text.lowercase(Locale.US) } ?: ""

    var courierCompany = ""
    val mCour = Regex("""COURIER\s*(?:PARTNER|COMPANY)?\s*[:-]?\s*([A-Za-z][A-Za-z &]{1,28})""", RegexOption.IGNORE_CASE).find(text)
    if (mCour != null) {
      val rawC = cleanStr(mCour.groupValues[1]).split("(")[0].trim()
      courierCompany = COURIERS.firstOrNull { it.lowercase(Locale.US) in rawC.lowercase(Locale.US) } ?: ""
    }
    if (courierCompany.isBlank()) {
      courierCompany = COURIERS.firstOrNull {
        it != "Falcon" && Regex("""\b${Regex.escape(it)}\b""", RegexOption.IGNORE_CASE).containsMatchIn(text)
      } ?: if (Regex("""\bFalcon\b""", RegexOption.IGNORE_CASE).containsMatchIn(text)) "Falcon" else ""
    }

    var shipmentMode = ""
    val mModeCtx = Regex("""(?:COURIER\s*[:-]?\s*[^()\n]*\(\s*(Air|Surface|DP)\s*\)|(?:SHIPMENT\s*)?MODE\s*[:-]\s*(Air|Surface|DP)|PRODUCT\s*[:-]\s*(Air|Surface|DP))""", RegexOption.IGNORE_CASE).find(text)
    if (mModeCtx != null) {
      val picked = listOf(1, 2, 3).mapNotNull { mModeCtx.groups[it]?.value?.takeIf { s -> s.isNotBlank() } }.firstOrNull() ?: ""
      if (picked.isNotBlank()) shipmentMode = if (picked.equals("DP", ignoreCase = true)) "DP" else picked.lowercase(Locale.US).replaceFirstChar { it.uppercase() }
    } else if (Regex("""\bAir\b|\bAir\s*Cargo\b|\bBy\s*Air\b""", RegexOption.IGNORE_CASE).containsMatchIn(text)) {
      shipmentMode = "Air"
    } else if (Regex("""\bSurface\b|\bBy\s*Road\b|\bSurface\s*Cargo\b""", RegexOption.IGNORE_CASE).containsMatchIn(text)) {
      shipmentMode = "Surface"
    }

    val serviceType = when {
      Regex("""\bFast\s*track\b|\bExpress\b|\bPriority\b""", RegexOption.IGNORE_CASE).containsMatchIn(text) -> "Fasttrack"
      Regex("""\bRegular\b|\bStandard\b""", RegexOption.IGNORE_CASE).containsMatchIn(text) -> "Regular"
      else -> ""
    }
    val contentType = when {
      Regex("""\bNDOX\b|\bNon[-\s]?Doc""", RegexOption.IGNORE_CASE).containsMatchIn(text) -> "NDOX"
      Regex("""\bDOX\b|\bDocuments?\b""", RegexOption.IGNORE_CASE).containsMatchIn(text) -> "DOX"
      else -> ""
    }
    val bookingType = when {
      Regex("""Basis\s*Of\s*Booking\s*[:-]?\s*FOD|\bTo\s*Pay\b""", RegexOption.IGNORE_CASE).containsMatchIn(text) -> "FOD"
      Regex("""Credit\s+with\s+quotation""", RegexOption.IGNORE_CASE).containsMatchIn(text) -> "Credit with quotation"
      Regex("""Credit\s+without\s+quotation|\bCREDIT\b""", RegexOption.IGNORE_CASE).containsMatchIn(text) -> "Credit without quotation"
      Regex("""Basis\s*Of\s*Booking\s*[:-]?\s*CASH|\bCASH\b""", RegexOption.IGNORE_CASE).containsMatchIn(text) -> "Cash"
      else -> ""
    }

    var fromCity = cleanStr(Regex("""\bFROM\s*[:-]\s*([A-Za-z][A-Za-z ]{2,24})""", RegexOption.IGNORE_CASE).find(text)?.groupValues?.get(1))
      .lowercase(Locale.US).replaceFirstChar { it.uppercase() }
    var toCity = cleanStr(Regex("""\bTO\s*[:-]\s*([A-Za-z][A-Za-z ]{2,24})""", RegexOption.IGNORE_CASE).find(text)?.groupValues?.get(1))
      .lowercase(Locale.US).replaceFirstChar { it.uppercase() }
    if (toCity.lowercase(Locale.US) in setOf("or", "the", "be", "anyone")) toCity = ""

    val mDisp = Regex("""Dispatch\s*From\s*[:-]\s*([A-Za-z][A-Za-z ]{2,24})""", RegexOption.IGNORE_CASE).find(text)
    val branch = cleanStr(mDisp?.groupValues?.get(1)).lowercase(Locale.US).replaceFirstChar { it.uppercase() }
    if (fromCity.isBlank() && branch.isNotBlank()) fromCity = branch

    val stopAll = listOf(
      Regex("""^No\.?\s*Of\s*Packages""", RegexOption.IGNORE_CASE),
      Regex("""^Description\b""", RegexOption.IGNORE_CASE),
      Regex("""^Weight\b""", RegexOption.IGNORE_CASE),
      Regex("""^Product\b""", RegexOption.IGNORE_CASE),
      Regex("""^INVOICE\b""", RegexOption.IGNORE_CASE),
      Regex("""^CONSIGNMENT\s+MATERIAL""", RegexOption.IGNORE_CASE),
      Regex("""^\d+\s*(?:BOX|BOXES|PKGS?|PCS|DOX)\b""", RegexOption.IGNORE_CASE),
      Regex("""\bDim\s*[:-]""", RegexOption.IGNORE_CASE),
    )

    val cSlice = findSectionSlice(
      lines,
      listOf(Regex("^CONSIGNOR", RegexOption.IGNORE_CASE), Regex("^SHIPPER\\b", RegexOption.IGNORE_CASE), Regex("^SENDER\\b", RegexOption.IGNORE_CASE)),
      listOf(Regex("^CONSIGNEE", RegexOption.IGNORE_CASE), Regex("^RECEIVER", RegexOption.IGNORE_CASE), Regex("^RECIPIENT", RegexOption.IGNORE_CASE), Regex("^Dispatch\\s*From", RegexOption.IGNORE_CASE)) + stopAll,
    )
    val cInfo = if (cSlice.isNotBlank()) cleanPartyChunk(cSlice, fromCity) else PartyInfo(city = fromCity)

    val rSlice = findSectionSlice(
      lines,
      listOf(Regex("^CONSIGNEE", RegexOption.IGNORE_CASE), Regex("^RECEIVER\\b", RegexOption.IGNORE_CASE), Regex("^RECIPIENT\\b", RegexOption.IGNORE_CASE), Regex("^SHIP\\s*TO\\b", RegexOption.IGNORE_CASE)),
      stopAll,
    )
    val rInfo = if (rSlice.isNotBlank()) cleanPartyChunk(rSlice, toCity) else PartyInfo(city = toCity)

    val finalConsignorCity = cInfo.city.ifBlank { if (cInfo.name.isNotBlank()) defaultBranch else "" }

    val invNos = mutableListOf<String>()
    for (mInv in Regex("""INVOICE\s*(?:NO|NUMBER|#)\.?\s*[:-]?\s*([A-Z0-9][A-Z0-9\-_/]{1,30})""", RegexOption.IGNORE_CASE).findAll(text)) {
      val cand = cleanStr(mInv.groupValues[1]).uppercase(Locale.US).trim('.', '-')
      if (cand.isNotBlank() && cand !in setOf("DATE", "VALUE", "AMOUNT", "RS") && cand !in invNos) {
        invNos.add(cand)
      }
    }
    val mVal = Regex("""(?:INVOICE\s*(?:VALUE|AMT|AMOUNT)|DECLARED\s*VALUE|VALUE)\s*[:-]?\s*(?:Rs\.?|INR|₹)?\s*([\d,]+(?:\.\d{1,2})?)""", RegexOption.IGNORE_CASE).find(text)
    val invAmt = mVal?.groupValues?.get(1)?.replace(",", "")?.toDoubleOrNull()

    val ewbList = mutableListOf<String>()
    for (mEwb in Regex("""E[-\s]?WAY\s*(?:BILL)?\s*(?:NO|NUMBER)?\s*[:-]?\s*([A-Z0-9\-]{6,22})""", RegexOption.IGNORE_CASE).findAll(text)) {
      val cand = cleanStr(mEwb.groupValues[1]).uppercase(Locale.US)
      if (cand.any { it.isDigit() } && cand !in ewbList) ewbList.add(cand)
    }
    for (m12 in Regex("""\b(\d{12})\b""").findAll(text)) {
      val c12 = m12.groupValues[1]
      if (c12 !in ewbList) ewbList.add(c12)
    }

    val invoices = when {
      invNos.isNotEmpty() -> invNos.mapIndexed { idx, no ->
        ParsedInvoiceDraft(
          invoiceNumber = no,
          invoiceAmount = if (idx == 0 && invAmt != null) invAmt else 0.0,
          ewayBills = if (idx == 0) ewbList else emptyList(),
        )
      }
      invAmt != null || ewbList.isNotEmpty() -> listOf(
        ParsedInvoiceDraft(
          invoiceNumber = awb,
          invoiceAmount = invAmt ?: 0.0,
          ewayBills = ewbList,
        )
      )
      else -> emptyList()
    }

    val mPkg = Regex("""(?:NO\.?\s*OF\s*PACKAGES|PIECES|BOX\s*QTY|BOXES)\s*[:-]?\s*(\d{1,4})|\b(\d{1,4})\s*(?:BOX|BOXES|DOX|PKGS?|PCS)\b""", RegexOption.IGNORE_CASE).find(text)
    val boxes = (mPkg?.groupValues?.get(1)?.takeIf { it.isNotBlank() } ?: mPkg?.groupValues?.get(2)?.takeIf { it.isNotBlank() })?.toIntOrNull()?.coerceAtLeast(1) ?: 1

    val mWt = Regex("""(?:ACTUAL\s*WEIGHT|CHARGED\s*WEIGHT|WEIGHT)\s*[:-]?\s*(\d+(?:\.\d+)?)\s*(?:KGS?|kg)?|\b(\d+(?:\.\d+)?)\s*KGS?\b""", RegexOption.IGNORE_CASE).find(text)
    val rawWt = mWt?.groupValues?.get(1)?.takeIf { it.isNotBlank() } ?: mWt?.groupValues?.get(2)?.takeIf { it.isNotBlank() }
    val totalWt = rawWt?.toDoubleOrNull()?.takeIf { it > 0 && it <= 50000 }

    val dims = DIM_RE.findAll(text).toList()
    val parcels = if (dims.isNotEmpty() || totalWt != null || mPkg != null) {
      if (dims.isNotEmpty()) {
        val perEntryBoxes = if (dims.size == 1) boxes else 1
        val perBoxWt = ((totalWt ?: 1.0) / boxes.coerceAtLeast(1))
        dims.take(10).map { d ->
          ParsedParcelDraft(
            length = d.groupValues[1].toDoubleOrNull() ?: 10.0,
            width = d.groupValues[2].toDoubleOrNull() ?: 10.0,
            height = d.groupValues[3].toDoubleOrNull() ?: 10.0,
            weightPerBox = kotlin.math.round(perBoxWt * 1000.0) / 1000.0,
            boxCount = perEntryBoxes,
          )
        }
      } else {
        val perBoxWt = ((totalWt ?: 1.0) / boxes.coerceAtLeast(1))
        listOf(
          ParsedParcelDraft(
            length = 10.0,
            width = 10.0,
            height = 10.0,
            weightPerBox = kotlin.math.round(perBoxWt * 1000.0) / 1000.0,
            boxCount = boxes,
          )
        )
      }
    } else emptyList()

    val mFrt = Regex("""(?:COURIER\s*CHARGES|FREIGHT\s*CHARGES|TOTAL\s*FREIGHT|TOTAL\s*CHARGES|SUB\s*TOTAL)[ \t]*[:-]?[ \t]*(?:Rs\.?|INR|₹)?[ \t]*([\d,]+(?:\.\d{1,2})?)|FREIGHT[ \t]*[:-][ \t]*(?:Rs\.?|INR|₹)?[ \t]*([\d,]+(?:\.\d{1,2})?)""", RegexOption.IGNORE_CASE).find(text)
    val rateStr = mFrt?.groupValues?.get(1)?.takeIf { it.isNotBlank() } ?: mFrt?.groupValues?.get(2)?.takeIf { it.isNotBlank() }
    val rate = rateStr?.replace(",", "")?.toDoubleOrNull()?.takeIf { it > 0 }

    val mCod = Regex("""COD\s*(?:Collectable|Amount|Amt)?\s*[:-]?\s*(?:Rs\.?|INR|₹)?\s*([\d,]+(?:\.\d{1,2})?)""", RegexOption.IGNORE_CASE).find(text)
    val codAmount = mCod?.groupValues?.get(1)?.replace(",", "")?.toDoubleOrNull()?.takeIf { it > 0 }
    val isCod = if (codAmount != null) true else null

    val mProd = Regex("""(?:Content\s*Specification|Product\s*(?:Name|Description)?|Material\s*Description|Goods\s*Description)\s*[:-]\s*([^\n]{2,80})""", RegexOption.IGNORE_CASE).find(text)
    var productName = cleanStr(mProd?.groupValues?.get(1))
    if (productName.lowercase(Locale.US) in setOf("weight", "rate", "freight", "actual", "charged", "description")) productName = ""
    if (productName.isBlank() && Regex("""\bCONSIGNMENT\s+MATERIAL\b""", RegexOption.IGNORE_CASE).containsMatchIn(text)) {
      productName = "CONSIGNMENT MATERIAL"
    }

    val count = listOf(
      awb.isNotBlank(), trackingNumber.isNotBlank(), bookingDate.isNotBlank(), bookingType.isNotBlank(),
      courierCompany.isNotBlank(), shipmentMode.isNotBlank(), serviceType.isNotBlank(), contentType.isNotBlank(),
      vehicleNumber.isNotBlank(), vehicleType.isNotBlank(), branch.isNotBlank(),
      cInfo.name.isNotBlank(), cInfo.phone.isNotBlank(), cInfo.pincode.isNotBlank(), finalConsignorCity.isNotBlank(), cInfo.address.isNotBlank(),
      rInfo.name.isNotBlank(), rInfo.phone.isNotBlank(), rInfo.pincode.isNotBlank(), rInfo.city.isNotBlank(), rInfo.address.isNotBlank(),
      rate != null, productName.isNotBlank(), invoices.isNotEmpty(), parcels.isNotEmpty(),
    ).count { it }

    return ParsedReceiptResult(
      awb = awb,
      trackingNumber = trackingNumber,
      bookingDate = bookingDate,
      bookingType = bookingType,
      courierCompany = courierCompany,
      shipmentMode = shipmentMode,
      serviceType = serviceType,
      contentType = contentType,
      vehicleNumber = vehicleNumber,
      vehicleType = vehicleType,
      branch = branch,
      consignorName = cInfo.name,
      consignorPhone = cInfo.phone,
      consignorCity = finalConsignorCity,
      consignorPincode = cInfo.pincode,
      consignorAddress = cInfo.address,
      receiverName = rInfo.name,
      receiverPhone = rInfo.phone,
      receiverCity = rInfo.city,
      receiverPincode = rInfo.pincode,
      receiverAddress = rInfo.address,
      rate = rate,
      productName = productName,
      isCod = isCod,
      codAmount = codAmount,
      invoices = invoices,
      parcels = parcels,
      filledCount = count,
    )
  }

  fun parseAddressBlock(rawText: String, defaultBranch: String = "Pune"): ParsedAddressResult {
    val rawLines = rawText.lines().map { cleanStr(it).trim('|', '-', '\\', '/', ' ') }.filter { it.isNotBlank() }
    if (rawLines.isEmpty()) return ParsedAddressResult()

    var knownCity = ""
    val cleanedLines = mutableListOf<String>()
    rawLines.forEachIndexed { idx, ln ->
      if (idx == 0) {
        val stripped = ln.replace(
          Regex("""^(?:CONSIGNOR|CONSIGNEE|SENDER|SHIPPER|RECEIVER|RECIPIENT|BILL\s*TO|SHIP\s*TO|DELIVER\s*TO|FROM|TO|ADDRESS)(?:\s+NAME)?(?:\s*(?:&|AND)\s*ADDRESS)?\s*[:-]*\s*""", RegexOption.IGNORE_CASE),
          "",
        ).trim()
        if (stripped.isNotBlank()) cleanedLines.add(stripped)
        return@forEachIndexed
      }
      val mDisp = Regex("""^Dispatch\s*From\s*[:-]\s*([A-Za-z][A-Za-z ]{2,24})""", RegexOption.IGNORE_CASE).find(ln)
      if (mDisp != null) {
        if (knownCity.isBlank()) {
          knownCity = cleanStr(mDisp.groupValues[1]).lowercase(Locale.US).replaceFirstChar { it.uppercase() }
        }
        return@forEachIndexed
      }
      if (Regex("""^(?:GST|GSTIN)\s*[:-]?""", RegexOption.IGNORE_CASE).containsMatchIn(ln)) {
        return@forEachIndexed
      }
      cleanedLines.add(ln)
    }

    if (cleanedLines.isEmpty()) return ParsedAddressResult()
    val info = cleanPartyChunk(cleanedLines.joinToString("\n"), knownCity = knownCity)
    val addrVal = info.address.ifBlank { if (cleanedLines.size == 1) cleanedLines[0].take(240) else "" }
    val filled = listOf(info.name, info.phone, info.city, info.pincode, info.state, addrVal).count { it.isNotBlank() }
    return ParsedAddressResult(
      name = info.name,
      phone = info.phone,
      city = info.city,
      pincode = info.pincode,
      state = info.state,
      address = addrVal,
      filledCount = filled,
    )
  }
}

private suspend fun <T> Task<T>.awaitResult(): T = suspendCancellableCoroutine { cont ->
  addOnSuccessListener { result ->
    if (cont.isActive) cont.resume(result)
  }.addOnFailureListener { err ->
    if (cont.isActive) cont.resumeWithException(err)
  }
}

suspend fun scanReceiptFromUri(
  context: Context,
  uri: Uri,
  defaultBranch: String,
): ParsedReceiptResult {
  val image = InputImage.fromFilePath(context, uri)
  val bcScanner = BarcodeScanning.getClient(
    BarcodeScannerOptions.Builder()
      .setBarcodeFormats(
        Barcode.FORMAT_CODE_128,
        Barcode.FORMAT_CODE_39,
        Barcode.FORMAT_CODE_93,
        Barcode.FORMAT_EAN_13,
        Barcode.FORMAT_QR_CODE,
        Barcode.FORMAT_ITF,
        Barcode.FORMAT_DATA_MATRIX,
      )
      .build()
  )
  val txtRecognizer = TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS)

  val barcodeVal = try {
    val hits = bcScanner.process(image).awaitResult()
    hits.firstOrNull { !it.rawValue.isNullOrBlank() }?.rawValue ?: ""
  } catch (_: Exception) {
    ""
  } finally {
    bcScanner.close()
  }

  val recognizedText = try {
    txtRecognizer.process(image).awaitResult().text
  } finally {
    txtRecognizer.close()
  }

  return ReceiptParser.parse(recognizedText, barcodeValue = barcodeVal, defaultBranch = defaultBranch)
}

fun decodeBitmapForCrop(context: Context, uri: Uri): Bitmap {
  val rawBmp = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
    val src = ImageDecoder.createSource(context.contentResolver, uri)
    ImageDecoder.decodeBitmap(src) { decoder, info, _ ->
      val maxDim = 2000
      val largest = maxOf(info.size.width, info.size.height, 1)
      if (largest > maxDim) {
        val ratio = maxDim.toFloat() / largest.toFloat()
        decoder.setTargetSize(
          maxOf(1, (info.size.width * ratio).toInt()),
          maxOf(1, (info.size.height * ratio).toInt()),
        )
      }
      decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
    }
  } else {
    context.contentResolver.openInputStream(uri)?.use { stream ->
      BitmapFactory.decodeStream(stream)
    } ?: throw IllegalStateException("Unable to read image")
  }
  return if (rawBmp.config == Bitmap.Config.ARGB_8888) rawBmp else rawBmp.copy(Bitmap.Config.ARGB_8888, false)
}

suspend fun scanAddressFromBitmap(
  croppedBitmap: Bitmap,
  defaultBranch: String,
): ParsedAddressResult {
  val image = InputImage.fromBitmap(croppedBitmap, 0)
  val txtRecognizer = TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS)
  val recognizedText = try {
    txtRecognizer.process(image).awaitResult().text
  } finally {
    txtRecognizer.close()
  }
  return ReceiptParser.parseAddressBlock(recognizedText, defaultBranch = defaultBranch)
}
