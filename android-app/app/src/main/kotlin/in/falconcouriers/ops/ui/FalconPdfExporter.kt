package `in`.falconcouriers.ops.ui

import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.pdf.PdfDocument
import android.graphics.pdf.PdfRenderer
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.CancellationSignal
import android.os.Environment
import android.os.ParcelFileDescriptor
import android.print.PageRange
import android.print.PrintAttributes
import android.print.PrintDocumentAdapter
import android.print.PrintDocumentInfo
import android.print.PrintManager
import android.provider.MediaStore
import android.text.Layout
import android.text.StaticLayout
import android.text.TextPaint
import androidx.core.content.FileProvider
import `in`.falconcouriers.ops.R
import `in`.falconcouriers.ops.data.ShipmentDetail
import `in`.falconcouriers.ops.data.WorkspaceSettings
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.text.SimpleDateFormat
import java.util.Locale

enum class DocumentKind {
  INVOICE,
  BILLT,
}

data class GeneratedPdfArtifact(
  val kind: DocumentKind,
  val awb: String,
  val fileName: String,
  val cacheFile: File,
  val contentUri: Uri,
  val savedToDownloads: Boolean,
)

object FalconPdfExporter {
  private val CODE128_PATTERNS = arrayOf(
    "212222","222122","222221","121223","121322","131222","122213","122312","132212","221213",
    "221312","231212","112232","122132","122231","113222","123122","123221","223211","221132",
    "221231","213212","223112","312131","311222","321122","321221","312212","322112","322211",
    "212123","212321","232121","111323","131123","131321","112313","132113","132311","211313",
    "231113","231311","112133","112331","132131","113123","113321","133121","313121","211331",
    "231131","213113","213311","213131","311123","311321","331121","312113","312311","332111",
    "314111","221411","431111","111224","111422","121124","121421","141122","141221","112214",
    "112412","122114","122411","142112","142211","241211","221114","413111","241112","134111",
    "111242","121142","121241","114212","124112","124211","411212","421112","421211","212141",
    "214121","412121","111143","111341","131141","114113","114311","411113","411311","113141",
    "114131","311141","411131","211412","211214","211232","2331112"
  )

  private fun encodeCode128B(raw: String): String {
    val clean = buildString {
      for (ch in raw) {
        if (ch.code in 32..126) append(ch)
      }
    }.ifEmpty { "FALCON" }
    val codes = mutableListOf(104)
    for (ch in clean) codes.add(ch.code - 32)
    var checksum = codes[0]
    for (i in 1 until codes.size) checksum += codes[i] * i
    codes.add(checksum % 103)
    codes.add(106)
    return codes.joinToString("") { CODE128_PATTERNS[it] }
  }

  private fun drawBarcode(canvas: Canvas, value: String, left: Float, top: Float, width: Float, height: Float) {
    val pattern = encodeCode128B(value)
    var totalModules = 0
    for (ch in pattern) totalModules += (ch - '0')
    if (totalModules <= 0) return

    val barPaint = Paint().apply {
      color = Color.BLACK
      style = Paint.Style.FILL
    }
    val modW = width / totalModules.toFloat()
    var x = left
    for (i in pattern.indices) {
      val w = (pattern[i] - '0') * modW
      if (i % 2 == 0) {
        canvas.drawRect(x, top, x + w, top + height, barPaint)
      }
      x += w
    }
  }

  private fun drawWrapped(
    canvas: Canvas,
    text: String,
    x: Float,
    y: Float,
    maxWidth: Float,
    paint: TextPaint,
    align: Layout.Alignment = Layout.Alignment.ALIGN_NORMAL,
  ): Float {
    val layout = StaticLayout.Builder
      .obtain(text, 0, text.length, paint, maxWidth.toInt().coerceAtLeast(10))
      .setAlignment(align)
      .setLineSpacing(1.5f, 1.0f)
      .build()
    canvas.save()
    canvas.translate(x, y)
    layout.draw(canvas)
    canvas.restore()
    return layout.height.toFloat()
  }

  private fun formatCleanNum(v: Double?): String {
    if (v == null) return ""
    return if (v % 1.0 == 0.0) v.toInt().toString() else String.format(Locale.US, "%.2f", v).trimEnd('0').trimEnd('.')
  }

  private fun formatDMY(iso: String): String {
    val parts = iso.take(10).split("-")
    return if (parts.size == 3) "${parts[2]}-${parts[1]}-${parts[0]}" else iso
  }

  private fun formatShortDate(iso: String): String {
    return runCatching {
      val parser = SimpleDateFormat("yyyy-MM-dd", Locale.US)
      val out = SimpleDateFormat("MMM dd, yyyy", Locale.US)
      out.format(parser.parse(iso.take(10))!!)
    }.getOrElse { iso }
  }

