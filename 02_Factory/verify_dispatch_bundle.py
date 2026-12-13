"""Verify persisted dispatch artifacts against a separately retained receipt digest.

This read-only verifier does not certify the commands or authenticate a digest
provided together with the same untrusted bundle. It never runs the checks.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path
from receipt import validate

MAX_RECEIPT = 256 * 1024
MAX_ARTIFACT = 64 * 1024 * 1024


def unique_fields(pairs):
    out = {}
    for k,v in pairs:
        if k in out:
            raise ValueError("duplicate receipt field")
        out[k]=v
    return out


def regular(directory, name):
    f = directory / name
    if f.is_symlink() or not f.is_file():
        raise ValueError(f"{name}: regular file required")
    return f


def artifact_sha(path):
    with path.open("rb") as f:
        digest = hashlib.sha256()
        total = 0
        while block := f.read(65536):
            total += len(block)
            if total > MAX_ARTIFACT:
                raise ValueError(f"{path.name}: artifact too large")
            digest.update(block)
    return total, digest.hexdigest()


def verify(directory, expected_receipt_sha256):
    if not re.fullmatch(r"[0-9a-f]{64}",expected_receipt_sha256):
        raise ValueError("a trusted receipt SHA-256 is required")
    with regular(directory,"receipt.json").open("rb") as stream:
        raw = stream.read(MAX_RECEIPT + 1)
    if len(raw)>MAX_RECEIPT or hashlib.sha256(raw).hexdigest()!=expected_receipt_sha256:
        raise ValueError("receipt SHA-256 mismatch")
    item = json.loads(raw,object_pairs_hook=unique_fields)
    if validate(item) or item["verdict"]!="verified" or not item["diff_sha256"]:
        raise ValueError("not a verified dispatch receipt")
    count, found = artifact_sha(regular(directory,"diff.patch"))
    if count==0 or found!=item["diff_sha256"]:
        raise ValueError("diff.patch: digest mismatch")
    for i, check in enumerate(item["checks"],1):
        if check["name"]!=f"verify-{i}":
            raise ValueError("unexpected check ordering")
        name=f"check-{i}.log"
        if artifact_sha(regular(directory,name))[1]!=check["output_sha256"]:
            raise ValueError(f"{name}: digest mismatch")
    return {"artifact_integrity":"verified", "receipt_sha256":expected_receipt_sha256,
            "diff_bytes":count, "check_logs_verified":len(item["checks"]),
            "commands_executed":0}


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory",type=Path)
    cli.add_argument("--expected-receipt-sha256",required=True)
    args=cli.parse_args()
    try:
        print(json.dumps(verify(args.directory,args.expected_receipt_sha256),sort_keys=True))
    except (OSError,ValueError,RecursionError) as exc:
        cli.error(str(exc))
