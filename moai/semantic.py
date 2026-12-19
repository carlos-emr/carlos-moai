"""Local multilingual purpose classification by nearest label description."""

import hashlib
import json
from functools import lru_cache
from pathlib import Path

# These are label definitions, independent of evaluation documents or staff decisions.
DEFINITIONS = {
    "lab": (
        "Clinical laboratory medicine. Test result units interval. Biochemistry, report and comments.",
        "Immunology laboratory. Serology, virology, blood, PCR tests, specimen analysis and interpretation.",
        "Laboratory results. Blood test or urine specimen. Measured values, units and reference ranges. Chemistry, hematology, microbiology or serology report.",
        "Laboratoire. Analyses de sang, résultats de biochimie ou microbiologie, valeurs et intervalles de référence.",
    ),
    "consult": (
        "Consultation letter. Specialist assessment. History and examination. Opinion and plan for treatment.",
        "Medical clinic follow-up. Clinical update, assessment and recommendations.",
        "Specialist consultation. Clinical question, specialist response, impression and follow-up advice.",
        "Specialist returning clinical advice. Reason for referral, history, assessment, opinion and recommendations to the family doctor.",
        "Specialist clinic visit. Outpatient follow up letter, findings and plan after consultation.",
        "Rapport de consultation médicale. Évaluation par un spécialiste, avis, recommandations et suivi en clinique.",
    ),
    "radiology": (
        "Medical imaging. Indication, procedure, comparison, findings, report and conclusion.",
        "Diagnostic imaging report. Radiology exam, clinical history, technique, findings and impression.",
        "Radiograph, CT, ultrasound, mammography or MRI findings, comparison and conclusion.",
        "Imagerie médicale. Rapport de radiologie, radiographie ou échographie. Indication, technique, résultats et conclusion.",
    ),
    "pathology": (
        "Anatomic pathology laboratory report. Clinical history, gross description, diagnosis and microscopic findings.",
        "Surgical pathology, histology, biopsy or cytology results. Specimen site, microscopic description and final tissue diagnosis.",
        "Anatomopathologie. Diagnostic final, biopsie, examen microscopique et cytologie.",
    ),
    "pharmacy": (
        "Community pharmacy. Prescription renewal or clarification, medication review, dispensing and refill request.",
        "Pharmacie. Demande de renouvellement, modification, précision de l'ordonnance ou revue des médicaments.",
    ),
    "hospital": (
        "Hospital admission, discharge summary, emergency department visit or transfer to another unit.",
        "Surgery operative note, procedure, nursing progress notes and discharge instructions.",
        "Hôpital. Résumé de séjour, sommaire de congé, note opératoire ou visite aux urgences.",
    ),
    "appointment": (
        "Patient appointment notification, booking confirmation, scheduling, cancellation or missed visit.",
        "Avis de rendez-vous, réservation, horaire et confirmation de visite.",
    ),
    "insurance": (
        "Insurance company, claim for benefits or disability, prior authorization and drug coverage forms, work injury compensation.",
        "Régime d'assurance, invalidité, prestations, remboursement et autorisation de médicament.",
    ),
    "legal": (
        "Lawyer requesting patient information, legal proceedings or court demand, subpoena and disclosure of medical records.",
        "Cabinet d'avocats. Demande de dossier médical pour une procédure judiciaire, tribunal ou assignation.",
    ),
    "photo": (
        "Clinical photographs, patient photo, skin lesion or wound images for the medical record.",
        "Photographie clinique de la peau ou d'une plaie.",
    ),
    "oldchart": (
        "Copies of previous medical records, historical chart, transfer of care documents from a former practice.",
        "Transfert du dossier médical antérieur, copie de notes et antécédents.",
    ),
    "referral": (
        "Referral request for specialist assessment. Please see this patient. Request, triage or referral intake form.",
        "Demande de consultation, orientation vers un spécialiste, formulaire de référence.",
    ),
    "requisition": (
        "Requisition, new test order, requested imaging exam or lab tests to be scheduled.",
        "Demande d'examen à effectuer, requête d'imagerie ou prescription d'analyses.",
    ),
    "junk": (
        "Unsolicited sales fax. Advertising products or services to the medical practice. Promotional discount or special offer.",
        "Business opportunity for clinic managers. Marketing invitation to a conference, demonstration or exhibition. Registration or sponsorship.",
        "Publicité, invitation commerciale ou offre promotionnelle adressée à la direction de la clinique.",
    ),
    "office": (
        "Administrative correspondence for staff. Service notice, technical maintenance, supplier update, delivery or office schedule change.",
        "Internal office circular, fax test, wrong destination or transmission problem.",
        "Avis administratif, services techniques, modification des horaires, livraison ou panne de télécopie.",
    ),
    "other": (
        "Patient health correspondence. Allied health services, rehabilitation, vaccination, community supports, nursing care or patient update.",
        "Correspondance au sujet du patient, services communautaires, soins à domicile et suivi de réadaptation.",
    ),
}
FILES = {
    "e5.onnx": "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88",
    "sentencepiece.bpe.model": "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
}


class Encoder:
    name = "multilingual-e5-small-int8"

    def __init__(self, root):
        self.root = root

    def fingerprint(self, samples):
        return hashlib.sha256(
            json.dumps([samples, DEFINITIONS, FILES], sort_keys=True).encode()
        ).hexdigest()

    def classify(self, samples):
        encode, definitions, labels = load(self.root)
        vector = encode("\n".join(s["text"] for s in samples))
        return labels[int((definitions @ vector).argmax())]


@lru_cache(maxsize=1)
def load(root):
    import numpy as np
    import onnxruntime as ort
    import sentencepiece as sp

    for name, digest in FILES.items():
        with (Path(root) / name).open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError("Unexpected local classifier weights")
    ort.disable_telemetry_events()
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = opts.inter_op_num_threads = 1
    model = ort.InferenceSession(
        str(Path(root) / "e5.onnx"), opts, providers=["CPUExecutionProvider"]
    )
    tokenizer = sp.SentencePieceProcessor(model_file=str(Path(root) / "sentencepiece.bpe.model"))

    def encode(text):
        # XLM-R uses 0/2 for BOS/EOS, 3 for unknown, and offsets ordinary pieces by 1.
        pieces = tokenizer.encode("query: " + text, out_type=int)[:382]
        tokens = np.array([[0, *[i + 1 if i else 3 for i in pieces], 2]], dtype=np.int64)
        inputs = {
            "input_ids": tokens,
            "attention_mask": np.ones_like(tokens),
            "token_type_ids": np.zeros_like(tokens),
        }
        vector = model.run(None, inputs)[0][0].mean(0)
        norm = np.linalg.norm(vector)
        if not np.isfinite(norm) or norm <= 0:
            raise ValueError("No usable embedding")
        return vector / norm

    pairs = [
        (kind, encode(description)) for kind, items in DEFINITIONS.items() for description in items
    ]
    return encode, np.stack([v for _, v in pairs]), [k for k, _ in pairs]