  private fun tp(
    size: Float,
    bold: Boolean = false,
    color: Int = Color.rgb(17, 17, 17),
    mono: Boolean = false,
  ) = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
    textSize = size
    this.color = color
    typeface = when {
      mono && bold -> Typeface.create(Typeface.MONOSPACE, Typeface.BOLD)
      mono -> Typeface.MONOSPACE
      bold -> Typeface.DEFAULT_BOLD
      else -> Typeface.DEFAULT
    }
  }

  private fun strokePaint(width: Float = 1f, color: Int = Color.rgb(30, 30, 30)) =
    Paint(Paint.ANTI_ALIAS_FLAG).apply {
      style = Paint.Style.STROKE
      strokeWidth = width
      this.color = color
    }

  private fun renderInvoicePdf(
    doc: PdfDocument,
    s: ShipmentDetail,
    cfg: WorkspaceSettings,
  ) {
    // A4 Portrait (595 x 842 pt)
    val pageInfo = PdfDocument.PageInfo.Builder(595, 842, 1).create()
    val page = doc.startPage(pageInfo)
    val c = page.canvas
    c.drawColor(Color.WHITE)

    val margin = 36f
    val boxW = 595f - margin * 2
    val top = 42f
    val boxHeight = 385f
    c.drawRect(margin, top, margin + boxW, top + boxHeight, strokePaint(1.4f))

    val innerPad = 14f
    val leftX = margin + innerPad
    val rightX = margin + boxW - innerPad
    val purple = Color.rgb(56, 48, 128)
    val coral = Color.rgb(217, 83, 30)

    // Header
    drawWrapped(c, "Shipped\nby: ", leftX, top + 14f, 120f, tp(13f, bold = true))
    c.drawText("Falcon", leftX + 26f, top + 43f, tp(13f, bold = true, color = coral))

    val metaText = "${cfg.workspaceName} - ${cfg.supportPhone}\n${cfg.supportAddress}\nInvoice Date — ${formatShortDate(s.bookingDate)}"
    drawWrapped(
      c,
      metaText,
      margin + 150f,
      top + 14f,
      boxW - 150f - innerPad,
      tp(8.8f, bold = false),
      Layout.Alignment.ALIGN_OPPOSITE,
    )

    c.drawLine(leftX, top + 68f, rightX, top + 68f, strokePaint(1f))

    // Shipper & Receiver boxes
    val boxTop = top + 80f
    val halfW = (boxW - innerPad * 2 - 12f) / 2f
    val boxH = 108f
    c.drawRect(leftX, boxTop, leftX + halfW, boxTop + boxH, strokePaint(1f))
    c.drawRect(leftX + halfW + 12f, boxTop, rightX, boxTop + boxH, strokePaint(1f))

    val shipperAddr = listOf(s.consignorAddress, s.consignorCity, s.consignorState).filter { it.isNotBlank() }.joinToString(", ")
    val shipperBody = listOfNotNull(
      "${s.consignorName}${if (s.consignorPincode.isNotBlank()) ", Pin- ${s.consignorPincode}" else ""}",
      shipperAddr.ifBlank { null },
      "Mobile No.: ${s.consignorPhone}",
    ).joinToString("\n")
    drawWrapped(c, "Shipper Name:", leftX + 8f, boxTop + 8f, halfW - 16f, tp(9.2f, bold = true))
    drawWrapped(c, shipperBody, leftX + 8f, boxTop + 23f, halfW - 16f, tp(8.4f))

    val recvAddrLine = listOf(s.receiverName, s.receiverAddress).filter { it.isNotBlank() }.joinToString(", ")
    val recvPinLine = listOf(s.receiverPincode, s.receiverCity, s.receiverState).filter { it.isNotBlank() }.joinToString(", ")
    val recvBody = listOfNotNull(
      recvAddrLine.ifBlank { null },
      recvPinLine.ifBlank { null },
      "Mobile No.: ${s.receiverPhone}",
    ).joinToString("\n")
    val recX = leftX + halfW + 12f
    drawWrapped(c, "Receiver Address:", recX + 8f, boxTop + 8f, halfW - 16f, tp(9.2f, bold = true))
    drawWrapped(c, recvBody, recX + 8f, boxTop + 23f, halfW - 16f, tp(8.4f))

    // Barcode centered
    val bcW = 220f
    val bcLeft = (595f - bcW) / 2f
    val bcTop = boxTop + boxH + 18f
    drawBarcode(c, s.awb, bcLeft, bcTop, bcW, 50f)
    drawWrapped(c, s.awb, margin, bcTop + 54f, boxW, tp(11f, bold = true, mono = true, color = purple), Layout.Alignment.ALIGN_CENTER)

    // 4-cell spec grid
    val specTop = bcTop + 80f
    val cellW = (boxW - innerPad * 2 - 8f) / 2f
    val cellH = 26f
    val prodLabel = if (s.productName.isNotBlank()) "${s.productName} × ${s.pieces}" else "× ${s.pieces}"
    val specs = listOf(
      "Product : $prodLabel",
      "Weight: ${formatCleanNum(s.actualWeight)} (kgs)",
      "Box Qty : ${s.pieces}/${s.pieces}",
      "Box No : 1",
    )
    specs.forEachIndexed { idx, txt ->
      val col = idx % 2
      val row = idx / 2
      val cx = leftX + col * (cellW + 8f)
      val cy = specTop + row * (cellH + 6f)
      c.drawRect(cx, cy, cx + cellW, cy + cellH, strokePaint(1f))
      drawWrapped(c, txt, cx + 6f, cy + 7f, cellW - 12f, tp(9f, bold = true), Layout.Alignment.ALIGN_CENTER)
    }

    doc.finishPage(page)
  }

  private fun renderBillTPdf(
    doc: PdfDocument,
    s: ShipmentDetail,
    cfg: WorkspaceSettings,
    logoBmp: Bitmap?,
  ) {
    // A4 Landscape (842 x 595 pt) — 3 copies, 1 page per copy
    val copies = listOf("SENDER'S COPY", "ACCOUNT'S COPY", "POD COPY")
    val purple = Color.rgb(56, 48, 128)
    val coral = Color.rgb(217, 83, 30)
    val red = Color.rgb(180, 35, 24)
    val lightBg = Color.rgb(248, 248, 252)

    val margin = 22f
    val frameW = 842f - margin * 2
    val frameH = 595f - margin * 2 - 14f

    copies.forEachIndexed { idx, copyLabel ->
      val pageInfo = PdfDocument.PageInfo.Builder(842, 595, idx + 1).create()
      val page = doc.startPage(pageInfo)
      val c = page.canvas
      c.drawColor(Color.WHITE)

      // Outer border
      c.drawRect(margin, margin, margin + frameW, margin + frameH, strokePaint(1.3f))

      val pad = 9f
      val leftX = margin + pad
      val rightX = margin + frameW - pad
      val contentW = rightX - leftX

      // Col widths precomputed so main Falcon logo centers directly over the TRUCK NO box
      val colGap = 10f
      val col1W = contentW * 0.275f
      val col2W = contentW * 0.325f
      val col3W = contentW - col1W - col2W - colGap * 2
      val col1X = leftX
      val col2X = col1X + col1W + colGap
      val col3X = col2X + col2W + colGap

      // 1. Letterhead: main Falcon logo centered directly above the TRUCK NO column + Office & Godown addresses
      if (logoBmp != null) {
        val maxH = 66f
        val maxW = 132f
        val scale = minOf(maxW / logoBmp.width, maxH / logoBmp.height)
        val dw = logoBmp.width * scale
        val dh = logoBmp.height * scale
        val logoX = col1X + (col1W - dw) / 2f
        val dst = RectF(logoX, margin + 6f, logoX + dw, margin + 6f + dh)
        c.drawBitmap(logoBmp, null, dst, Paint(Paint.FILTER_BITMAP_FLAG))
      }

      val centerX = col1X + col1W + 8f
      val centerW = rightX - centerX - 8f
      val godownAddr = "SEC-NO-12, ESW-A-20, SHOP NO-08, PMRDA, BHOSARI, PUNE CITY, PUNE (M Corp.)"
      drawWrapped(c, "SUBJECT TO ${(s.branch.ifBlank { "PUNE" }).uppercase()} JURISDICTION", centerX, margin + 4f, centerW, tp(7.0f, bold = true, color = purple), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(c, cfg.workspaceName.uppercase(), centerX, margin + 13f, centerW, tp(15f, bold = true, color = purple), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(c, "All Types Of Courier, Cargo, Express & Dedicated Fleet Logistics", centerX, margin + 30f, centerW, tp(7.6f, bold = true, color = coral), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(c, "Office Address : ${cfg.supportAddress}", centerX, margin + 41f, centerW, tp(7.1f, bold = true, color = purple), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(c, "Godown Address : $godownAddr", centerX, margin + 50f, centerW, tp(6.9f, bold = true, color = purple), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(c, "Mob.: ${cfg.supportPhone}   Email : ${cfg.supportEmail}   WEB : https://falconlogistic.in", centerX, margin + 60f, centerW, tp(7.0f, bold = true, color = purple), Layout.Alignment.ALIGN_CENTER)

      val headBot = margin + 74f
      c.drawLine(leftX, headBot, rightX, headBot, strokePaint(0.7f, Color.rgb(210, 206, 232)))

      // 2. Upper 3-column grid
      val upTop = headBot + 5f
      val upBot = upTop + 174f

      // Col 1: Truck box, Caution (CONSIGNMENT NOTE / LR NO removed)
      c.drawRect(col1X, upTop, col1X + col1W, upTop + 34f, strokePaint(1.1f))
      drawWrapped(c, "TRUCK NO :", col1X + 5f, upTop + 4f, col1W * 0.5f, tp(8.2f, bold = true))
      drawWrapped(c, s.vehicleNumber.ifBlank { "—" }, col1X + 5f, upTop + 4f, col1W - 10f, tp(8.2f, bold = true), Layout.Alignment.ALIGN_OPPOSITE)
      drawWrapped(c, "Vehicle Type :", col1X + 5f, upTop + 18f, col1W * 0.55f, tp(7.4f, bold = true))
      drawWrapped(c, s.vehicleType.ifBlank { "—" }, col1X + 5f, upTop + 18f, col1W - 10f, tp(7.4f, bold = true), Layout.Alignment.ALIGN_OPPOSITE)

      drawWrapped(c, "CAUTION", col1X, upTop + 72f, col1W, tp(8.2f, bold = true), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(
        c,
        "The Consignment Will Not Be Delivered Routed / Re-Booked Without Consignee Bank's Written Permission. Will Be Delivered At The Destination.",
        col1X + 4f,
        upTop + 86f,
        col1W - 8f,
        tp(7.0f, bold = true),
        Layout.Alignment.ALIGN_CENTER,
      )

      // Col 2: Large Barcode + Large Tracking No (Carrier Risk, Insurance, and LR No removed)
      val trackNoText = s.trackingNumber.ifBlank { s.awb }.ifBlank { "—" }
      drawBarcode(c, s.awb, col2X + 10f, upTop + 16f, col2W - 20f, 58f)
      drawWrapped(c, "Tracking No: $trackNoText", col2X + 2f, upTop + 82f, col2W - 4f, tp(10.5f, bold = true, mono = true), Layout.Alignment.ALIGN_CENTER)

      val bannerTop = upBot - 26f
      val bannerFill = Paint().apply {
        color = if (copyLabel == "POD COPY") Color.rgb(243, 241, 251) else Color.rgb(255, 248, 246)
        style = Paint.Style.FILL
      }
      c.drawRect(col2X, bannerTop, col2X + col2W, upBot, bannerFill)
      c.drawRect(col2X, bannerTop, col2X + col2W, upBot, strokePaint(1.2f))
      drawWrapped(
        c,
        copyLabel,
        col2X,
        bannerTop + 7f,
        col2W,
        tp(9.2f, bold = true, color = if (copyLabel == "POD COPY") purple else red),
        Layout.Alignment.ALIGN_CENTER,
      )

      // Col 3: GSTIN box, Red SLRS notice, DATE/FROM/TO
      c.drawRect(col3X, upTop, col3X + col3W, upTop + 30f, strokePaint(1.1f))
      drawWrapped(c, "Consignor GSTIN :\nConsignee GSTIN :", col3X + 6f, upTop + 4f, col3W - 12f, tp(7.5f, bold = true))

      val noticeTop = upTop + 35f
      val noticeH = 74f
      c.drawRect(col3X, noticeTop, col3X + col3W, noticeTop + noticeH, strokePaint(1.1f, red))
      drawWrapped(
        c,
        "The Consignment Covered By This Set Of Special Lorry Receipt Form Shall Be Stored At The Destination Under The Control Of The Transport Operator & Shall Be Delivered To Or To The Order Of The Consignee Bank Whose Name Is Mentioned In The Lorry Receipt. Under No Circumstances Shall It Be Delivered To Anyone Without The Written Authority From The Consignee Bank Or Its Order Endorsed On The Consignee Copy Or On Separate Letter Of Authority.",
        col3X + 5f,
        noticeTop + 4f,
        col3W - 10f,
        tp(6.1f, bold = true, color = red),
      )

      val metaRows = listOf(
        "DATE :" to formatDMY(s.bookingDate),
        "FROM :" to (s.consignorCity.ifBlank { s.branch }).uppercase(),
        "TO :" to (s.receiverCity.ifBlank { s.receiverPincode }).uppercase(),
      )
      metaRows.forEachIndexed { rIdx, (lbl, v) ->
        val ry = upBot - 62f + rIdx * 22f
        drawWrapped(c, lbl, col3X, ry + 4f, 44f, tp(7.5f, bold = true))
        c.drawRect(col3X + 46f, ry, col3X + col3W, ry + 18f, strokePaint(1.1f))
        drawWrapped(c, v.ifBlank { "—" }, col3X + 48f, ry + 3f, col3W - 52f, tp(8f, bold = true), Layout.Alignment.ALIGN_CENTER)
      }

      // 3. Consignor & Consignee side-by-side: heading at top, details below
      val partyTop = upBot + 5f
      val partyH = 44f
      val halfPartyW = contentW / 2f
      c.drawRect(leftX, partyTop, rightX, partyTop + partyH, strokePaint(1.1f))
      c.drawLine(leftX + halfPartyW, partyTop, leftX + halfPartyW, partyTop + partyH, strokePaint(1.1f))
      c.drawLine(leftX, partyTop + 11f, rightX, partyTop + 11f, strokePaint(0.7f, Color.rgb(210, 206, 232)))

      val cAddr = listOf(s.consignorAddress, s.consignorCity, s.consignorState, s.consignorPincode, s.consignorPhone.takeIf { it.isNotBlank() }?.let { "Mob: $it" })
        .filterNotNull().filter { it.isNotBlank() }.joinToString(", ")
      val rAddr = listOf(s.receiverAddress, s.receiverCity, s.receiverState, s.receiverPincode, s.receiverPhone.takeIf { it.isNotBlank() }?.let { "Mob: $it" })
        .filterNotNull().filter { it.isNotBlank() }.joinToString(", ")

      drawWrapped(c, "CONSIGNOR", leftX + 5f, partyTop + 2f, halfPartyW - 10f, tp(6.6f, bold = true, color = purple))
      drawWrapped(c, s.consignorName.ifBlank { "—" }, leftX + 5f, partyTop + 13f, halfPartyW - 10f, tp(6.4f, bold = true))
      drawWrapped(c, cAddr.ifBlank { "—" }, leftX + 5f, partyTop + 22f, halfPartyW - 10f, tp(5.8f))
      drawWrapped(c, "Dispatch From : ${s.branch.ifBlank { s.consignorCity }}", leftX + 5f, partyTop + 34f, halfPartyW - 10f, tp(5.9f, bold = true))

      drawWrapped(c, "CONSIGNEE", leftX + halfPartyW + 5f, partyTop + 2f, halfPartyW - 10f, tp(6.6f, bold = true, color = purple))
      drawWrapped(c, s.receiverName.ifBlank { "—" }, leftX + halfPartyW + 5f, partyTop + 13f, halfPartyW - 10f, tp(6.4f, bold = true))
      drawWrapped(c, rAddr.ifBlank { "—" }, leftX + halfPartyW + 5f, partyTop + 22f, halfPartyW - 10f, tp(5.8f))

      // 4. Goods & Freight Table
      val tblTop = partyTop + partyH + 5f
      val tblBot = tblTop + 148f
      val colW = floatArrayOf(
        contentW * 0.10f,
        contentW * 0.40f,
        contentW * 0.08f,
        contentW * 0.08f,
        contentW * 0.17f,
        contentW * 0.17f,
      )
      val xs = FloatArray(7)
      xs[0] = leftX
      for (i in 0..5) xs[i + 1] = xs[i] + colW[i]

      val hdrBg = Paint().apply { color = Color.rgb(250, 250, 250); style = Paint.Style.FILL }
      val hdrH = 30f
      c.drawRect(leftX, tblTop, rightX, tblTop + hdrH, hdrBg)
      c.drawRect(leftX, tblTop, rightX, tblBot, strokePaint(1.1f))

      // Vertical table lines
      for (i in 1..5) {
        val topLineY = if (i == 3) tblTop + 15f else tblTop
        c.drawLine(xs[i], topLineY, xs[i], tblBot, strokePaint(1f))
      }
      c.drawLine(leftX, tblTop + hdrH, rightX, tblTop + hdrH, strokePaint(1f))
      c.drawLine(xs[2], tblTop + 15f, xs[4], tblTop + 15f, strokePaint(1f))

      drawWrapped(c, "No. Of\nPackages", xs[0], tblTop + 4f, colW[0], tp(7.2f, bold = true), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(c, "Description", xs[1], tblTop + 10f, colW[1], tp(7.5f, bold = true), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(c, "Weight", xs[2], tblTop + 2f, colW[2] + colW[3], tp(7.4f, bold = true), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(c, "Actual", xs[2], tblTop + 17f, colW[2], tp(6.9f, bold = true), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(c, "Charged", xs[3], tblTop + 17f, colW[3], tp(6.9f, bold = true), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(c, "Rate", xs[4], tblTop + 10f, colW[4], tp(7.5f, bold = true), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(c, "Freight", xs[5], tblTop + 10f, colW[5], tp(7.5f, bold = true), Layout.Alignment.ALIGN_CENTER)

      val pkgTxt = "${s.pieces} ${if (s.contentType == "DOX") "DOX" else "BOX"}"
      val wtTxt = "${formatCleanNum(s.actualWeight)} kg"
      drawWrapped(c, pkgTxt, xs[0] + 2f, tblTop + hdrH + 44f, colW[0] - 4f, tp(7.5f, bold = true), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(c, wtTxt, xs[2] + 2f, tblTop + hdrH + 44f, colW[2] - 4f, tp(7.5f, bold = true), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(c, wtTxt, xs[3] + 2f, tblTop + hdrH + 44f, colW[3] - 4f, tp(7.5f, bold = true), Layout.Alignment.ALIGN_CENTER)

      val dimTxt = if (s.boxDimensions.isNotEmpty()) {
        s.boxDimensions.mapIndexed { bIdx, b ->
          val l = b.length?.let { formatCleanNum(it) } ?: "—"
          val w = b.width?.let { formatCleanNum(it) } ?: "—"
          val h = b.height?.let { formatCleanNum(it) } ?: "—"
          "B${bIdx + 1}: $l×$w×$h"
        }.joinToString(", ") + " cm"
      } else if (s.length != null && s.width != null && s.height != null) {
        "${formatCleanNum(s.length)}×${formatCleanNum(s.width)}×${formatCleanNum(s.height)} cm"
      } else {
        "Not Applicable"
      }
      drawWrapped(c, s.productName.ifBlank { "CONSIGNMENT MATERIAL" }.uppercase(), xs[1] + 6f, tblTop + hdrH + 10f, colW[1] - 12f, tp(7.6f, bold = true), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(c, "${s.courierCompany} · ${s.shipmentMode} (${s.serviceType}) · Dim: $dimTxt", xs[1] + 6f, tblTop + hdrH + 22f, colW[1] - 12f, tp(6.6f), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(c, "INVOICE NO. : ${s.invoiceNo.ifBlank { "—" }}\nINVOICE DATE. : ${formatDMY(s.bookingDate)}", xs[1] + 6f, tblBot - 24f, colW[1] - 12f, tp(7.1f, bold = true))

      val rateNum = s.rate
      val otherNum = s.otherCharges
      val totalNum = rateNum?.let { it + otherNum }
      val isFod = s.bookingType == "FOD"
      val codFeeStr = if (s.isCod && s.codAmount > 0) String.format(Locale.US, "%.2f", s.codAmount) else ""
      val subTotalStr = totalNum?.let { String.format(Locale.US, "%.2f", it) } ?: ""
      val rows = listOf(
        "Courier Charges" to (rateNum?.let { String.format(Locale.US, "%.2f", it) } ?: ""),
        "Fuel Charge" to if (s.isFuelChargeApplied) "Appl." else "",
        "Risk Coverage Charges" to "",
        "To pay Charges" to if (otherNum > 0 && isFod) String.format(Locale.US, "%.2f", otherNum) else "",
        "COD Charges" to codFeeStr,
        "ODA Charges" to if (otherNum > 0 && !isFod) String.format(Locale.US, "%.2f", otherNum) else "",
        "Sub Total" to subTotalStr,
        "CGST" to "",
        "SGST" to "",
        "IGST" to "",
        "Total" to (totalNum?.let { String.format(Locale.US, "%.2f", it) } ?: if (otherNum > 0) String.format(Locale.US, "%.2f", otherNum) else ""),
      )
      val rowH = (tblBot - (tblTop + hdrH)) / rows.size
      rows.forEachIndexed { rIdx, (rLbl, rVal) ->
        val ry = tblTop + hdrH + rIdx * rowH
        if (rIdx == rows.lastIndex) {
          c.drawRect(xs[4], ry, rightX, tblBot, hdrBg)
        }
        if (rIdx > 0) c.drawLine(xs[4], ry, rightX, ry, strokePaint(0.8f))
        if (rLbl.isNotBlank()) {
          drawWrapped(c, rLbl, xs[4] + 2f, ry + 1.5f, colW[4] - 4f, tp(6.3f, bold = true), Layout.Alignment.ALIGN_CENTER)
        }
        if (rVal.isNotBlank()) {
          drawWrapped(c, rVal, xs[5] + 2f, ry + 1.5f, colW[5] - 4f, tp(6.5f, bold = true), Layout.Alignment.ALIGN_CENTER)
        }
      }

      // 5. Footer Strip
      val footTop = tblBot + 5f
      val sigW = 190f
      val footLeftW = contentW - sigW - 12f
      val fColW = footLeftW / 3f
      val taxBy = if (s.bookingType == "FOD") "CONSIGNEE" else "CONSIGNOR"
      val invValStr = s.invoiceVal?.let { "Rs. ${formatCleanNum(it)}" } ?: "AS PER INVOICE"

      drawWrapped(c, "COURIER : ${s.courierCompany} (${s.shipmentMode})\nGSTIN : 27AEAPV4146C2ZM", leftX, footTop, fColW - 38f, tp(7.0f, bold = true))
      // Falcon Verified circular stamp next to GSTIN
      val sealCx = leftX + fColW - 21f
      val sealCy = footTop + 15f
      val sealR = 16f
      val sealPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = purple
        style = Paint.Style.STROKE
        strokeWidth = 1.1f
        pathEffect = android.graphics.DashPathEffect(floatArrayOf(3f, 2f), 0f)
      }
      c.drawCircle(sealCx, sealCy, sealR, sealPaint)
      if (logoBmp != null) {
        val sc = minOf(18f / logoBmp.width, 13f / logoBmp.height)
        val sw = logoBmp.width * sc
        val sh = logoBmp.height * sc
        c.drawBitmap(logoBmp, null, RectF(sealCx - sw / 2f, sealCy - 11f, sealCx + sw / 2f, sealCy - 11f + sh), Paint(Paint.FILTER_BITMAP_FLAG))
      }
      drawWrapped(c, "VERIFIED", sealCx - 15f, sealCy + 3f, 30f, tp(4.4f, bold = true, color = purple), Layout.Alignment.ALIGN_CENTER)
      drawWrapped(c, "CONTENT : ${s.contentType}\nSERVICE : ${s.serviceType}", leftX + fColW, footTop, fColW, tp(7.2f, bold = true))
      drawWrapped(c, "TAX PAYABLE BY : $taxBy\nE-WAY BILL NO : ${s.ewayBillNo}", leftX + fColW * 2, footTop, fColW, tp(7.2f, bold = true))

      val footRow2Y = footTop + 32f
      drawWrapped(c, "VALUE : $invValStr", leftX, footRow2Y, fColW, tp(7.4f, bold = true))
      drawWrapped(
        c,
        if (s.isCod) "COD Collectable : Rs. ${formatCleanNum(s.codAmount)}" else "Subject to Verified Weight",
        leftX + fColW,
        footRow2Y,
        fColW,
        tp(7f, bold = true),
      )
      drawWrapped(c, "Basis Of Booking : ${s.bookingType.uppercase()}", leftX + fColW * 2, footRow2Y, fColW, tp(7.4f, bold = true))

      val sigX = rightX - sigW
      drawWrapped(c, "Receiver's Name : ________________________", sigX, footTop - 2f, sigW, tp(6.8f, bold = true))
      drawWrapped(c, "Phone : _________________________________", sigX, footTop + 10f, sigW, tp(6.8f, bold = true))
      c.drawRect(sigX, footTop + 22f, rightX, footTop + 58f, strokePaint(1.2f))
      drawWrapped(c, "Consignee Signature & Stamp", sigX, footTop + 60f, sigW, tp(7.2f, bold = true), Layout.Alignment.ALIGN_CENTER)

      drawWrapped(c, "PAGE ${idx + 1} OF ${copies.size}", margin, margin + frameH + 3f, frameW, tp(7f, bold = true, color = Color.DKGRAY), Layout.Alignment.ALIGN_CENTER)
      doc.finishPage(page)
    }
  }

  fun exportPdf(
    context: Context,
    shipment: ShipmentDetail,
    settings: WorkspaceSettings,
    kind: DocumentKind,
  ): GeneratedPdfArtifact {
    val cleanAwb = shipment.awb.replace(Regex("[^A-Za-z0-9._-]"), "_")
    val fileName = when (kind) {
      DocumentKind.INVOICE -> "Falcon_Invoice_$cleanAwb.pdf"
      DocumentKind.BILLT -> "Falcon_BillT_$cleanAwb.pdf"
    }

    val pdfDir = File(context.cacheDir, "pdfs").apply { mkdirs() }
    val cacheFile = File(pdfDir, fileName)
    val doc = PdfDocument()
    try {
      val logoBmp = BitmapFactory.decodeResource(context.resources, R.drawable.falcon_logo)
      when (kind) {
        DocumentKind.INVOICE -> renderInvoicePdf(doc, shipment, settings)
        DocumentKind.BILLT -> renderBillTPdf(doc, shipment, settings, logoBmp)
      }
      FileOutputStream(cacheFile).use { fos ->
        doc.writeTo(fos)
      }
    } finally {
      doc.close()
    }

    val savedToDownloads = saveCopyToDownloads(context, cacheFile, fileName)
    val contentUri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", cacheFile)
    return GeneratedPdfArtifact(
      kind = kind,
      awb = shipment.awb,
      fileName = fileName,
      cacheFile = cacheFile,
      contentUri = contentUri,
      savedToDownloads = savedToDownloads,
    )
  }

  fun saveExternalPdf(
    context: Context,
    awb: String,
    fileName: String,
    pdfBytes: ByteArray,
  ): GeneratedPdfArtifact {
    val pdfDir = File(context.cacheDir, "pdfs").apply { mkdirs() }
    val safeName = fileName.replace(Regex("[^A-Za-z0-9._-]"), "_")
    val cacheFile = File(pdfDir, safeName)
    cacheFile.writeBytes(pdfBytes)
    val savedToDownloads = saveBytesToDownloads(context, pdfBytes, safeName, "application/pdf")
    val contentUri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", cacheFile)
    return GeneratedPdfArtifact(
      kind = DocumentKind.INVOICE,
      awb = awb,
      fileName = safeName,
      cacheFile = cacheFile,
      contentUri = contentUri,
      savedToDownloads = savedToDownloads,
    )
  }

  fun saveAndShareZip(
    context: Context,
    fileName: String,
    zipBytes: ByteArray,
  ): Boolean {
    val pdfDir = File(context.cacheDir, "pdfs").apply { mkdirs() }
    val safeName = fileName.replace(Regex("[^A-Za-z0-9._-]"), "_")
    val cacheFile = File(pdfDir, safeName)
    cacheFile.writeBytes(zipBytes)
    val savedToDownloads = saveBytesToDownloads(context, zipBytes, safeName, "application/zip")
    val contentUri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", cacheFile)
    val intent = Intent(Intent.ACTION_SEND).apply {
      type = "application/zip"
      putExtra(Intent.EXTRA_STREAM, contentUri)
      putExtra(Intent.EXTRA_SUBJECT, safeName)
      addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
      addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }
    runCatching {
      val chooser = Intent.createChooser(intent, "Save or Share $safeName").apply {
        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
      }
      context.startActivity(chooser)
    }
    return savedToDownloads
  }

  private fun saveCopyToDownloads(context: Context, sourceFile: File, displayName: String): Boolean {
    return saveBytesToDownloads(context, sourceFile.readBytes(), displayName, "application/pdf")
  }

  private fun saveBytesToDownloads(context: Context, bytes: ByteArray, displayName: String, mimeType: String): Boolean {
    return runCatching {
      if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
        val values = ContentValues().apply {
          put(MediaStore.Downloads.DISPLAY_NAME, displayName)
          put(MediaStore.Downloads.MIME_TYPE, mimeType)
          put(MediaStore.Downloads.IS_PENDING, 1)
        }
        val resolver = context.contentResolver
        val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values) ?: return false
        resolver.openOutputStream(uri)?.use { it.write(bytes) }
        values.clear()
        values.put(MediaStore.Downloads.IS_PENDING, 0)
        resolver.update(uri, values, null, null)
        true
      } else {
        @Suppress("DEPRECATION")
        val dlDir = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
        dlDir.mkdirs()
        File(dlDir, displayName).writeBytes(bytes)
        true
      }
    }.getOrDefault(false)
  }

  fun renderPagesToBitmaps(pdfFile: File): List<Bitmap> {
    val pages = mutableListOf<Bitmap>()
    val pfd = ParcelFileDescriptor.open(pdfFile, ParcelFileDescriptor.MODE_READ_ONLY)
    pfd.use { fd ->
      val renderer = PdfRenderer(fd)
      renderer.use { r ->
        for (i in 0 until r.pageCount) {
          r.openPage(i).use { page ->
            val scale = 2.2f
            val bmp = Bitmap.createBitmap(
              (page.width * scale).toInt(),
              (page.height * scale).toInt(),
              Bitmap.Config.ARGB_8888,
            )
            bmp.eraseColor(Color.WHITE)
            page.render(bmp, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
            pages.add(bmp)
          }
        }
      }
    }
    return pages
  }

  fun openPdfExternal(context: Context, artifact: GeneratedPdfArtifact) {
    val intent = Intent(Intent.ACTION_VIEW).apply {
      setDataAndType(artifact.contentUri, "application/pdf")
      addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
    context.startActivity(Intent.createChooser(intent, "Open ${artifact.fileName}"))
  }

  fun sharePdfExternal(context: Context, artifact: GeneratedPdfArtifact) {
    val intent = Intent(Intent.ACTION_SEND).apply {
      type = "application/pdf"
      putExtra(Intent.EXTRA_STREAM, artifact.contentUri)
      putExtra(Intent.EXTRA_SUBJECT, artifact.fileName)
      addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
    context.startActivity(Intent.createChooser(intent, "Share ${artifact.fileName}"))
  }

  fun printPdf(context: Context, artifact: GeneratedPdfArtifact) {
    val pm = context.getSystemService(Context.PRINT_SERVICE) as? PrintManager ?: return
    val attrs = PrintAttributes.Builder()
      .setMediaSize(
        if (artifact.kind == DocumentKind.BILLT) PrintAttributes.MediaSize.ISO_A4.asLandscape()
        else PrintAttributes.MediaSize.ISO_A4
      )
      .build()
    val adapter = object : PrintDocumentAdapter() {
      override fun onLayout(
        oldAttributes: PrintAttributes?,
        newAttributes: PrintAttributes?,
        cancellationSignal: CancellationSignal?,
        callback: LayoutResultCallback,
        extras: Bundle?,
      ) {
        if (cancellationSignal?.isCanceled == true) {
          callback.onLayoutCancelled()
          return
        }
        val info = PrintDocumentInfo.Builder(artifact.fileName)
          .setContentType(PrintDocumentInfo.CONTENT_TYPE_DOCUMENT)
          .build()
        callback.onLayoutFinished(info, true)
      }

      override fun onWrite(
        pages: Array<out PageRange>?,
        destination: ParcelFileDescriptor,
        cancellationSignal: CancellationSignal?,
        callback: WriteResultCallback,
      ) {
        runCatching {
          artifact.cacheFile.inputStream().use { input ->
            FileOutputStream(destination.fileDescriptor).use { out ->
              input.copyTo(out)
            }
          }
          callback.onWriteFinished(arrayOf(PageRange.ALL_PAGES))
        }.onFailure {
          callback.onWriteFailed(it.message)
        }
      }
    }
    pm.print(artifact.fileName, adapter, attrs)
  }
}
