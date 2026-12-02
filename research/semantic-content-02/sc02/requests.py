"""Source-aware Chinese queries kept separate from frozen open-text parsing.

Codex, 2026-12-02. Lexical class lookup does not assert world facts.
"""
import re

HOWNET_QUERY = re.compile(
    r'^(?:请)?(?:用|在)?(?:知网|HowNet)(?:查询|查)?[「“"](?P<form>[^」”"]{1,48})[」”"]'
    r'(?:的)?(?:词义|义项)(?:[，,]义原(?:是|为|含)[「“"](?P<criterion>[^」”"]{1,80})[」”"])?[吗嘛吧?？。]*$'
)


def lexical_request(text):
    match = HOWNET_QUERY.fullmatch(text.strip())
    if match is None:
        return None
    criterion = match["criterion"]
    return match["form"], (criterion,) if criterion else ()
