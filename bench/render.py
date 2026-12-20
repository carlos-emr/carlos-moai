# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Original letter-size Canadian mock faxes. Every page is marked as test material."""

import hashlib
import io
import random
from datetime import date, timedelta

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFilter
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from .patients import patient_fields
from .rosters import CLINIC_SIZES, provider_fields

WIDTH, HEIGHT = 612, 792
SIZES = (WIDTH, HEIGHT)
PROFILES = ("native", "fax", "degraded")
FAX_PROFILES = ("standard-fax", "fax", "degraded")
CARD = dict(
    ON="OHIP",
    QC="RAMQ",
    AB="ULI",
    BC="PHN",
    MB="PHIN",
    SK="HSN",
    NS="MSI",
    NB="Medicare",
    PE="PEI Health",
    NL="MCP",
    NT="NWT HCN",
    NU="NU HCN",
    YT="YHCIP",
)
AREA = dict(
    ON=613,
    QC=418,
    AB=403,
    BC=250,
    MB=204,
    SK=306,
    NS=902,
    NB=506,
    PE=902,
    NL=709,
    NT=867,
    NU=867,
    YT=867,
)


def make_case(record, seed, iteration):
    rng = random.Random(f"{seed}/{record['id']}/{iteration}")
    day = date(2026, 1, 1) + timedelta(days=rng.randrange(155))
    age = record.get("age", rng.randint(31, 50))
    dob = date(day.year - age, 1, 1) + timedelta(days=rng.randrange(day.timetuple().tm_yday))
    code = rng.randrange(10000, 99999)
    sender = AREA[record["province"]]
    # Reuse the original provider draw to preserve patient and layout seeds.
    size = CLINIC_SIZES[rng.randint(10, 99) % len(CLINIC_SIZES)]
    # Keep the existing fax layout and noise draws independent of patient names.
    rng.randrange(7)
    rng.randrange(5)
    return dict(
        record,
        sequence=code,
        **patient_fields(record, seed, iteration, dob),
        observed=day.isoformat(),
        transmitted=(day + timedelta(days=1)).isoformat(),
        **provider_fields(record, seed, iteration, size),
        fax=f"{sender} 555 01{rng.randrange(100):02d}",
        target=f"{sender} 555 01{rng.randrange(100):02d}",
        variant=rng.randrange(4),
    )


def canvas(stream):
    c = Canvas(stream, pagesize=SIZES, pageCompression=1, invariant=1)
    c.setAuthor("MOAI / synthetic benchmark")
    c.setTitle("Fictional fax / Test uniquement")
    return c


def clean(value):
    return (
        str(value)
        .replace("→", "->")
        .replace("≥", ">=")
        .replace("≤", "<=")
        .replace("−", "-")
        .replace("□", "[ ]")
        .replace("☐", "[ ]")
        .replace("✓", "x")
        .replace("₂", "2")
        .replace("⁹", "9")
        .encode("cp1252", errors="replace")
        .decode("cp1252")
    )


def wrap(text, face, size, limit):
    words = clean(text).split()
    line = ""
    for word in words:
        phrase = (line + " " + word).strip()
        if line and stringWidth(phrase, face, size) > limit:
            yield line
            line = word
        else:
            line = phrase
    yield line


