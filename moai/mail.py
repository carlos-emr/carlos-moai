# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Classify non-chart mail independently of the clinic's chart document types."""

import re
import unicodedata

JUNK = (
    "sales demonstration",
    "introductory offer",
    "contact our sales",
    "lease terms",
    "book your space",
    "trial period",
    "ask for a quote",
    "request a quote",
    "price list",
    "order form enclosed",
    "no obligation",
    "volume pricing",
    "monthly rate",
    "trade-in",
    "join our team",
    "open house",
    "free quote",
    "buy now",
    "bundle price",
    "publicitaire",
    "offre de lancement",
    "recrutement",
    "prime de recommandation",
    "inscription gratuite",
    "salon professionnel",
    "sales",
    "commercial",
    "leasing",
    "commercial lease",
    "office space",
    "sublease",
    "promotions",
    "marketing",
    "financing",
    "business loan",
    "lending",
    "purchase price",
    "prices",
    "rates start",
    "exclusive",
    "sponsors",
    "sponsorship",
    "conference registration",
    "exhibitor",
    "sponsorship opportunities",
    "new customers",
    "new clients",
    "referral bonus",
    "trial offer",
    "free consultation",
    "promotional samples",
    "sales team",
    "taxes extra",
    "shipping included",
    "freight included",
    "commandez",
    "sans frais",
    "abonnements",
    "location de bureaux",
    "offre",
    "commandites",
    "nouveaux produits",
    "exposants",
    "devis gratuit",
    "commerciale",
    "product demonstration",
    "product demonstrations",
    "first order",
    "qualifying purchase",
    "catalogue",
    "complimentary",
    "booth",
    "free shipping",
    "enrol today",
    "registration fee",
    "product demo",
    "reseller",
    "bulk orders",
    "recruitment",
    "locum",
    "apply now",
    "business opportunity",
    "discount",
    "sale ends",
    "early bird",
    "wholesale",
    "limited time",
    "special offer",
    "sales representative",
    "advertising",
    "sponsored",
    "order today",
    "register today",
    "free trial",
    "free sample",
    "reserve your booth",
    "locum opportunity",
    "leasing opportunities",
    "space for lease",
    "now leasing",
    "now hiring",
    "apply today",
    "for lease",
    "trade show",
    "book a demo",
    "showroom",
    "pricing offer",
    "clearance sale",
    "half price",
    "save up to",
    "promo code",
    "order now",
    "complimentary consultation",
    "get a quote",
    "bulk pricing",
    "group rates",
    "rabais",
    "profitez",
    "promotion",
    "offre exclusive",
    "a louer",
    "inscrivez-vous",
    "prix reduit",
    "advertisement",
    "promotional offer",
    "vendor bulletin",
    "limited time offer",
    "special pricing",
    "unsubscribe",
    "remove from our fax list",
    "fax marketing",
    "promotional pricing",
    "exclusive discount",
    "request a free quote",
    "offre promotionnelle",
    "offre speciale",
    "desabonner",
    "publicite",
    "early bird pricing",
    "discount code",
    "complimentary sales demonstration",
    "sponsored invitation",
    "buy one get one",
    "prix promotionnel",
)
OFFICE = (
    "staff orientation",
    "meeting room",
    "cycle count",
    "shipment",
    "courier",
    "maintenance",
    "rotation",
    "internal memo",
    "service notice",
    "service update",
    "meeting minutes",
    "regional dispatch",
    "power interruption",
    "after-hours coverage",
    "building access",
    "parking",
    "fax queue",
    "network update",
    "returned mail",
    "equipment service",
    "duty roster",
    "delivery schedule",
    "revised form",
    "batch processing",
    "mailroom",
    "property management",
    "regional operations",
    "secure collection",
    "aggregate",
    "mail delivery",
    "room booking",
    "interpreter scheduling",
    "supply chain",
    "calibration",
    "soutien technique",
    "essai de telecopie",
    "compte rendu du comite",
    "mise hors service",
    "wrong fax number",
    "delivery failure",
    "transmission failure",
    "fax error",
    "technical support",
    "building inspection",
    "changement de local",
    "fire inspection",
    "switchboard",
    "service call",
    "new fax number",
    "packing slip",
    "office hours",
    "inventory",
    "network interruption",
    "service disruption",
    "weather closure",
    "clinic hours",
    "power outage",
    "building maintenance",
    "courier schedule",
    "holiday schedule",
    "change of address",
    "revised hours",
    "fax test",
    "office supplies",
    "service advisory",
    "horaire",
    "jours feries",
    "changement d'adresse",
    "wrong number",
    "transmission failed",
    "fax delivery failure",
    "test transmission",
    "fax test page",
    "fax number change",
    "service interruption",
    "holiday hours",
    "maintenance notice",
    "office relocation",
    "misdirected fax",
    "clinic closure",
    "equipment service",
    "changement de numero",
    "echec de transmission",
    "avis de fermeture",
    "wrong destination",
    "courrier administratif",
)
PATIENT = (
    "date of birth",
    "dob",
    "date de naissance",
    "patient name",
    "health card",
    "clinical history",
    "specimen collected",
    "clinical indication",
    "nom du patient",
    "patient id",
    "date of service",
    "observation date",
    "study date",
    "accession number",
    "patient",
    "phn",
    "ohip",
    "ramq",
    "mrn",
    "impression",
    "diagnosis",
    "demographic no",
    "medication review",
    "specimen",
    "clinical findings",
)


def fold(text):
    return "".join(
        c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c)
    )


def find(pages, phrases):
    for n, body in enumerate(pages, 1):
        for phrase in phrases:
            if re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", body):
                return n, phrase
    return None


def classify(visible):
    pages = [fold(page) for page in visible]
    promotion = find(pages, JUNK)
    office = find(pages, OFFICE)
    if not (promotion or office):
        return "", None
    if find(pages, PATIENT) or (promotion and office) or any(not page for page in pages):
        return "Uncertain", promotion or office
    return ("Junk" if promotion else "Office"), promotion or office


# The first decision concerns patient relevance, including patient-specific forms
# and requests that aren't completed clinical reports.
IDENTIFIERS = re.compile(
    r"\b(?:dob|naissance|date of birth|birth date|personal health number|bc services card|health card|ohip|ramq|date of service|date du service|study date|patient (?:name|id)|phn|mrn|hin|observation date)\b"
    r"|(?:^|\n)patient\s+[^\n,]{1,60},"
)
CLINICAL = re.compile(
    r"\b(?:specimen|diagnosis|clinical findings|impression|prescription|biopsy|radiology report|consultation report|laboratory results|rapport de consultation|resultats de laboratoire)\b"
)


def triage(pages):
    """Inspect the whole fax before assigning a route. Never discard a page."""
    bodies = [fold(p["text"]) for p in pages]
    promo = find(bodies, JUNK)
    admin = find(bodies, OFFICE)
    identified = any(IDENTIFIERS.search(body) for body in bodies)
    medical = any(CLINICAL.search(body) for body in bodies)
    if any(not body.strip() for body in bodies) or (promo and (admin or identified or medical)):
        return "Uncertain", promo or admin
    if identified or medical:
        if admin and (not identified or not IDENTIFIERS.search(bodies[admin[0] - 1])):
            return "Uncertain", admin
        return "Patient", None
    if (promo or admin) and find(bodies, PATIENT):
        return "Uncertain", promo or admin
    if promo:
        return "Junk", promo
    if admin:
        return "Office", admin
    return "Uncertain", None
