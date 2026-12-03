"""FDA-04A: Independent, versioned structural observability & counterfactual module.

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: provide a separately versioned, independently callable FDA-04A module
for GSC-01's 7-stage structural opportunity ledger, true zero-search D/D2
structural injection, and paired counterfactual interventions without rewriting
FDA-03 or becoming a required precondition for GSC-01 generation.
"""

VERSION = "fda04a.v1"

from .diagnose import DIAGNOSIS_CODES, diagnose
from .injection import FAULT_KINDS, build_reference_bundle, run_d_d2_suite, tamper_bundle
from .interventions import run_paired_interventions, run_trace_parity
from .ledger import STAGES, build_ledger

__all__ = [
    "VERSION",
    "STAGES",
    "DIAGNOSIS_CODES",
    "FAULT_KINDS",
    "build_ledger",
    "diagnose",
    "build_reference_bundle",
    "tamper_bundle",
    "run_d_d2_suite",
    "run_paired_interventions",
    "run_trace_parity",
]
