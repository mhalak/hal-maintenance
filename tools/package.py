"""Generate a reproducible installation archive from a small runtime allowlist."""

import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

root = Path(__file__).resolve().parents[1]
src = root / "custom_components" / "hal_maintenance"
version = json.loads((src / "manifest.json").read_text())["version"]
target = root / "dist" / f"hal-maintenance-{version}.zip"
target.parent.mkdir(exist_ok=True)
paths = [
    *src.glob("*.py"),
    *src.glob("*.json"),
    src / "services.yaml",
    *src.glob("translations/*.json"),
]
with ZipFile(target, "w") as archive:
    for path in sorted(paths):
        assert path.is_file() and not path.is_symlink()
        info = ZipInfo(path.relative_to(root).as_posix())
        info.external_attr = 0o100644 << 16
        archive.writestr(info, path.read_bytes(), compress_type=ZIP_DEFLATED)
with ZipFile(target) as archive:
    assert archive.testzip() is None
print(target)
