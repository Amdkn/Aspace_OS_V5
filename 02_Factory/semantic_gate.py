#!/usr/bin/env python3
"""
A'Space OS V5 - Level 5 Semantic Gate & Invariant Engine
Remplace le scanning textuel 1D par une validation topologique, sémantique et formelle (7R).
"""

import os
import sys
import json
import re
import ast
from pathlib import Path

FORKABLE_DIRS = {"01_Forkable", "graphify-out"}
# 01_Forkable n'est plus exclu : le code des outils est scanné comme le reste (aucun arbre vendored
# volumineux hors node_modules ; ~4 Mo au total).
EXCLUDE_DIRS = {".git", ".github", ".venv", "node_modules", ".gemini", ".dsh", ".hermes", "graphify-out"}
MAX_AGENT_DOC_LINES = 60  # anti-dérive : CLAUDE.md / GEMINI.md restent de courts pointeurs vers AGENTS.md
BINARY_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".sqlite", ".sqlite3",
    ".db", ".lock", ".exe", ".dll", ".bin", ".safetensors", ".pt",
    ".parquet", ".zip", ".tar", ".gz", ".woff", ".woff2", ".ttf"
}

STRICT_SECRET_PATTERNS = [
    re.compile(r"ghp_[A-Za-z0-9]{36,}"),
    re.compile(r"sk-ant-[A-Za-z0-9\-_]{30,}"),
    re.compile(r"AIza[0-9A-Za-z\-_]{35}"),
    re.compile(r"-----BEGIN (?:RSA|OPENSSH|EC) PRIVATE KEY-----"),
]

PLACEHOLDER_MARKERS = ("xxx", "example", "dummy", "changeme", "placeholder", "your_", "sample", "fake")
SECRET_PREFIX = re.compile(r"^(?:ghp_|sk-ant-|AIza|-----BEGIN (?:RSA|OPENSSH|EC) PRIVATE KEY-----)")


def looks_like_placeholder(value: str) -> bool:
    """Exempte uniquement si la VALEUR détectée est factice (pas si la ligne contient « test »)."""
    low = value.lower()
    if any(m in low for m in PLACEHOLDER_MARKERS):
        return True
    if "<" in value and ">" in value:
        return True
    body = SECRET_PREFIX.sub("", value)
    return len(body) > 0 and len(set(body)) == 1


def real_secret_in(text: str) -> bool:
    for pat in STRICT_SECRET_PATTERNS:
        for m in pat.finditer(text):
            if not looks_like_placeholder(m.group(0)):
                return True
    return False


def verify_okf_frontmatter(path: Path) -> list:
    errors = []
    if path.suffix != ".md":
        return errors
    try:
        content = path.read_text(encoding="utf-8")
        if not content.startswith("---\n") and not content.startswith("---\r\n"):
            errors.append(f"{path}: En-tête YAML frontmatter manquant (---).")
            return errors
        # Validate the structural Markdown header, not arbitrary YAML syntax.
        lines = content.splitlines()
        try:
            end = lines.index("---", 1)
        except ValueError:
            return [f"{path}: Frontmatter OKF non fermé (---)."]
        kinds = [line.partition(":")[2].strip() for line in lines[1:end] if line.startswith("type:")]
        if len(kinds) > 1:
            errors.append(f"{path}: Clé racine 'type:' répétée dans le frontmatter OKF v0.2.")
        elif not kinds or not kinds[0] or kinds[0].startswith("#"):
            errors.append(f"{path}: Clé racine 'type:' absente ou vide dans le frontmatter OKF v0.2.")
    except Exception as e:
        errors.append(f"{path}: Erreur de lecture OKF ({e}).")
    return errors


def analyze_code_for_live_secrets(path: Path) -> list:
    errors = []
    if path.suffix.lower() in BINARY_EXTS:
        return errors
    try:
        if path.stat().st_size > 500_000:
            return errors
        content = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return errors

    if path.suffix == ".py":
        try:
            tree = ast.parse(content, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        target_id = getattr(target, "id", "").lower()
                        if any(k in target_id for k in ("token", "secret", "key", "password")):
                            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                                val = node.value.value
                                if real_secret_in(val):
                                    errors.append(f"{path}:{node.lineno}: Secret actif détecté dans la variable '{target_id}'.")
            return errors
        except SyntaxError:
            pass

    lines = content.splitlines()
    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith(("#", "//", "/*", "*")):
            continue
        if real_secret_in(line):
            errors.append(f"{path}:{idx}: Token authentique non masqué détecté hors Holon.")
    return errors


def run_gate(root_dir: Path) -> bool:
    violations = []
    print("=" * 60)
    print("A'SPACE OS V5 - LEVEL 5 DETERMINISTIC GATE (AGENT-NATIVE)")
    print("=" * 60)

    required_files = [
        root_dir / "AGENTS.md",
        root_dir / "CLAUDE.md",
        root_dir / "00_Memoire/AGENTS.md",
        root_dir / "00_Memoire/bundle/index.md",
        root_dir / "00_Memoire/bundle/log.md",
        root_dir / "02_Factory/config.json",
    ]
    for rf in required_files:
        if not rf.exists():
            violations.append(f"Structure: Fichier requis absent : {rf.relative_to(root_dir)}")

    # Anti-dérive : AGENTS.md est la source unique ; CLAUDE.md / GEMINI.md restent courts.
    for name in ("CLAUDE.md", "GEMINI.md"):
        doc = root_dir / name
        if doc.exists():
            n_lines = len(doc.read_text(encoding="utf-8", errors="ignore").splitlines())
            if n_lines > MAX_AGENT_DOC_LINES:
                violations.append(f"Anti-dérive: {name} fait {n_lines} lignes (> {MAX_AGENT_DOC_LINES}) ; la source unique est AGENTS.md.")

    concepts_dir = root_dir / "00_Memoire/bundle/concepts"
    if concepts_dir.is_dir():
        for cf in concepts_dir.glob("*.md"):
            violations.extend(verify_okf_frontmatter(cf))

    scanned_core = 0
    scanned_forkable = 0

    for root_p, dirs, files in os.walk(root_dir):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
        for f in files:
            path = Path(root_p) / f
            rel = path.relative_to(root_dir)
            if str(rel).replace("\\", "/") == "00_Memoire/ledger.jsonl":
                continue
            scanned_core += 1
            violations.extend(analyze_code_for_live_secrets(path))

    # Forkable Holons CAS count
    forkable_dir = root_dir / "01_Forkable"
    if forkable_dir.is_dir():
        for d in forkable_dir.iterdir():
            if d.is_dir():
                scanned_forkable += 1

    print(f"Topologie : {scanned_core} fichiers Core audités | {scanned_forkable} Holons Forkable CAS isolés.")

    if violations:
        print(f"\n[ÉCHEC] {len(violations)} violation(s) d'invariant détectée(s) :")
        for v in violations:
            print(f"  - {v}")
        return False

    print("\n[SUCCES] Tous les invariants 5D sont validés. Baux conformes.")
    return True


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    success = run_gate(root)
    sys.exit(0 if success else 1)
