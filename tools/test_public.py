"""Esegue i test in una copia temporanea dei soli sorgenti e modelli pubblici."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main():
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="drv-public-") as directory:
        dst = Path(directory)
        for folder in (".", "fluxer", "database", "identity", "monitor", "events",
                       "news", "xp", "discord_adapter", "tests", "tools"):
            (dst / folder).mkdir(exist_ok=True)
            for path in (root / folder).glob("*.py"):
                shutil.copyfile(path, dst / folder / path.name)
        config = dst / "config"
        config.mkdir()
        for source in (root / "config").glob("*.example.*"):
            shutil.copyfile(source, config / source.name.replace(".example.", "."))
        ids = config / "drv_ids.json"
        data = json.loads(ids.read_text())
        for i, key in enumerate(("fluxer_guild","discord_guild","fluxer_war","discord_war","initial_medic")):
            data[key] = str(100001+i)
        data["discord_xp"] = [str(200001+i) for i in range(10)]
        data["fluxer_qualifications"] = {name:str(300001+i) for i,name in enumerate(data["fluxer_qualifications"])}
        ids.write_text(json.dumps(data))
        roles = config / "discord_qualification_roles.json"
        mapping = json.loads(roles.read_text())
        mapping["guild"] = data["discord_guild"]
        mapping["roles"] = {name:str(400001+i) for i,name in enumerate(mapping["roles"])}
        roles.write_text(json.dumps(mapping))
        if set(mapping["roles"]) != set(data["fluxer_qualifications"]):
            raise ValueError("Cataloghi discordanti")
        subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"],
                       cwd=dst, check=True, env={"PATH":"/usr/bin:/bin","HOME":directory,"LANG":"C.UTF-8"})


if __name__ == "__main__":
    main()
