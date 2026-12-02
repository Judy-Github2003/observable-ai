"""Codex, 2026-12-03. Bind exact token spans to previously frozen read-only arithmetic Defs."""
from dataclasses import dataclass
from hashlib import sha256
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType
import sys
import unicodedata

from .io import digest, sha


R2_PARENT = "883f577fc136d4465e1cbfccf563d8ba89166bab"
RELATIVE_RUNTIME = (
    "executable-semantic-05r2/worktree/experiments/executable-semantic-05r2/student"
)
R2_PINS = {
    "core.py":"64a20540eaa0a036dcaa8adb87ab12896fabb32201dd6cef7666594e666c0833",
    "engine.py":"60c716a5a886cafbe07ea99627a9a9bee0d9fff43df1a495e33729457e87971b",
    "computations05.py":"9ffdef3a73b3ec35d46ab09232a6cfe06b8d21c11e1dbd6f1ce045f1251a7704",
}
_OPEN = (("请","算","一下"), ("请","算一下"), ("请","计算"), ("请","求"),
         ("请计算",), ("计算",), ("算一下",), ("算算",), ("求",))
_END = (("的","计算","结果","是"), ("的","计算结果","是"), ("的","结果","是"),
        ("的结果","是"), ("算出来","是"), ("等于",), ("=",), ("是",), ("为",))
_CONVERT = (("换算","成"), ("转换","成"), ("换算成",), ("换算",), ("转换成",),
            ("折合",), ("等于",), ("合",))
_QUERY = {"多少","几"}
_LITERAL = {"arithmetic_chain","unit_chain","literal_conversion"}


@dataclass(frozen=True, slots=True)
class Backend:
    calculation: ModuleType
    context: ModuleType


class _PinnedSource(SourceFileLoader):
    def __init__(self,name,path,source):
        super().__init__(name,path)
        self.source = source

    def get_code(self, fullname):
        # Import pinned source bytes directly, without touching another task's cache.
        return self.source_to_code(self.source, self.path)


def load_backend(build_root):
    """Load the historical three-source read runtime, checking raw SHA pins."""
    anchor = Path(build_root).resolve(strict=True)
    root = anchor if (anchor/"computations05.py").is_file() else anchor/RELATIVE_RUNTIME
    modules = {}
    pending = []
    for name, expected in R2_PINS.items():
        path = root/name
        source = path.read_bytes()
        if sha256(source).hexdigest() != expected:
            raise ValueError("The pinned ES05R2 computation runtime changed: " + name)
        key = path.stem
        active = sys.modules.get(key)
        if active is not None:
            identity = getattr(active,"__file__",None)
            if not identity or not Path(identity).is_file() or sha(identity) != expected:
                raise ValueError("An incompatible top-level R2 module is already loaded: " + key)
            modules[key] = active
            continue
        pending.append((key,path,source))
    inserted = []
    try:
        for key,path,source in pending:
            spec = spec_from_file_location(key, path,loader=_PinnedSource(key,str(path),source))
            module = module_from_spec(spec)
            sys.modules[key] = module
            inserted.append(key)
            spec.loader.exec_module(module)
            modules[key] = module
    except BaseException:
        for key in reversed(inserted):
            del sys.modules[key]
        raise
    return Backend(modules["computations05"],modules["core"])


def _ordered_words(tokens):
    views = []
    cursor = 0
    for index, token in enumerate(tokens):
        if isinstance(token,str):
            text = token
            start,end,tok_id = cursor,cursor+len(text),str(index)
        elif isinstance(token,dict):
            text = token.get("text")
            start,end,tok_id = token.get("start"),token.get("end"),token.get("id")
        else:
            return ()
        if (not isinstance(text,str) or not text or any(ch.isspace() for ch in text)
                or not isinstance(tok_id,str) or type(start) is not int or type(end) is not int
                or start < cursor or end-start != len(text)):
            return ()
        views.append({"name":tok_id,"value":text,"span":[start,end],
                      "word":unicodedata.normalize("NFKC",text)})
        cursor = end
    return tuple(views)


