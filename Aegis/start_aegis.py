"""Start the local Aegis dashboard. No manual environment activation needed."""
from pathlib import Path
import hashlib
import importlib.util
import os
import subprocess
import sys
import threading
import webbrowser

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
REQ = ROOT / "requirements.txt"
STAMP = VENV / "aegis-installed.txt"
LOG = ROOT / "startup.log"


def message(text):
    print(text, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(text + "\n")


def run_setup(cmd):
    with subprocess.Popen(
        [str(p) for p in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf8", errors="replace"
    ) as child, LOG.open("a", encoding="utf-8") as log:
        for line in child.stdout:
            print(line, end="", flush=True)
            log.write(line)
        if child.wait():
            raise RuntimeError("Setup stopped. Read the last error above and rerun start_aegis.py to retry.")


def install():
    if sys.version_info < (3, 11) or sys.maxsize < 2**32:
        raise RuntimeError("Select 64-bit Python 3.13 in VS Code and run again.")
    if not all((ROOT / f).is_file() for f in [
        "app.py", "requirements.txt", "ml/predictor.py", "models/predictive_maintenance.joblib",
        "templates/index.html", "data/maintenance_data.csv", "static/js/main.js"
    ]):
        raise RuntimeError("Project file missing. Extract the entire Aegis ZIP or restore the missing files from Git.")
    key = hashlib.sha256(REQ.read_bytes()).hexdigest()
    if PYTHON.exists() and STAMP.is_file() and STAMP.read_text(encoding="ascii") == key:
        message("[1/3] Packages already installed.")
        return
    message("[1/3] First start. Setting up a private Python environment in this project.")
    if not PYTHON.is_file():
        run_setup([sys.executable, "-m", "venv", "--without-pip", VENV])
    pip = [PYTHON, "-m", "pip"]
    check = subprocess.run([*pip, "--version"], capture_output=True)
    if check.returncode:
        if importlib.util.find_spec("ensurepip") is not None:
            run_setup([PYTHON, "-m", "ensurepip", "--upgrade"])
        elif importlib.util.find_spec("pip") is not None:
            # Some Linux installations supply pip separately from ensurepip.
            run_setup([sys.executable, "-m", "pip", "--python", PYTHON,
                       "install", "--disable-pip-version-check", "pip"])
        else:
            raise RuntimeError("This Python installation lacks pip. Select a full Python 3.13 installation with pip.")
    message("Installing dependencies. Stay connected to the internet. This can take several minutes.")
    run_setup([*pip, "install", "--disable-pip-version-check", "--prefer-binary",
               "--timeout", "90", "--retries", "4", "--progress-bar", "off", "-r", REQ])
    run_setup([*pip, "check"])
    STAMP.write_text(key, encoding="ascii")


def serve():
    from app import create_app
    from werkzeug.serving import make_server
    app = create_app()
    try:
        server = make_server("127.0.0.1", int(os.getenv("PORT", "5000")), app, threaded=True)
    except (OSError, SystemExit):
        message("The usual port is busy. Selecting another local port.")
        server = make_server("127.0.0.1", 0, app, threaded=True)
    url = f"http://127.0.0.1:{server.server_port}/"
    message(f"\n[3/3] Open Aegis at {url}")
    message("Keep this terminal open. Press Ctrl+C to stop.\n")
    if os.getenv("AEGIS_NO_BROWSER") != "1":
        opener = threading.Timer(0.6, webbrowser.open, args=[url])
        opener.daemon = True
        opener.start()
    try:
        server.serve_forever()
    finally:
        server.server_close()


def start():
    os.chdir(ROOT)
    os.environ["PYTHONUTF8"] = "1"
    os.environ["PIP_NO_INPUT"] = "1"
    if "--serve" in sys.argv[1:]:
        serve()
        return 0
    LOG.write_text(f"Python {sys.version.split()[0]}\n", encoding="utf-8")
    install()
    message("[2/3] Loading the trained model. The first load can take a moment.")
    return subprocess.call([PYTHON, "-u", str(Path(__file__).resolve()), "--serve"])


if __name__ == "__main__":
    try:
        sys.exit(start())
    except KeyboardInterrupt:
        pass
    except Exception as e:
        import traceback
        with LOG.open("a", encoding="utf-8") as f:
            traceback.print_exc(file=f)
        print(f"\nAegis could not start. {e}\nDetails saved in {LOG}", flush=True)
        sys.exit(1)
