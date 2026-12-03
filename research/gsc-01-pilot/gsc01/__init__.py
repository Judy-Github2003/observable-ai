"""GSC-01-PILOT: Independent Generalized Structure Constructor (bounded pilot).

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: implement the bounded GSC-01 pilot inside research/gsc-01-pilot without
modifying frozen SSE-02/SSE-01 sources, data, graders, or default routes.
"""

VERSION = "gsc01.pilot.v1"
SYNTAX_VERSION = "gsc01.syntax.v1"
VALIDATOR_VERSION = "gsc01.validator.v1"

from .adapter import adapt_request, adapt_tokens, open_gsc_environment
from .compatibility import check_compatibility
from .constructor import construct
from .runtime import predict
from .validator import validate_structure

__all__ = [
    "VERSION",
    "SYNTAX_VERSION",
    "VALIDATOR_VERSION",
    "open_gsc_environment",
    "adapt_request",
    "adapt_tokens",
    "construct",
    "validate_structure",
    "check_compatibility",
    "predict",
]
