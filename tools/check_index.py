"""Verifica lo snapshot nell'indice Git senza leggere commit precedenti."""
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def git(*args):
    return subprocess.check_output(["git", *args])


def main():
    if git("rev-parse", "--show-prefix").strip():
        sys.exit("Eseguire dalla radice del repository")
    blocked = re.compile(
        r"(^|/)(\.env($|\.)|[^/]+\.env$|state/|tmp/|venv/|__pycache__/)"
        r"|^config/(config.yml|news.yml|welcome.txt|drv_ids.json|discord_qualification_roles.json)$"
        r"|\.(db|sqlite3?|pem|key|bak|log|zip|pyc)$", re.I)
    errors = []
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for record in git("ls-files", "--stage", "-z").split(b"\0"):
            if not record:
                continue
            meta, raw = record.split(b"\t", 1)
            mode, oid, stage = meta.decode().split()
            name = raw.decode()
            if name == "state/.gitkeep" and mode == "100644" and stage == "0" and not git("cat-file", "blob", oid):
                continue
            if blocked.search(name) or stage != "0" or mode not in ("100644", "100755"):
                errors.append(name)
                continue
            data = git("cat-file", "blob", oid)
            if name.endswith((".py", ".json", ".yml", ".example", ".md", ".txt")):
                if re.search(rb"(?<!\d)[1-9]\d{16,19}(?!\d)", data.replace(str(2**63 - 1).encode(), b"")):
                    errors.append("Possibile ID in " + name)
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        if errors:
            sys.exit("\n".join(errors))
        if not list((root / "tests").glob("test*.py")):
            sys.exit("Test mancanti nell'indice")
        subprocess.run([sys.executable, "-B", "tools/test_public.py"], cwd=root, check=True)


if __name__ == "__main__":
    main()
