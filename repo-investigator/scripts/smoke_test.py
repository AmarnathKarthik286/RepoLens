"""Run the dependency-free core smoke test against bundled fixtures."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
WORKSPACE = ROOT.parent
sys.path.insert(0, str(SRC))

from repo_investigator.analysis import RepositoryTools
from repo_investigator.repository import RepositoryLoader

for name in ("flaskr-tdd", "fastAPI-101", "TestVault", "express-api-starter-ts"):
    snapshot = RepositoryLoader().load(WORKSPACE / "test-repositories" / name)
    summary = RepositoryTools(snapshot).summary()
    print(f"{name}: files={summary['files']} symbols={summary['symbols']} errors={summary['scan_errors']}")
