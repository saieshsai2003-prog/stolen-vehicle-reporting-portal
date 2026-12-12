from io import BytesIO
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas


PAGE_WIDTH, PAGE_HEIGHT = A4  # 595.27 x 841.89 pt
BORDER_MARGIN = 22.0
CONTENT_LEFT = 38.0
CONTENT_RIGHT = PAGE_WIDTH - 38.0
CONTENT_WIDTH = CONTENT_RIGHT - CONTENT_LEFT


def _sanitize_pdf_text(text):
    """Ensure text renders cleanly with built-in Helvetica / WinAnsi encoding."""
    if text is None:
        return ""
    s = str(text)
    replacements = {
        "\u2014": "-",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "*",
        "\u2713": "OK",
        "\r\n": "\n",
        "\r": "\n",
    }
    for old, new in replacements.items():
        s = s.replace(old, new)
    return s.encode("latin-1", "replace").decode("latin-1")


def _wrap_text(text, font_name, font_size, max_width):
    """Wrap multi-paragraph text to fit within max_width points."""
    cleaned = _sanitize_pdf_text(text).strip()
    if not cleaned:
        return []
    lines = []
    for paragraph in cleaned.split("\n"):
        para = paragraph.strip()
        if not para:
            lines.append("")
            continue
        words = para.split()
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip() if current else word
            if stringWidth(candidate, font_name, font_size) <= max_width:
                current = candidate
            else:
                if current:
                    lines.append(current)
                    current = ""
                # Break overly long single word if needed
                if stringWidth(word, font_name, font_size) <= max_width:
                    current = word
                else:
                    chunk = ""
                    for ch in word:
                        if stringWidth(chunk + ch, font_name, font_size) <= max_width:
                            chunk += ch
                        else:
                            if chunk:
                                lines.append(chunk)
                            chunk = ch
                    current = chunk
        if current:
            lines.append(current)
    return lines


def _draw_page_border(c, report, page_num):
    """Draw outer A4 portrait border and subtle footer metadata."""
    c.saveState()
    c.setStrokeColor(colors.HexColor("#1f2937"))
    c.setLineWidth(0.9)
    c.rect(
        BORDER_MARGIN,
        BORDER_MARGIN,
        PAGE_WIDTH - 2 * BORDER_MARGIN,
        PAGE_HEIGHT - 2 * BORDER_MARGIN,
    )
    c.setFont("Helvetica", 7)
    c.setFillColor(colors.HexColor("#6b7280"))
    ref_no = _sanitize_pdf_text(report.report_reference_number or f"REF-{report.id:05d}")
    ver_no = _sanitize_pdf_text(report.verification_reference_number or "Pending Verification")
    c.drawString(
        CONTENT_LEFT,
        BORDER_MARGIN + 7,
        f"Portal Ref: {ref_no}  |  Verification Ref: {ver_no}",
    )
    c.drawRightString(CONTENT_RIGHT, BORDER_MARGIN + 7, f"Page {page_num}")
    c.restoreState()


def _draw_underlined_field(c, x_start, x_end, y, label, value="", label_font="Helvetica", label_size=9.5, val_size=9.5):
    """Draw a label followed by an underlined value line matching the FIR form layout."""
    c.saveState()
    c.setFont(label_font, label_size)
    c.setFillColor(colors.black)
    label_clean = _sanitize_pdf_text(label)
    c.drawString(x_start, y, label_clean)

    label_w = stringWidth(label_clean, label_font, label_size)
    line_start = x_start + label_w + 6

    c.setStrokeColor(colors.HexColor("#9ca3af"))
    c.setLineWidth(0.6)
    c.line(line_start, y - 2.5, x_end, y - 2.5)

    val_clean = _sanitize_pdf_text(value).strip()
    if val_clean:
        c.setFont("Helvetica-Bold", val_size)
        c.setFillColor(colors.black)
        avail_w = max(20, x_end - line_start - 4)
        # Truncate gracefully if single-line helper is used
        display_val = val_clean
        while stringWidth(display_val, "Helvetica-Bold", val_size) > avail_w and len(display_val) > 3:
            display_val = display_val[:-4] + "..."
        c.drawString(line_start + 3, y, display_val)
    c.restoreState()