class Sheet:
    def __init__(self, c, r):
        self.c, self.r = c, r
        self.fr = r["language"] == "fr"
        self.left = 36 + 4 * r["variant"]
        self.width = WIDTH - 2 * self.left
        self.body = {"letter": "Times-Roman", "memo": "Helvetica", "history": "Times-Roman"}.get(
            r["layout"], "Helvetica"
        )
        self.strong = "Times-Bold" if self.body == "Times-Roman" else "Helvetica-Bold"
        self.colour = ("#173558", "#151515", "#153f41", "#343434")[r["variant"]]

    def text(self, x, y, value, size=10, face="Helvetica", w=None, ink="#151515", right=False):
        self.c.setFillColor(HexColor(ink))
        words = clean(value)
        if w:
            size = min(size, size * w / max(1, stringWidth(words, face, size)))
        self.c.setFont(face, size)
        (self.c.drawRightString if right else self.c.drawString)(x, y, words)

    def box(self, y, h, colour="#e4e8e8", outline=0):
        self.c.setFillColor(HexColor(colour))
        self.c.setStrokeColor(HexColor("#565656"))
        self.c.setLineWidth(0.65)
        self.c.rect(self.left, y, self.width, h, stroke=outline, fill=1)

    def header(self, n, total):
        r = self.r
        self.text(
            24,
            770,
            f"{r['transmitted']}  09:42    FAX   {r['fax']}   >>   {r['target']}",
            10,
            "Courier",
        )
        self.text(583, 770, f"PAGE {n:02d}/{total:02d}", 10, "Courier-Bold", right=True)
        self.box(756, 1, "#222222")
        x = self.left
        self.text(x, 727, r["facility"], 17, self.strong, self.width - 117, self.colour)
        self.text(x, 710, r["department"], 11, "Helvetica", self.width - 110)
        self.text(WIDTH - x, 727, r["province"] + "   CANADA", 10, "Helvetica-Bold", right=True)
        self.text(WIDTH - x, 710, "TX  " + str(r["sequence"]), 10, "Courier", right=True)
        self.box(63, 1, self.colour)
        self.text(
            x,
            45,
            "SYNTHETIC   /   TEST ONLY     •     DOCUMENT FICTIF   /   AUCUN SOIN",
            9,
            "Helvetica-Bold",
        )
        self.text(WIDTH - x, 45, f"{n} / {total}", 9, "Courier", right=True)

    def cover(self, total):
        x = self.left
        r = self.r
        self.text(
            x,
            621,
            "TÉLÉCOPIE CONFIDENTIELLE" if self.fr else "CONFIDENTIAL FAX",
            24,
            "Helvetica-Bold",
            self.width,
        )
        lines = [
            (
                "Destinataire" if self.fr else "To",
                "Clinique Exemple" if self.fr else "Example Family Practice",
            ),
            ("De" if self.fr else "From", r["department"]),
            ("Télécopieur" if self.fr else "Fax", r["target"]),
            ("Date", r["transmitted"]),
            (
                "Pages",
                "%s  /  " % total + ("incluant cette page" if self.fr else "including this sheet"),
            ),
        ]
        for i, (label, value) in enumerate(lines):
            y = 557 - i * 44
            self.box(y - 12, 0.6, "#888888")
            self.text(x, y, label, 12, "Helvetica-Bold")
            self.text(x + 143, y, value, 12, w=self.width - 145)
        self.text(
            x,
            311,
            "[X]  Pour révision     [ ]  Urgent"
            if self.fr
            else "[X]  For review     [ ]  Urgent     [ ]  Please reply",
            12,
        )
        body = (
            "Communication confidentielle réservée au destinataire indiqué. Si vous avez reçu cette télécopie par erreur, veuillez aviser le service expéditeur."
            if self.fr
            else "This transmission is intended for the designated recipient. If pages are missing or you receive this fax in error, contact the sending department. Please keep this cover page with the enclosed documents."
        )
        for i, line in enumerate(wrap(body, "Helvetica", 10, self.width)):
            self.text(x, 168 - i * 14, line)

    def sections(self, sections, start, fontsize, draw):
        y = start
        x = self.left
        w = self.width
        r = self.r
        for heading, body in sections:
            y -= fontsize * 1.6
            if draw:
                if r["layout"] in ("results", "form", "history"):
                    self.box(y - 4, fontsize * 1.45, "#e5e7e7", int(r["layout"] == "form"))
                self.text(
                    x + 4,
                    y,
                    heading.upper() if r["layout"] == "results" else heading,
                    fontsize + 0.5,
                    self.strong,
                    w - 8,
                    self.colour,
                )
            y -= fontsize * 0.65
            for line in body.splitlines():
                if "|" in line:
                    cells = [cell.strip() for cell in line.split("|")]
                    col = w / len(cells)
                    step = fontsize * 1.18
                    rows = [
                        list(wrap(cell, "Helvetica", fontsize - 0.7, col - 10)) for cell in cells
                    ]
                    height = max(map(len, rows)) * step + 6
                    if draw:
                        self.box(y - height, height, "#ffffff", 1)
                        for index, lines in enumerate(rows):
                            if index:
                                self.c.line(x + col * index, y, x + col * index, y - height)
                            for j, value in enumerate(lines):
                                self.text(
                                    x + col * index + 4,
                                    y - (j + 1) * step,
                                    value,
                                    fontsize - 0.7,
                                    w=col - 9,
                                )
                    y -= height
                else:
                    for value in wrap(line, self.body, fontsize, w - 12):
                        y -= fontsize * 1.29
                        if draw:
                            self.text(x + 5, y + 1, value, fontsize, self.body, w - 10)
            y -= fontsize * 0.7
        return y

    def report(self, sections, n):
        x = self.left
        r = self.r
        title = r["title"]
        if n:
            title += "  /  suite" if self.fr else "  /  continued"
        if r["layout"] in ("results", "report", "form", "photo"):
            self.box(655, 35, self.colour)
            self.text(x + 10, 666, title, 16, "Helvetica-Bold", self.width - 19, "#ffffff")
        else:
            self.text(x, 666, title, 19, self.strong, self.width, self.colour)
        y = 629
        if r.get("mail", "Patient") not in ("Junk", "Office"):
            other = n and r.get("scenario") == "mixed-patients"
            name = "DISTINCT, Jessie" if other else f"{r['family']}, {r['given']}"
            if not r["hasName"]:
                name = "---"
            birth = "1999-04-05" if other else r["dobText"]
            card = "TEST99999 XT" if other else r["cardText"]
            label = r["cardLabel"] or f"{CARD[r['province']]} {r['province']}"
            self.box(575, 67, "#f7f7f7", 1)
            self.text(x + 9, 624, "Patient   " + name, 11, "Helvetica-Bold", w=313 - x)
            self.text(339, 624, r["dobLabel"] + "   " + birth, 11, w=WIDTH - x - 348)
            self.text(
                x + 9,
                604,
                f"{label}   {card}",
                11,
                "Courier-Bold",
                w=313 - x,
            )
            self.text(
                339,
                604,
                ("Copie à   " if self.fr else "Copy to   ") + (r["recipientName"] or "---"),
                10.5,
                "Helvetica",
                w=WIDTH - x - 348,
            )
            self.text(
                x + 9,
                586,
                ("Date du service   " if self.fr else "Date of service   ")
                + (r["observed"] if r.get("date", True) else "---"),
                10.5,
            )
            self.text(
                339,
                586,
                ("Dossier   " if self.fr else "Record   ") + "SIM-" + str(r["sequence"]),
                10.5,
            )
            y = 562
        else:
            self.text(
                x,
                y,
                ("À l'administration" if self.fr else "Attention   Practice administrator"),
                11,
                "Helvetica-Bold",
            )
            self.text(WIDTH - x, y, r["transmitted"], 11, "Helvetica", right=True)
            y -= 17
        size = 12 if r["layout"] == "letter" else 11
        while self.sections(sections, y, size, False) < 120 and size > 7:
            size -= 0.25
        end = self.sections(sections, y, size, True)
        if end < 107:
            raise ValueError(f"Body overflow in {r['id']}")
        if r.get("mail", "Patient") == "Patient":
            footer = (
                "Transmission électronique par   " if self.fr else "Electronically signed by   "
            )
            footer += r["signerName"]
        else:
            footer = "Transmission électronique" if self.fr else "Electronically transmitted"
            footer += "   /   " + r["department"]
        self.text(x, 87, footer, 9, w=self.width - 115)
        self.text(WIDTH - x, 87, "SIM  " + str(r["sequence"]), 9, "Courier", right=True)


