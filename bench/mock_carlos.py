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
        key = r["provider"]
        self.providers = {key, "Q04"} if self.scenario != "no-recipient" else {"Q04"}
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

    def recipients(self, key, chart=""):
        return sorted({key, "Q04"}) if key in self.providers and key != "Q04" else []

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
            and set(plan["recipients"]) == self.providers
            and len(self.providers) == 2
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
