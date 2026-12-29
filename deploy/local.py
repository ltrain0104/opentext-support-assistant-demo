"""Provision and run the local demo from a checkout. No secrets on the command line."""
import argparse
from pathlib import Path
import subprocess
import sys
import venv


ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
PROFILES = {
    "synthetic": ("requirements.txt", "offline", "synthetic", "8003"),
    "live": ("requirements-portal.txt", "live", "live", "8004"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    parser.add_argument("--skip-install", action="store_true", help="Reuse a provisioned project environment")
    parser.add_argument("--links-only", action="store_true", help="Skip public page reading and synthesis in live mode")
    args = parser.parse_args()
    if args.links_only and args.profile != "live":
        parser.error("--links-only requires the live profile")
    requirements, mode, search, port = PROFILES[args.profile]
    if not args.skip_install and not PYTHON.is_file():
        if sys.version_info < (3, 12):
            parser.error("Create the environment with Python 3.12 or later")
        venv.create(ENV, with_pip=True)
    if not PYTHON.is_file() or not (ENV / "pyvenv.cfg").is_file():
        parser.error("Missing project virtual environment. Run without --skip-install to provision it.")
    if not args.skip_install:
        subprocess.run([PYTHON, "-m", "pip", "install", "-r", requirements], cwd=ROOT, check=True)
    command = [PYTHON, "-m", "src.app", "--mode", mode, "--search", search, "--port", port]
    if mode == "live":
        command.append("--prompt-key")
    if args.links_only:
        command.append("--links-only")
    return subprocess.call(command, cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
