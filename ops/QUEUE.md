# QUEUE (OC: take the first READY item only)

States: READY (OC may start) · DONE-BY-OC (waiting CC review) · FIX (CC wrote a fix item) · CP-READY (CC passed, waiting CP and owner merge) · MERGED · WAITING (needs an owner step or an earlier item) · PLANNED (no spec yet).

| # | Item | State | Spec | Branch | PR | Notes |
|---|---|---|---|---|---|---|
| 1 | PLAT-P1 | READY | ops/specs/PLAT-P1.md | oc/PLAT-P1 | | Owner must first create branch main (ops/HANDOFF.md step 1) |
| 2 | PLAT-P2 | PLANNED | | oc/PLAT-P2 | | Needs owner: Brevo key name, Google account for Apps Script |
| 3 | PLAT-P3 | PLANNED | | oc/PLAT-P3 | | Needs owner: Paddle sandbox |
| 4 | QA-P1 | WAITING | | oc/QA-P1 | | Owner names the RTL QA detector repo |
| 5 | QA-P2 | PLANNED | | oc/QA-P2 | | |
| 6 | QA-P3 | PLANNED | | oc/QA-P3 | | |
| 7 | OFFICE-P1 | PLANNED | | oc/OFFICE-P1 | | |
| 8 | OFFICE-P2 | PLANNED | | oc/OFFICE-P2 | | |
| 9 | OFFICE-P3 | PLANNED | | oc/OFFICE-P3 | | |
| 10 | OFFICE-P4 | PLANNED | | oc/OFFICE-P4 | | public copy |
| 11 | OFFICE-P5 | PLANNED | | oc/OFFICE-P5 | | |
| 12 | PII-P1 | PLANNED | | oc/PII-P1 | | ID formats must be cited first |
| 13 | PII-P2 | PLANNED | | oc/PII-P2 | | |
| 14 | PII-P3 | PLANNED | | oc/PII-P3 | | |
| 15 | PII-P4 | PLANNED | | oc/PII-P4 | | public copy |
| 16 | PII-P5 | PLANNED | | oc/PII-P5 | | |
| 17 | PDF-P1 | PLANNED | | oc/PDF-P1 | | |
| 18 | PDF-P2 | PLANNED | | oc/PDF-P2 | | |
| 19 | PDF-P3 | PLANNED | | oc/PDF-P3 | | |
| 20 | PDF-P4 | PLANNED | | oc/PDF-P4 | | public copy |
| 21 | PDF-P5 | PLANNED | | oc/PDF-P5 | | |
| 22 | RECEIPT-P1 | PLANNED | | oc/RECEIPT-P1 | | |
| 23 | RECEIPT-P2 | PLANNED | | oc/RECEIPT-P2 | | |
| 24 | RECEIPT-P3 | PLANNED | | oc/RECEIPT-P3 | | |
| 25 | RECEIPT-P4 | PLANNED | | oc/RECEIPT-P4 | | public copy |
| 26 | RECEIPT-P5 | PLANNED | | oc/RECEIPT-P5 | | real printers NOT TESTED until owner prints |
