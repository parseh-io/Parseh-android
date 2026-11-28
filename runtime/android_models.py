# SPDX-License-Identifier: GPL-3.0-or-later
"""Install the two pinned pkuseg model assets into the layout its Android wheel expects."""
import hashlib
import os
from pathlib import Path
import shutil
import tempfile
import zipfile


# Published by spacy-pkuseg 1.0.1 in spacy_pkuseg/config.py.
MODELS = {
    "spacy_ontonotes": "b216e7f92de7ae285aeab8feba2faa8ea8216e5995ff6fb3d391cc8356db1bfe",
    "postag": "afdf15f4e39bc47a39be4c37e3761b0c8f6ad1783f3cd3aff52984aebc0a1da9",
}


def setup(apk_path, private_dir):
    # Atomic directory installation. Future model revisions use a different directory.
    version = hashlib.sha256("".join(MODELS.values()).encode("ascii")).hexdigest()[:16]
    home = Path(private_dir) / ("pkuseg-" + version)
    os.environ["PKUSEG_HOME"] = str(home)
    if home.is_dir():
        return
    with zipfile.ZipFile(apk_path) as apk:
        if "assets/models/spacy_ontonotes.zip" not in apk.namelist():
            return  # reduced development build
        with tempfile.TemporaryDirectory(dir=private_dir) as work:
            folder = Path(work) / "models"
            folder.mkdir()
            for name, sha in MODELS.items():
                archive = folder / (name + ".zip")
                with apk.open("assets/models/" + archive.name) as source, archive.open("wb") as out:
                    shutil.copyfileobj(source, out)
                with archive.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != sha:
                        raise ValueError("Invalid Chinese model asset: " + name)
                with zipfile.ZipFile(archive) as model:
                    model.extractall(folder / name)
            os.rename(folder, home)
