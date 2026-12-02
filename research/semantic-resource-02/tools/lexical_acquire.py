"""Acquire reviewed official lexical files into an isolated directory. Codex, 2026-12-01."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import file_digest
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen
import json
import shutil
from zipfile import BadZipFile, ZipFile

MCL = "30d05d85a9902081bec8ca2eb2ba552e7570b1e7"
THU = "a30ce79d895d01ab5132a5c74c29703ff7efb4cc"
MICLS = "dc4713c88a89d5c8c63d4ef104421047ffabb2b5"
SOURCES = {
    "THUOCL": {"THUOCL.zip": f"https://codeload.github.com/thunlp/THUOCL/zip/{THU}"},
    "CLD-2.1": {"CLD2.1.csv.zip": "https://www.chineselexicaldatabase.com/counter/click.php?id=4"},
    "MCL-WIC": {
        name: f"https://raw.githubusercontent.com/SapienzaNLP/mcl-wic/{MCL}/{name}"
        for name in ("SemEval-2021_MCL-WiC_all-datasets.zip", "SemEval-2021_MCL-WiC_test-gold-data.zip")
    },
    "MICLS": {filename:f"https://huggingface.co/datasets/wyy209/MiCLS/resolve/{MICLS}/{filename}"
              for filename in ("README.md","MorInv.txt","WrdInv.txt","train.tsv","val.tsv","test.tsv","OOV.tsv")},
}


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def retrieve(root, source, filename, url):
    folder = root / source
    folder.mkdir(parents=True, exist_ok=True)
    destination = folder / filename
    if destination.exists():
        return {"source":source,"file":filename,"status":"ALREADY_PRESENT",
                "source_url":url,"bytes":destination.stat().st_size,"sha256":digest(destination)}
    temporary = None
    try:
        req = Request(url, headers={"User-Agent":"ObservableAI-resource-audit/1.0"})
        with urlopen(req, timeout=30) as response:
            final_url = response.geturl()
            with NamedTemporaryFile(dir=folder, suffix=".download", delete=False) as part:
                temporary = Path(part.name)
                shutil.copyfileobj(response, part)
        if filename.endswith(".zip"):
            with ZipFile(temporary) as archive:
                bad = archive.testzip()
                if bad is not None:
                    raise ValueError(f"ZIP member CRC failed: {bad}")
        else:
            with temporary.open("rb") as file:
                lead = file.read(200).lower().lstrip()
            if not lead or lead.startswith((b"<!doctype",b"<html",b"version https://git-lfs")):
                raise ValueError("response is HTML, an LFS pointer, or empty")
        with destination.open("xb") as out, temporary.open("rb") as stream:
            shutil.copyfileobj(stream,out)
        return {"source":source,"file":filename,"status":"DOWNLOADED","source_url":url,
                "final_url_host":final_url.split("/",3)[2],"bytes":destination.stat().st_size,
                "sha256":digest(destination)}
    except (BadZipFile, OSError, ValueError) as error:
        return {"source":source,"file":filename,"status":"BLOCKED","source_url":url,
                "error":f"{type(error).__name__}: {error}"}
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--receipt",type=Path,required=True)
    p.add_argument("--source", choices=SOURCES, action="append")
    args = p.parse_args()
    wanted = args.source or SOURCES
    with ThreadPoolExecutor(max_workers=6) as workers:
        futures = [workers.submit(retrieve, args.root, source, filename, url)
                   for source in wanted for filename,url in SOURCES[source].items()]
        results = [future.result() for future in futures]
    with args.receipt.open("x",encoding="utf-8",newline="\n") as output:
        json.dump({"utc":datetime.now(timezone.utc).isoformat(),"results":results},output,indent=2)
        output.write("\n")
    for row in results:
        print(row["source"],row["file"],row["status"],row.get("bytes",row.get("error")))


if __name__ == "__main__":
    main()
