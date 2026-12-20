# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Fictional provider directories and recipient fields for the Canadian fax benchmark."""

import random
import unicodedata

CLINIC_SIZES = (15, 25, 40, 60, 100)

# A unique initial or an accent-folded name still needs staff verification.
# Only the directory's literal full names and approved aliases justify a route.
ROUTABLE = {"full", "surname-first", "alias"}

# Every clinic includes two shared-initial pairs, bilingual aliases and close
# surnames. The other physicians vary by clinic, independently of the fax.
CORE = (
    "Maya Chen",
    "Michael Chen",
    "Émilie Roy",
    "Éric Roy",
    "Katherine Patel",
    "François Gagnon",
    "Sarah MacDonald",
    "Sara McDonald",
)
ALIASES = {"Katherine Patel": "Kate Patel", "François Gagnon": "Francis Gagnon"}
PHYSICIANS = (
    "Noémie Bérubé",
    "Liam O'Connor",
    "Sonia Dhillon",
    "André Lévesque",
    "Aisha Hassan",
    "Tara Wilson",
    "Graham Fraser",
    "Alexandra Bélanger",
    "Jacques Landry",
    "Samira Rahman",
    "Emily Wong",
    "Gabriel Côté",
    "Sophie Deschênes",
    "Evan Campbell",
    "Marc-André Fortin",
    "Ravi Sharma",
    "Claire Bouchard",
    "Sébastien Pelletier",
    "Grace Liu",
    "Isabelle Gauthier",
    "Caroline Beaulieu",
    "Omar Khalil",
    "Jaspreet Gill",
    "Eric Novak",
    "Joëlle Leduc",
    "Danielle Simard",
    "Lucas Pereira",
    "Julia Kim",
    "Chantal Beaudoin",
    "Javier Morales",
    "Tina Ho",
    "Amira Hussein",
    "Cameron Wright",
    "Jason Park",
    "Amélie Lapointe",
    "Adam Murphy",
    "Layla Ibrahim",
    "Renée Marchand",
    "Jean-Paul Tremblay",
    "Andrew Lee",
    "Manpreet Singh",
    "Sabrina Taylor",
    "Véronique Dubois",
    "Kiran Kaur",
    "Vanessa Young",
    "Olivier Caron",
    "Nicole Anderson",
    "Kwame Mensah",
    "Linh Nguyen",
    "Martin Dufour",
    "Anita Desai",
    "Megan Martin",
    "Aidan MacNeil",
    "Peter van Dijk",
    "Sharon Leung",
    "Diane Thomas",
    "Jérôme Cloutier",
    "Noah Cohen",
    "Emma O'Brien",
    "Amina Ahmed",
    "Hannah Stewart",
    "Diego Santos",
    "Leila Haddad",
    "Thomas Bennett",
    "Vincent Lam",
    "Keira Walsh",
    "Priya Joshi",
    "Youssef Nassar",
    "Anne-Marie Giroux",
    "Christian Dubé",
    "Kevin Zhang",
    "Mira Kapoor",
    "Linda Choi",
    "Mélanie Paquet",
    "Steven Tran",
    "Chinwe Okafor",
    "Fatima Khan",
    "Victor Chan",
    "Farah Ali",
    "Julian Scott",
    "Benoît Lacroix",
    "Jordan Peters",
    "Nadia Habib",
    "Mei Tan",
    "Ariane Bergeron",
    "Alice Brown",
    "Helen Li",
    "Mathieu Girard",
    "Louise Fontaine",
    "Tanya King",
    "Brandon White",
    "James Mitchell",
)


def clinic(seed, size):
    """An unordered roster, with stable synthetic local IDs unrelated to routing."""
    rng = random.Random(f"clinic/{seed}/{size}")
    names = [*CORE, *rng.sample(PHYSICIANS, size - len(CORE))]
    rng.shuffle(names)
    roster = []
    for name, number in zip(names, rng.sample(range(1000, 9999), size), strict=True):
        first, last = name.split(" ", 1)
        roster.append(
            {
                "providerNo": str(number),
                "firstName": first,
                "lastName": last,
                "aliases": [ALIASES[name]] if name in ALIASES else [],
            }
        )
    return roster


def full_name(person):
    return f"{person['firstName']} {person['lastName']}"


def recipient_case(record, rng):
    if record.get("mail", "Patient") != "Patient":
        return "nonclinical"
    if record.get("scenario") == "no-recipient":
        return "missing"
    # Isolate existing safety tests from new provider-specific stress cases.
    if record["id"].startswith("safe"):
        return "full"
    return rng.choices(
        (
            "full",
            "surname-first",
            "alias",
            "unaccented",
            "initial",
            "ambiguous",
            "external",
            "missing",
        ),
        weights=(64, 9, 5, 5, 4, 5, 5, 3),
    )[0]


def provider_fields(record, seed, iteration, size):
    roster = clinic(seed, size)
    rng = random.Random(f"recipient/{seed}/{record['id']}/{iteration}")
    case = recipient_case(record, rng)
    title = "Dr " if record["language"] == "fr" else "Dr. "
    if case == "alias":
        target = rng.choice([p for p in roster if p["aliases"]])
        name = target["aliases"][0]
    elif case == "unaccented":
        target = rng.choice([p for p in roster if not full_name(p).isascii()])
        name = unicodedata.normalize("NFD", full_name(target)).encode("ascii", "ignore").decode()
    elif case in ("ambiguous", "initial"):
        shared = case == "ambiguous"
        target = rng.choice([p for p in roster if (p["lastName"] in ("Chen", "Roy")) == shared])
        name = f"{target['firstName'][0]}. {target['lastName']}"
    elif case == "external":
        target = None
        # Include plausible but incorrect fuzzy matches to active physicians.
        name = rng.choice(("Mara Chen", "Émile Roy", "Catherine McKay", "Jules Poirier"))
    elif case in ("missing", "nonclinical"):
        target = None
        name = ""
    else:
        target = rng.choice(roster)
        name = full_name(target)
        if case == "surname-first":
            name = f"{target['lastName'].upper()}, {target['firstName']}"

    # A valid roster member also signs the report. Never route by the signature.
    others = [p for p in roster if not target or p["lastName"] != target["lastName"]]
    primary, signer = rng.sample(others, 2)
    return {
        "roster": roster,
        "provider": target["providerNo"] if case in ROUTABLE else "",
        "expectedCandidate": target["providerNo"]
        if case in ROUTABLE | {"initial", "unaccented"}
        else "",
        "primary": primary["providerNo"],
        "providerCase": case,
        "recipientName": title + name if name else "",
        "signerName": title + full_name(signer),
    }