def _draw_multiline_underlined_field(c, x_start, x_end, y, label, value="", line_step=18, max_lines=2, font_size=9.5):
    """Draw a labelled field whose value can wrap onto multiple underlined rows."""
    c.saveState()
    label_clean = _sanitize_pdf_text(label)
    c.setFont("Helvetica", font_size)
    c.setFillColor(colors.black)
    c.drawString(x_start, y, label_clean)

    label_w = stringWidth(label_clean, "Helvetica", font_size)
    first_line_start = x_start + label_w + 6
    first_avail = max(40, x_end - first_line_start - 4)
    full_avail = max(40, x_end - x_start - 4)

    val_clean = _sanitize_pdf_text(value).strip()
    lines_drawn = []

    if val_clean:
        words = val_clean.split()
        # First line fits after label
        line1 = ""
        idx = 0
        while idx < len(words):
            cand = f"{line1} {words[idx]}".strip() if line1 else words[idx]
            if stringWidth(cand, "Helvetica-Bold", font_size) <= first_avail:
                line1 = cand
                idx += 1
            else:
                break
        if not line1 and words:
            # Force fit partial word if extremely long
            line1 = words[0]
            idx = 1
        lines_drawn.append((first_line_start, line1))

        # Remaining words wrap onto subsequent full-width underlined rows
        remaining = " ".join(words[idx:]).strip()
        if remaining and max_lines > 1:
            extra = _wrap_text(remaining, "Helvetica-Bold", font_size, full_avail)
            for extra_idx, extra_line in enumerate(extra[: max_lines - 1]):
                if extra_idx == max_lines - 2 and len(extra) > max_lines - 1:
                    while stringWidth(extra_line + "...", "Helvetica-Bold", font_size) > full_avail and len(extra_line) > 3:
                        extra_line = extra_line[:-1]
                    extra_line = extra_line + "..."
                lines_drawn.append((x_start, extra_line))
    else:
        lines_drawn.append((first_line_start, ""))

    for row_idx in range(len(lines_drawn)):
        row_y = y - (row_idx * line_step)
        line_x = first_line_start if row_idx == 0 else x_start
        c.setStrokeColor(colors.HexColor("#9ca3af"))
        c.setLineWidth(0.6)
        c.line(line_x, row_y - 2.5, x_end, row_y - 2.5)
        text_val = lines_drawn[row_idx][1]
        if text_val:
            c.setFont("Helvetica-Bold", font_size)
            c.setFillColor(colors.black)
            c.drawString(line_x + 3, row_y, text_val)

    c.restoreState()
    return y - (len(lines_drawn) * line_step)


def _draw_ruled_box(c, x, y_top, width, height, text_lines, line_spacing=17, text_font="Helvetica", text_size=9):
    """Draw a bordered ruled box with horizontal writing lines and return overflow lines."""
    c.saveState()
    y_bottom = y_top - height
    c.setStrokeColor(colors.HexColor("#6b7280"))
    c.setLineWidth(0.75)
    c.rect(x, y_bottom, width, height)

    # Calculate writing line y-positions inside the box
    first_baseline = y_top - line_spacing
    row_ys = []
    cur_y = first_baseline
    while cur_y >= y_bottom + 6:
        row_ys.append(cur_y)
        cur_y -= line_spacing

    # Draw horizontal ruling lines
    c.setStrokeColor(colors.HexColor("#d1d5db"))
    c.setLineWidth(0.5)
    for ry in row_ys:
        c.line(x + 2, ry - 3, x + width - 2, ry - 3)

    # Draw text lines
    c.setFont(text_font, text_size)
    c.setFillColor(colors.black)
    capacity = len(row_ys)
    for i, line in enumerate(text_lines[:capacity]):
        if line:
            c.drawString(x + 6, row_ys[i], _sanitize_pdf_text(line))

    c.restoreState()
    return text_lines[capacity:]