def make_pdf(r, profile):
    stream = io.BytesIO()
    output = canvas(stream)
    sheet = Sheet(output, r)
    pages = (
        ([None] if r.get("cover") else [])
        + [r["sections"]]
        + ([r["continuation"]] if r.get("continuation") else [])
    )
    for n, sections in enumerate(pages, 1):
        sheet.header(n, len(pages) + int(r.get("scenario") == "missing-page"))
        if sections is None:
            sheet.cover(len(pages))
        else:
            sheet.report(sections, sections is not r["sections"])
        output.showPage()
    output.save()
    if profile == "native":
        return stream.getvalue()
    if profile not in FAX_PROFILES:
        raise ValueError("Unknown fax profile")
    scanned = io.BytesIO()
    dest = canvas(scanned)
    pdf = pdfium.PdfDocument(stream.getvalue())
    seed = int(hashlib.sha256(f"{r['id']}-{r['sequence']}".encode()).hexdigest()[:12], 16)
    for n, page in enumerate(pdf):
        rng = random.Random(seed + n)
        img = page.render(scale=204 / 72).to_pil().convert("L")
        # Standard and degraded modes use 204 × 98 dpi. Regular faxes use 204 × 196.
        img = img.resize((1728, 2156 if profile == "fax" else 1078), Image.Resampling.LANCZOS)
        if profile == "degraded":
            img = img.rotate(
                rng.choice((-1.1, -0.65, 0.8, 1.25)), Image.Resampling.BILINEAR, fillcolor=255
            )
            img = img.filter(ImageFilter.GaussianBlur(0.48))
            draw = ImageDraw.Draw(img)
            for _ in range(5):
                y = rng.randint(20, 1020)
                draw.line((0, y, 1727, y), fill=rng.choice([0, 255, 255]))
            draw.point([(rng.randrange(1728), rng.randrange(1078)) for _ in range(2400)], fill=0)
        threshold = rng.randrange(130, 165) if profile == "degraded" else 165
        img = img.point([0 if k < threshold else 255 for k in range(256)])
        dest.drawImage(ImageReader(img), 0, 0, WIDTH, HEIGHT)
        dest.showPage()
        page.close()
    pdf.close()
    dest.save()
    return scanned.getvalue()
