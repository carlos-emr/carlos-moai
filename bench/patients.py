# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Deterministic fictional patient charts and their appearances on Canadian faxes."""

import random
from datetime import date, timedelta
from functools import lru_cache
from itertools import product

from .rosters import CLINIC_SIZES, clinic

GIVEN = (
    "Alex Robin Sam Ari Jo Charlie Dominique Léa Julien Isabelle Priya Ravi Daniel Amira "
    "Rosa Antoine Louis Amélie Ana Caleb Matteo Mina Farah Anne-Marie Evelyn Zara David "
    "Émilie Lucas Elijah Keira Hana Nadia Gabriel Kiana Logan Aiden Sophie Louise Karen "
    "Jordan Morgan Taylor Jamie Sasha Jesse Casey Lee Quinn Remy Avery Reese Blair Cameron "
    "Parker Shay Noel Frankie Jules Riley Andrea Terry Drew Renée Nico Jackie Sydney"
).split()
FAMILY = (
    "Roy Tremblay Patel Nguyen Li Chen Nguyen-Dubois Garcia Smith Wilson Wang Singh Martin "
    "Ali Taylor Johnson Gagnon Murphy O'Neil Lewis Singh-Jones Wong Thompson Miller White "
    "MacLean Brown Khan Scott Thomas Jones Émond Caron Bernard Kim Jackson Adams Clarke "
    "Campbell Olsen Kapoor Ahmed Moore Harris Fischer Leduc Rahman Dubé Graham Morris "
    "Thomas-Lavoie Robinson Santos Fraser Young Royer Kaur Wright Bennett Robinson-Wu"
).split() + ["van Dijk", "de Sousa", "St-Pierre"]
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
LABELS = {
    "ON": ("OHIP ON", "HIN ON", "OHIP"),
    "BC": ("PHN BC", "BC PHN", "Personal Health Number BC"),
}


def synthetic_number(province, serial, variant=0):
    """Use non-issuable test values. Numeric fixtures deliberately fail both checks."""
    if province not in LABELS:
        return f"TEST{serial:04}{variant}"
    prefix = (
        f"000{serial:04}{serial % 97:02}" if province == "ON" else f"9000{serial:04}{serial % 7}"
    )
    digits = [int(x) for x in prefix]
    luhn = sum(sum(map(int, str(d * (2 - i % 2)))) for i, d in enumerate(digits))
    bc = sum(d * w for d, w in zip(digits, (0, 2, 4, 8, 5, 10, 9, 7, 3), strict=True))
    invalid = [str(i) for i in range(10) if (luhn + i) % 10 and (bc + i) % 11]
    return prefix + invalid[(serial + variant) % len(invalid)]


@lru_cache(maxsize=8)
def _assignments(seed, iteration):
    from .cases import corpus

    keys = sorted(corpus())
    rng = random.Random(f"patients/{seed}/{iteration}")
    # Allocate independent identifiers without replacement. Neither is the fax sequence.
    serials = rng.sample(range(1000, 7000), len(keys))
    charts = rng.sample(range(1000000, 2000000), len(keys))
    names = rng.sample(list(product(GIVEN, FAMILY)), len(keys))
    return dict(zip(keys, zip(serials, charts, names, strict=True), strict=True))


def _printed_fields(record, seed, iteration):
    key = record["id"]
    rng = random.Random(f"fax-fields/{seed}/{key}/{iteration}")
    clinical = record.get("mail", "Patient") == "Patient"
    safe = key.startswith("safe")
    has_hin = (
        clinical and record.get("scenario") != "missing-card" and (safe or rng.random() >= 0.04)
    )
    has_dob = clinical and (safe or not has_hin or rng.random() >= 0.17)
    return rng, has_hin, has_dob


@lru_cache(maxsize=8)
def _missing_names(seed, iteration):
    """Select examples with and without a birth date, leaving other fax fields intact."""
    from .cases import corpus

    choices = {(p, dob): [] for p in ("ON", "BC") for dob in (True, False)}
    for key, record in corpus().items():
        if record["province"] in LABELS and not key.startswith("safe"):
            _, hin, dob = _printed_fields(record, seed, iteration)
            if hin:
                choices[record["province"], dob].append(key)
    rng = random.Random(f"name-print/{seed}/{iteration}")
    omitted = set()
    for (_, dob), keys in choices.items():
        omitted.update(rng.sample(sorted(keys), min(len(keys), 3 if dob else 2)))
    return omitted