def generate_fir_pdf(report, is_official_copy=True):
    """
    Generate an A4 portrait FIR PDF closely matching the provided FIR layout image,
    including the Additional Information / Investigation Notes section with multi-page overflow.
    """
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)

    vehicle = report.vehicle
    informant = report.reported_by
    informant_name = informant.get_full_name() or informant.username
    informant_phone = (report.complainant_mobile or "").strip()
    if not informant_phone and hasattr(informant, "profile") and informant.profile.phone_number:
        informant_phone = informant.profile.phone_number
    phone_email_parts = [p for p in [informant_phone, informant.email] if p]
    phone_email_str = " / ".join(phone_email_parts) if phone_email_parts else "Not Specified"

    # Official FIR metadata
    is_official = bool(is_official_copy and report.is_fir_confirmed and report.fir_number)
    if is_official and report.fir_registered_at:
        fir_dt = timezone.localtime(report.fir_registered_at)
        fir_dt_str = fir_dt.strftime("%d/%m/%Y %I:%M %p")
        fir_year = str(fir_dt.year)
    else:
        fir_dt_str = "Pending Official Registration"
        fir_year = str(report.theft_date.year if report.theft_date else timezone.localtime(timezone.now()).year)

    portal_ref_display = report.report_reference_number or f"REF-{report.id:05d}"
    verification_ref_display = report.verification_reference_number or "Pending Verification"
    fir_no_display = report.fir_number if is_official else "NOT REGISTERED"

    district_display = (
        (report.district or "").strip()
        or (report.detected_district or "").strip()
        or (report.assigned_police_station.district if report.assigned_police_station else "")
        or "Not Specified"
    )
    ps_display = (
        (report.police_station or "").strip()
        or (report.detected_police_station or "").strip()
        or (report.assigned_police_station.name if report.assigned_police_station else "")
        or "Not Specified"
    )
    acts_display = report.acts_and_sections.strip() or "BNS Section 303(2) / IPC Section 379 (Theft)"

    # Occurrence Day / Date / Time
    occ_day = report.theft_date.strftime("%A") if report.theft_date else ""
    occ_date = report.theft_date.strftime("%d/%m/%Y") if report.theft_date else ""
    occ_time = report.occurrence_time.strip() or "Time Not Specified"
    occurrence_display = f"{occ_day}, {occ_date} | {occ_time}".strip(" |")

    # Place of occurrence
    place_display = report.theft_location or "Not Specified"
    if report.latitude is not None and report.longitude is not None:
        place_display = f"{place_display} (GPS: {report.latitude}, {report.longitude})"

    # Guardian & Address
    guardian_display = report.complainant_guardian_name.strip() or "Not Specified"
    raw_address = (report.complainant_address or "").strip()
    if not raw_address and hasattr(informant, "profile") and getattr(informant.profile, "address", ""):
        raw_address = informant.profile.address.strip()
    address_display = raw_address or "Not Specified"
    accused_display = report.accused_details.strip() or "Unknown"

    # Particulars of property stolen (show masked when provided, or 'Not Provided' when missing)
    make_model_text = " ".join(p for p in [vehicle.make, vehicle.model] if p).strip() or "Not Provided"
    year_text = f" ({vehicle.year})" if vehicle.year else ""
    vtype_text = vehicle.vehicle_type or "Vehicle"
    chassis_text = vehicle.masked_chassis_number if vehicle.chassis_number else "Not Provided"
    engine_text = vehicle.masked_engine_number if vehicle.engine_number else "Not Provided"
    property_display = (
        f"{vtype_text} - {make_model_text}{year_text}, "
        f"Color: {vehicle.color}, Reg. No.: {vehicle.registration_number}, "
        f"Chassis Number: {chassis_text}, "
        f"Engine Number: {engine_text}"
    )

    # Investigating Officer & Action Taken (never use Police Station login username)
    io_name = (report.investigating_officer_name or "").strip()
    io_desig = (report.investigating_officer_designation or "").strip()
    io_badge = (report.investigating_officer_badge or "").strip()
    action_taken_text = (report.action_taken or "").strip()

    io_parts = [p for p in [io_name, io_desig] if p]
    if io_badge:
        io_parts.append(f"ID: {io_badge}")
    io_summary = ", ".join(io_parts)

    if io_summary and action_taken_text:
        action_display = f"{action_taken_text} | Assigned to {io_summary}, {ps_display}."
    elif io_summary:
        action_display = f"Investigation assigned to {io_summary}, {ps_display}."
    elif action_taken_text:
        action_display = f"{action_taken_text} ({ps_display})"
    else:
        action_display = f"Assigned to {ps_display} | Status: {report.status}"
    if report.officer_remarks:
        action_display += f" - Station Remarks: {report.officer_remarks.strip()}"

    # =========================================================================
    # PAGE 1
    # =========================================================================
    page_num = 1
    _draw_page_border(c, report, page_num)

    y = PAGE_HEIGHT - 46  # ~796

    # Title & Subtitle
    c.setFont("Helvetica-Bold", 15)
    c.setFillColor(colors.black)
    c.drawCentredString(PAGE_WIDTH / 2.0, y, "FIRST INFORMATION REPORT (FIR)")
    y -= 15

    c.setFont("Helvetica", 9)
    c.setFillColor(colors.HexColor("#374151"))
    c.drawCentredString(PAGE_WIDTH / 2.0, y, "(Under Section 173 BNSS / Section 154 CrPC)")
    y -= 10

    if not is_official:
        c.setFont("Helvetica-Oblique", 7.5)
        c.setFillColor(colors.HexColor("#b91c1c"))
        c.drawCentredString(
            PAGE_WIDTH / 2.0,
            y,
            "PROVISIONAL PORTAL RECORD - NOT AN OFFICIAL POLICE FIR UNTIL OFFICIALLY REGISTERED",
        )
        y -= 7

    # Top Horizontal Dividing Line
    c.setStrokeColor(colors.black)
    c.setLineWidth(0.9)
    c.line(CONTENT_LEFT, y, CONTENT_RIGHT, y)
    y -= 18

    # Section 1: District & Police Station
    _draw_underlined_field(c, CONTENT_LEFT, 292, y, "1. District:", district_display)
    _draw_underlined_field(c, 304, CONTENT_RIGHT, y, "Police Station:", ps_display)
    y -= 20

    # Year, FIR No., Date & Time of FIR
    _draw_underlined_field(c, CONTENT_LEFT, 138, y, "Year:", fir_year)
    _draw_underlined_field(c, 148, 342, y, "FIR No.:", fir_no_display)
    _draw_underlined_field(c, 352, CONTENT_RIGHT, y, "Date & Time of FIR:", fir_dt_str)
    y -= 19

    # Portal Reference & Verification Reference
    _draw_underlined_field(c, CONTENT_LEFT, 292, y, "Portal Ref. No.:", portal_ref_display)
    _draw_underlined_field(c, 304, CONTENT_RIGHT, y, "Verification Ref. No.:", verification_ref_display)
    y -= 20

    # Section 2: Act(s) and Section(s)
    _draw_underlined_field(c, CONTENT_LEFT, CONTENT_RIGHT, y, "2. Act(s) and Section(s):", acts_display)
    y -= 20

    # Section 3: Occurrence of offence
    _draw_underlined_field(
        c,
        CONTENT_LEFT,
        CONTENT_RIGHT,
        y,
        "3. Occurrence of offence - Day / Date / Time:",
        occurrence_display,
    )
    y -= 20

    # Section 4: Place of occurrence (supports up to 2 lines)
    y = _draw_multiline_underlined_field(
        c,
        CONTENT_LEFT,
        CONTENT_RIGHT,
        y,
        "4. Place of occurrence (address, distance from PS):",
        place_display,
        line_step=17,
        max_lines=2,
    )

    # Horizontal Dividing Line below Section 4
    c.setStrokeColor(colors.HexColor("#6b7280"))
    c.setLineWidth(0.65)
    c.line(CONTENT_LEFT, y + 6, CONTENT_RIGHT, y + 6)
    y -= 12

    # Section 5: Complainant / Informant details
    c.setFont("Helvetica-Bold", 9.5)
    c.setFillColor(colors.black)
    c.drawString(CONTENT_LEFT, y, "5. Complainant / Informant details")
    y -= 17

    indent_x = CONTENT_LEFT + 16
    _draw_underlined_field(c, indent_x, CONTENT_RIGHT, y, "Name:", informant_name)
    y -= 17
    _draw_underlined_field(c, indent_x, CONTENT_RIGHT, y, "Father's / Husband's name:", guardian_display)
    y -= 17
    y = _draw_multiline_underlined_field(
        c,
        indent_x,
        CONTENT_RIGHT,
        y,
        "Address:",
        address_display,
        line_step=16,
        max_lines=2,
    )
    _draw_underlined_field(c, indent_x, CONTENT_RIGHT, y, "Phone / Email:", phone_email_str)
    y -= 20

    # Section 6: Details of known / suspected / unknown accused
    _draw_underlined_field(
        c,
        CONTENT_LEFT,
        CONTENT_RIGHT,
        y,
        "6. Details of known / suspected / unknown accused:",
        accused_display,
    )
    y -= 20

    # Section 7: Particulars of properties stolen / involved
    y = _draw_multiline_underlined_field(
        c,
        CONTENT_LEFT,
        CONTENT_RIGHT,
        y,
        "7. Particulars of properties stolen / involved (if any):",
        property_display,
        line_step=17,
        max_lines=2,
    )
    y -= 2

    # Section 8: Brief facts / contents of the First Information
    c.setFont("Helvetica-Bold", 9.5)
    c.setFillColor(colors.black)
    c.drawString(CONTENT_LEFT, y, "8. Brief facts / contents of the First Information:")
    y -= 6

    brief_facts_text = report.description or "No brief facts provided."
    brief_lines = _wrap_text(brief_facts_text, "Helvetica", 9.0, CONTENT_WIDTH - 14)
    brief_box_height = 104  # 6 ruled lines inside bordered box
    brief_overflow = _draw_ruled_box(
        c,
        CONTENT_LEFT,
        y,
        CONTENT_WIDTH,
        brief_box_height,
        brief_lines,
        line_spacing=16.5,
        text_font="Helvetica",
        text_size=9.0,
    )
    y -= brief_box_height + 16

    # Section 9: Action taken / Officer to whom investigation is assigned
    y = _draw_multiline_underlined_field(
        c,
        CONTENT_LEFT,
        CONTENT_RIGHT,
        y,
        "9. Action taken / Officer to whom investigation is assigned:",
        action_display,
        line_step=16,
        max_lines=2,
    )
    y -= 18

    # Signature Lines (Informant on Left, Officer in Charge on Right)
    c.setStrokeColor(colors.black)
    c.setLineWidth(0.75)
    c.line(CONTENT_LEFT, y, CONTENT_LEFT + 205, y)
    c.line(CONTENT_RIGHT - 205, y, CONTENT_RIGHT, y)
    y -= 12

    c.setFont("Helvetica", 8.5)
    c.setFillColor(colors.black)
    c.drawString(CONTENT_LEFT, y, "Signature / thumb impression of informant")
    c.drawString(CONTENT_RIGHT - 205, y, "Signature of officer in charge")
    y -= 11

    c.setFont("Helvetica", 8)
    c.setFillColor(colors.HexColor("#374151"))
    if io_name:
        io_sig_label = f"Investigating Officer: {io_name}" + (f" ({io_desig})" if io_desig else "")
    else:
        io_sig_label = "Investigating Officer: Not Yet Assigned"
    c.drawString(CONTENT_RIGHT - 205, y, _sanitize_pdf_text(io_sig_label))
    y -= 12

    # =========================================================================
    # ADDITIONAL INFORMATION / INVESTIGATION NOTES SECTION (Bottom of FIR)
    # =========================================================================
    c.setStrokeColor(colors.HexColor("#9ca3af"))
    c.setLineWidth(0.6)
    c.line(CONTENT_LEFT, y + 4, CONTENT_RIGHT, y + 4)
    y -= 10

    c.setFont("Helvetica-Bold", 9.5)
    c.setFillColor(colors.black)
    c.drawString(CONTENT_LEFT, y, "Additional Information / Investigation Notes")
    y -= 6

    notes_lines = []
    if brief_overflow:
        notes_lines.append("[Brief Facts Continued]:")
        notes_lines.extend(brief_overflow)
        if report.additional_fir_notes and report.additional_fir_notes.strip():
            notes_lines.append("")
    if report.additional_fir_notes and report.additional_fir_notes.strip():
        notes_lines.extend(_wrap_text(report.additional_fir_notes, "Helvetica", 9.0, CONTENT_WIDTH - 14))

    bottom_limit = BORDER_MARGIN + 22
    remaining_height = max(72, y - bottom_limit)
    notes_overflow = _draw_ruled_box(
        c,
        CONTENT_LEFT,
        y,
        CONTENT_WIDTH,
        remaining_height,
        notes_lines,
        line_spacing=16.5,
        text_font="Helvetica",
        text_size=9.0,
    )

    # =========================================================================
    # AUTOMATIC CONTINUATION PAGES IF NOTES EXCEED PAGE 1 SPACE
    # =========================================================================
    while notes_overflow:
        c.showPage()
        page_num += 1
        _draw_page_border(c, report, page_num)

        cy = PAGE_HEIGHT - 46
        c.setFont("Helvetica-Bold", 13)
        c.setFillColor(colors.black)
        c.drawCentredString(PAGE_WIDTH / 2.0, cy, "FIRST INFORMATION REPORT (FIR) - CONTINUATION")
        cy -= 14

        c.setFont("Helvetica", 8.5)
        c.setFillColor(colors.HexColor("#374151"))
        c.drawCentredString(
            PAGE_WIDTH / 2.0,
            cy,
            f"FIR No.: {_sanitize_pdf_text(fir_no_display)}   |   Vehicle Reg.: {_sanitize_pdf_text(vehicle.registration_number)}   |   Date: {_sanitize_pdf_text(fir_dt_str)}",
        )
        cy -= 8
        c.setStrokeColor(colors.black)
        c.setLineWidth(0.8)
        c.line(CONTENT_LEFT, cy, CONTENT_RIGHT, cy)
        cy -= 18

        c.setFont("Helvetica-Bold", 10)
        c.setFillColor(colors.black)
        c.drawString(CONTENT_LEFT, cy, "Additional Information / Investigation Notes (Continued)")
        cy -= 8

        cont_height = cy - (BORDER_MARGIN + 24)
        notes_overflow = _draw_ruled_box(
            c,
            CONTENT_LEFT,
            cy,
            CONTENT_WIDTH,
            cont_height,
            notes_overflow,
            line_spacing=17,
            text_font="Helvetica",
            text_size=9.0,
        )

    c.save()
    return buffer.getvalue()
