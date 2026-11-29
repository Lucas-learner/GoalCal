import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files

root = Path(SPECPATH).parents[1]
identity = os.environ.get("GOALCAL_SIGN_IDENTITY") or None
google_client_file = os.environ.get("GOALCAL_GOOGLE_DESKTOP_CLIENT_FILE")
google_data = []
if google_client_file:
    import json
    client = json.loads(Path(google_client_file).read_text(encoding="utf-8"))["installed"]
    if not client["client_id"].endswith(".apps.googleusercontent.com") or not client["client_secret"]:
        raise ValueError("Expected a Google Desktop app OAuth client")
    path = Path(workpath) / "google-desktop-oauth.json"
    path.write_text(json.dumps({"installed": {key: client[key] for key in ("client_id", "client_secret")}}))
    google_data.append((str(path), "."))

analysis = Analysis(
    [str(root / "deploy/macos/backend.py")],
    pathex=[str(root)],
    datas=[
        *google_data,
        (str(root / "frontend/dist"), "frontend/dist"),
        *collect_data_files("dateparser"),
        *collect_data_files("tzdata"),
    ],
    excludes=["streamlit", "streamlit_calendar", "pytest", "numpy", "pandas", "pyarrow"],
)
archive = PYZ(analysis.pure)
executable = EXE(
    archive, analysis.scripts, exclude_binaries=True,
    name="GoalCalBackend", console=True, codesign_identity=identity,
)
collected = COLLECT(
    executable, analysis.binaries, analysis.datas, name="GoalCalBackend",
)
app = BUNDLE(
    collected, name="GoalCalBackend.app", bundle_identifier="com.lucaslearner.goalcal.backend",
    info_plist={"LSBackgroundOnly": True},
)
