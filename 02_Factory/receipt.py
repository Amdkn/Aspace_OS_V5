"""Reçu commun de la Factory : validation stdlib-only (pas de dépendance jsonschema).

Reflète schemas/receipt.schema.json ; ajoute la règle métier :
verdict "verified" exige au moins un check et tous les exit_code == 0.
"""
import math
import re
from datetime import datetime

VERDICTS = ("pending", "verified", "rejected")
REQUIRED = ("task_id", "request_id", "agent", "harness", "model", "inputs_sha256",
            "diff_sha256", "checks", "verdict", "cost", "created_at")
CHECK_KEYS = ("name", "command", "exit_code", "output_sha256")
_SHA = re.compile(r"[0-9a-f]{64}")
_DATE = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]+)?(?:[Zz]|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v):
    return _is_int(v) or (isinstance(v, float) and math.isfinite(v))


def _is_date(v):
    if not isinstance(v, str) or not _DATE.fullmatch(v):
        return False
    try:
        datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", v.upper().replace("Z", "+00:00")))
        return True
    except ValueError:
        return False


def validate(receipt) -> list:
    """Retourne la liste des erreurs (vide = reçu valide)."""
    if not isinstance(receipt, dict):
        return ["reçu: objet JSON attendu"]
    errs = []
    for k in REQUIRED:
        if k not in receipt:
            errs.append(f"{k}: champ requis absent")
    for k in receipt:
        if k not in REQUIRED:
            errs.append(f"{k}: champ inconnu")
    for k in ("task_id", "request_id", "agent", "harness", "model"):
        if k in receipt and not (isinstance(receipt[k], str) and receipt[k]):
            errs.append(f"{k}: chaîne non vide attendue")
    if "inputs_sha256" in receipt and not (isinstance(receipt["inputs_sha256"], str) and _SHA.fullmatch(receipt["inputs_sha256"])):
        errs.append("inputs_sha256: sha256 hexadécimal minuscule (64) attendu")
    d = receipt.get("diff_sha256", None)
    if "diff_sha256" in receipt and d is not None and not (isinstance(d, str) and _SHA.fullmatch(d)):
        errs.append("diff_sha256: sha256 (64 hex) ou null attendu")
    checks = receipt.get("checks")
    checks_ok = isinstance(checks, list)
    if "checks" in receipt and not checks_ok:
        errs.append("checks: liste attendue")
    if checks_ok:
        for i, c in enumerate(checks):
            if not isinstance(c, dict):
                errs.append(f"checks[{i}]: objet attendu")
                checks_ok = False
                continue
            for k in CHECK_KEYS:
                if k not in c:
                    errs.append(f"checks[{i}].{k}: champ requis absent")
            for k in c:
                if k not in CHECK_KEYS:
                    errs.append(f"checks[{i}].{k}: champ inconnu")
            for k in ("name", "command"):
                if k in c and not (isinstance(c[k], str) and c[k]):
                    errs.append(f"checks[{i}].{k}: chaîne non vide attendue")
            if "exit_code" in c and not _is_int(c["exit_code"]):
                errs.append(f"checks[{i}].exit_code: entier attendu")
            if "output_sha256" in c and not (isinstance(c["output_sha256"], str) and _SHA.fullmatch(c["output_sha256"])):
                errs.append(f"checks[{i}].output_sha256: sha256 (64 hex) attendu")
    verdict = receipt.get("verdict")
    if "verdict" in receipt and verdict not in VERDICTS:
        errs.append(f"verdict: l'une de {list(VERDICTS)} attendue")
    cost = receipt.get("cost")
    if "cost" in receipt:
        if not isinstance(cost, dict):
            errs.append("cost: objet attendu")
        else:
            for k in ("usd", "tokens"):
                if k not in cost:
                    errs.append(f"cost.{k}: champ requis absent (null autorisé)")
            for k in cost:
                if k not in ("usd", "tokens"):
                    errs.append(f"cost.{k}: champ inconnu")
            u, t = cost.get("usd"), cost.get("tokens")
            if u is not None and not (_is_num(u) and u >= 0):
                errs.append("cost.usd: nombre fini >= 0 ou null attendu")
            if t is not None and not (_is_int(t) and t >= 0):
                errs.append("cost.tokens: entier >= 0 ou null attendu")
    if "created_at" in receipt and not _is_date(receipt["created_at"]):
        errs.append("created_at: date-heure avec fuseau attendue")
    # Règle métier : pas de « verified » sans preuve.
    if verdict == "verified" and checks_ok:
        if not checks:
            errs.append("verdict 'verified' exige au moins un check")
        elif any(_is_int(c.get("exit_code")) and c["exit_code"] != 0 for c in checks if isinstance(c, dict)):
            errs.append("verdict 'verified' exige tous les exit_code == 0")
    return errs