def _body(words, r2):
    body = tuple(words)
    if body and body[-1] in {"?","。","!"}:
        body = body[:-1]
    for phrase in _OPEN:
        if body[:len(phrase)] == phrase:
            body = body[len(phrase):]
            break
    if body and body[-1] in {"呢","吗"}:
        body = body[:-1]
    end_unit = None
    if len(body) > 2 and body[-2] in _QUERY and body[-1] in r2.UNITS:
        end_unit = body[-1]
        body = body[:-1]
    question = bool(body and body[-1] in _QUERY)
    if question:
        body = body[:-1]
        for phrase in _END:
            if body[-len(phrase):] == phrase:
                body = body[:-len(phrase)]
                break
    return body,end_unit,question


def _quantity(words, r2):
    if not words:
        return None
    if (len(words)>1 and r2.NUM.fullmatch(words[0]) and words[1] in r2.UNITS):
        return words[0] + words[1], 2
    if r2.MEASUREMENT.fullmatch(words[0]):
        return words[0], 1
    return None


def _unit_operation(body, destination, question, r2):
    first = _quantity(body,r2)
    if first is None:
        return None
    amount,num = first
    tail = body[num:]
    for marker in _CONVERT:
        if tail[:len(marker)] == marker:
            last = tail[len(marker):]
            unit = last[0] if len(last)==1 else destination if not last else None
            if unit in r2.UNITS and (not destination or unit==destination):
                return "literal_conversion",{"value":amount,"u1":unit,"u2":None},None
    if not tail and question and destination:
        return "literal_conversion",{"value":amount,"u1":destination,"u2":None},None
    expression = [amount]
    while tail:
        if r2.OPERATORS.get(tail[0]) not in {"+","-"}:
            return None
        nxt = _quantity(tail[1:],r2)
        if not nxt:
            return None
        value,num = nxt
        expression.extend((tail[0],value))
        tail = tail[num+1:]
    if not 3 <= len(expression) <= 9:
        return None
    return "unit_chain",{"sum":"".join(expression),"unit":destination},None


def _arithmetic(body,r2):
    if len(body)>24:
        return None
    steps = []
    for word in body:
        if r2.NUM.fullmatch(word):
            steps.append(("number",word))
        elif word in r2.OPERATORS:
            steps.append(r2.OPERATORS[word])
        elif word in {"(",")"}:
            steps.append(word)
        else:
            return None
    if not any(item in {"+","-","*","/"} for item in steps):
        return None
    return "arithmetic_chain",{"expression":" ".join(body)},steps


def compute(tokens, *, backend=None):
    """Recognize a finite literal-only query and run the original read Def."""
    if backend is None:
        return None
    words = _ordered_words(tokens)
    if not 1 <= len(words) <= 36 or sum(len(row["word"]) for row in words)>120:
        return None
    r2 = backend.calculation
    body,unit,question = _body((w["word"] for w in words),r2)
    plan = _unit_operation(body,unit,question,r2) or (None if unit else _arithmetic(body,r2))
    if plan is None or plan[0] not in _LITERAL:
        return None
    operation,args,terms = plan
    anchored = [{k:v for k,v in row.items() if k!="word"} for row in words]
    trace = backend.context.Trace(0,run_id="stcn-r2-"+digest(anchored)[:18])
    parent = trace.emit("stcn_token_calculation", {"operation":operation,"raw_tokens":anchored},())
    result, finish = r2.execute({"op":operation,"args":args,"roles":anchored,"tokens":terms},
                                None,trace,parent,None)
    successful = result["status"] == "OK"
    value = result["values"][0] if successful else None
    return {"status":result["status"], "operation":operation, "result":value,
            "rendered":f"计算结果是{value}。" if successful else None,
            "kind":result["kind"], "evidence":result["evidence"], "trace":trace.events,
            "call":{"function_id":"read05."+operation,"finish_event":finish,
                    "version":r2.VERSION,"backend_parent":R2_PARENT},
            "backend_sha256":R2_PINS["computations05.py"],"side_effect":"none"}
