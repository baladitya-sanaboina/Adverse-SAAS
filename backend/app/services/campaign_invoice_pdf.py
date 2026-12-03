"""A creator's own invoice for one campaign (owner request 2026-12-03), laid out like the owner's
sample: INVOICE, date and campaign code, FROM (the creator), BILLED TO (the agency or brand), the
service table, total payable, payment details and AUTHORIZED BY. Nothing about Adverse appears on
it: it is the creator's invoice, not the agency's."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from html import escape
from io import BytesIO
from typing import TYPE_CHECKING

from reportlab.lib import colors  # type: ignore[import-untyped]
from reportlab.lib.enums import TA_CENTER, TA_RIGHT  # type: ignore[import-untyped]
from reportlab.lib.pagesizes import A4  # type: ignore[import-untyped]
from reportlab.lib.styles import ParagraphStyle  # type: ignore[import-untyped]
from reportlab.lib.units import mm  # type: ignore[import-untyped]
from reportlab.platypus import (  # type: ignore[import-untyped]
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

if TYPE_CHECKING:
    from app.services.campaign_service import CampaignOut, CreatorProfileOut

SLATE = colors.HexColor("#334155")
INK = colors.HexColor("#1F2937")
LINE = colors.HexColor("#E5E7EB")
HEAD = colors.HexColor("#F1F3F5")


def indian(amount: Decimal) -> str:
    """85000 -> 85,000; 125000.5 -> 1,25,000.50 (Indian grouping, paise only when present)."""
    value = Decimal(amount).quantize(Decimal("0.01"))
    whole, _, paise = f"{value:.2f}".partition(".")
    negative = whole.startswith("-")
    whole = whole.lstrip("-")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups: list[str] = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join([*groups, tail])
    text = whole if paise == "00" else f"{whole}.{paise}"
    return f"-{text}" if negative else text


def _style(name: str, **values: object) -> ParagraphStyle:
    base: dict[str, object] = {
        "fontName": "Helvetica",
        "fontSize": 9.5,
        "leading": 13.5,
        "textColor": INK,
    }
    base.update(values)
    return ParagraphStyle(name, **base)


TITLE = _style(
    "title",
    fontName="Helvetica-Bold",
    fontSize=24,
    leading=30,
    textColor=SLATE,
    alignment=TA_CENTER,
)
HEADING = _style(
    "heading", fontName="Helvetica-Bold", fontSize=14, leading=18, textColor=SLATE, spaceBefore=10
)
BODY = _style("body")
BOLD = _style("bold", fontName="Helvetica-Bold")
CELL_HEAD = _style("cellhead", fontName="Helvetica-Bold", textColor=SLATE)
RIGHT = _style("right", alignment=TA_RIGHT)
RIGHT_BOLD = _style("rightbold", fontName="Helvetica-Bold", alignment=TA_RIGHT)


def _p(text: str, style: ParagraphStyle = BODY) -> Paragraph:
    return Paragraph(text, style)


def _labelled(label: str, value: str | None) -> Paragraph | None:
    if not value:
        return None
    return _p(f"<b>{escape(label)}:</b> {escape(value)}")


def render_campaign_invoice(
    campaign: CampaignOut, profile: CreatorProfileOut, today: date
) -> bytes:
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Invoice {campaign.code or campaign.brand}",
        author=profile.name or "",
    )
    story: list[object] = [_p("INVOICE", TITLE), Spacer(1, 8)]

    issued = campaign.invoice_date or today
    story.append(_p(f"<b>Date:</b>&nbsp;&nbsp;{issued.day} {issued:%B %Y}"))
    if campaign.code:
        story.append(_p(f"<b>Campaign Code:</b> {escape(campaign.code)}"))

    # FROM: the creator.
    story.append(_p("FROM", HEADING))
    story.append(_p(escape(profile.name or ""), BOLD))
    for line in (
        escape(profile.title) if profile.title else None,
        f"Instagram: {escape(profile.instagram)}" if profile.instagram else None,
        f"Email: {escape(profile.email)}" if profile.email else None,
        f"Phone: {escape(profile.phone)}" if profile.phone else None,
        f"<b>PAN:</b> {escape(profile.pan)}" if profile.pan else None,
    ):
        if line:
            story.append(_p(line))

    # BILLED TO: the agency or brand.
    story.append(_p("BILLED TO", HEADING))
    billed = [
        _labelled("Agency Name", campaign.agency_name or campaign.brand),
        _labelled("GSTIN", campaign.agency_gstin),
    ]
    story.extend(item for item in billed if item is not None)
    if campaign.agency_address:
        lines = [
            escape(part.strip()) for part in campaign.agency_address.splitlines() if part.strip()
        ]
        story.append(_p("<b>Address:</b> " + "<br/>".join(lines)))
    story.append(Spacer(1, 14))

    # The service.
    description = campaign.deliverables or campaign.title or f"Media cost for {campaign.brand}"
    rows = [
        [
            _p("Service Description", CELL_HEAD),
            _p("Platform", CELL_HEAD),
            _p("Amount (INR)", CELL_HEAD),
        ],
        [_p(escape(description)), _p(escape(campaign.platform)), _p(indian(campaign.amount))],
    ]
    if campaign.gst_percent:
        rows.append(
            [
                _p(f"GST @ {Decimal(campaign.gst_percent).normalize():f}%"),
                _p(""),
                _p(indian(campaign.gst_amount)),
            ]
        )
    table = Table(rows, colWidths=[78 * mm, 46 * mm, 46 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), HEAD),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("LINEBELOW", (0, -1), (-1, -1), 0.5, LINE),
            ]
        )
    )
    story.extend([table, Spacer(1, 8)])

    if campaign.gst_percent:
        payable = f"INR {indian(campaign.total)} (incl. GST)"
    else:
        payable = f"INR {indian(campaign.amount)} + GST (if applicable)"
    total = Table(
        [[_p("<b>Total Payable</b><br/><b>" + payable + "</b>"), _p("INR", RIGHT_BOLD)]],
        colWidths=[130 * mm, 40 * mm],
    )
    total.setStyle(
        TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)])
    )
    story.append(total)

    # PAYMENT DETAILS
    bank = [
        ("Account Holder Name:", profile.account_holder or profile.name),
        ("Account Number:", profile.account_number),
        ("IFSC Code:", profile.ifsc),
        ("Bank Name:", profile.bank_name),
    ]
    filled = [(label, value) for label, value in bank if value]
    if filled:
        story.append(_p("PAYMENT DETAILS", HEADING))
        details = Table(
            [[_p(label, BOLD), _p(escape(value or ""))] for label, value in filled],
            colWidths=[85 * mm, 85 * mm],
        )
        details.setStyle(
            TableStyle(
                [
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("TOPPADDING", (0, 0), (-1, -1), 2),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ]
            )
        )
        story.append(details)

    # AUTHORIZED BY
    story.append(_p("AUTHORIZED BY", HEADING))
    story.append(_p(escape(profile.name or "")))
    if profile.title:
        story.append(_p(escape(profile.title)))

    document.build(story)
    return buffer.getvalue()