def patient_fields(record, seed, iteration, dob):
    key, province = record["id"], record["province"]
    serial, chart, (given, family) = _assignments(seed, iteration)[key]
    rng, has_hin, has_dob = _printed_fields(record, seed, iteration)
    card = synthetic_number(province, serial)
    version = "XT"
    if province == "ON":
        version = "".join(rng.choices("ABCDEFGHJKLMNPRSTUVWXYZ", k=2))
    elif province == "BC":
        version = ""
    label = rng.choice(LABELS[province]) if province in LABELS else ""
    display = card
    if province in LABELS:
        display = rng.choice(("", "-", " ")).join((card[:4], card[4:7], card[7:]))
    french = record["language"] == "fr"
    dob_label = rng.choice(
        ("Naissance", "Date de naissance") if french else ("DOB", "Date of birth")
    )
    date_forms = [dob.isoformat(), dob.strftime("%Y/%m/%d")]
    if not french:
        date_forms.append(f"{dob.day:02} {MONTHS[dob.month - 1]} {dob.year}")
    return dict(
        seed=seed,
        iteration=iteration,
        given=given,
        family=family,
        chart=str(chart),
        birth=dob.isoformat(),
        card=card,
        version=version,
        hasName=record.get("mail", "Patient") == "Patient"
        and key not in _missing_names(seed, iteration),
        hasHin=has_hin,
        hasDob=has_dob,
        dobLabel=dob_label,
        dobText=rng.choice(date_forms) if has_dob else "---",
        cardLabel=label,
        cardText=" ".join((display, version)).strip() if has_hin else "---",
    )


@lru_cache(maxsize=8)
def _directories(seed, iteration):
    """Build every clinic from the full collection, even for a quick or single-case run."""
    from .cases import corpus
    from .render import make_case

    assignments = _assignments(seed, iteration)
    occupied = {chart for _, chart, _ in assignments.values()}
    used_names = {name for _, _, name in assignments.values()}
    names = [name for name in product(GIVEN, FAMILY) if name not in used_names]
    rng = random.Random(f"charts/{seed}/{iteration}")

    def chart_id():
        while (chart := rng.randrange(1000000, 2000000)) in occupied:
            continue
        occupied.add(chart)
        return str(chart)

    groups = {size: [] for size in CLINIC_SIZES}
    for record in corpus().values():
        if record.get("mail", "Patient") != "Patient":
            continue
        r = make_case(record, seed, iteration)
        charts = groups[len(r["roster"])]
        scenario = r.get("scenario")
        serial = assignments[r["id"]][0]
        p = dict(
            demographicNo=r["chart"],
            firstName=r["given"],
            lastName=r["family"],
            birthDate=r["birth"],
            hcType=r["province"],
            hin=r["card"],
            ver=r["version"],
            providerNo=r["primary"],
            patientStatus="IN" if scenario == "inactive" else "AC",
        )
        if scenario != "unknown-patient":
            charts.append(p)
        if scenario == "ambiguous":
            charts.append(dict(p, demographicNo=chart_id()))
        if scenario == "mixed-patients":
            charts.append(
                dict(
                    p,
                    demographicNo=chart_id(),
                    firstName="Jessie",
                    lastName="DISTINCT",
                    birthDate="1999-04-05",
                    hin="TEST99999",
                )
            )

        # Near neighbours share one strong signal and differ in the last HIN digit.
        charts.append(
            dict(
                p,
                demographicNo=chart_id(),
                hin=synthetic_number(r["province"], serial, 1),
                birthDate=(date.fromisoformat(r["birth"]) - timedelta(days=1)).isoformat(),
            )
        )
        alternate = next(g for g in GIVEN if (g, p["lastName"]) not in used_names)
        used_names.add((alternate, p["lastName"]))
        charts.append(
            dict(
                p,
                demographicNo=chart_id(),
                hin=synthetic_number(r["province"], serial, 2),
                firstName=alternate,
            )
        )

    # Add unrelated active and inactive charts and shuffle away insertion order.
    for index, (size, charts) in enumerate(groups.items()):
        roster = clinic(seed, size)
        start = 7000 + 400 * index
        for serial in range(start, start + 400):
            given, family = rng.choice(names)
            province = rng.choice(("ON", "BC"))
            charts.append(
                dict(
                    demographicNo=chart_id(),
                    firstName=given,
                    lastName=family,
                    birthDate=(date(1940, 1, 1) + timedelta(days=rng.randrange(31000))).isoformat(),
                    hcType=province,
                    hin=synthetic_number(province, serial),
                    ver=rng.choice(("AS", "LB", "CJ", "DV")) if province == "ON" else "",
                    providerNo=rng.choice(roster)["providerNo"],
                    patientStatus="AC" if rng.random() > 0.08 else "IN",
                )
            )
        rng.shuffle(charts)
    return groups


def directory(seed, iteration, size):
    """A private copy keeps one simulated worklist from mutating the shared fixtures."""
    return [p.copy() for p in _directories(seed, iteration)[size]]
