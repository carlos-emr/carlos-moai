"""One synthetic CARLOS worklist per test. No transport or clinic database."""

from moai.evaluation import CATEGORIES

from .render import CARD


class MockCarlos:
    complete_domain = True

    def patients_for(self, subject):
        return self.patients

    def __init__(self, r, content):
        self.data = content
        self.revision = 1
        self.receipts = {}
        self.scenario = r.get("scenario", "")
        self.owners = []
        self.roster = r["roster"]
        self.primary = r["primary"]
        self.providers = {p["providerNo"] for p in self.roster}
        self.received_before = self.scenario == "duplicate"
        p = dict(
            firstName=r["given"],
            lastName=r["family"],
            birthDate=r["birth"],
            hcType=r["province"],
            hin=r["card"],
            ver="XT",
            demographicNo=r["chart"],
            patientStatus="IN" if self.scenario == "inactive" else "AC",
        )
        self.patients = [
            p,
            dict(p, hin="TEST00001", lastName="NEARMATCH", demographicNo="9999901"),
        ]
        if self.scenario == "ambiguous":
            self.patients.append(dict(p, demographicNo="9999902"))
        if self.scenario == "unknown-patient" or r.get("mail") in ("Junk", "Office"):
            self.patients = self.patients[1:]
        assert r["province"] in CARD

    def list_types(self):
        return list(CATEGORIES)

    def stored(self):
        return self.revision, self.data

    def provider_directory(self, chart):
        if not any(p["demographicNo"] == chart for p in self.patients):
            return [], ""
        return self.roster, self.primary

    def file(self, operation, version, plan):
        if operation in self.receipts:
            return self.receipts[operation]
        if self.scenario == "stale":
            self.revision += 1
        valid = (
            version == self.revision
            and not self.owners
            and not self.received_before
            and plan["action"] == "File"
            and not plan["holds"]
            and plan["type"] in self.list_types()
            # Emulate the server's permissions. Only the scorer knows the
            # intended recipient, so a wrong but valid route remains visible.
            and self.primary in plan["recipients"]
            and set(plan["recipients"]) <= self.providers
            and sum(
                p["patientStatus"] == "AC"
                for p in self.patients
                if p["demographicNo"] == plan["chart"]
            )
            == 1
        )
        if not valid:
            return None
        self.owners.append(plan["chart"])
        self.revision += 1
        self.receipts[operation] = {
            k: plan[k] for k in ("chart", "type", "date", "recipients", "queue")
        }
        if self.scenario == "lost-response":
            raise TimeoutError
        return self.receipts[operation]

    def filing_details(self, operation):
        return self.receipts.get(operation)
