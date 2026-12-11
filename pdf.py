"""
pdf.py - turn a Job Desk page into a PDF file, for free.

It uses Google Chrome (already on your Mac) in "headless" mode, meaning
Chrome runs invisibly, opens the page, and uses its own "Save as PDF".
The result looks exactly like printing the page yourself.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

CHROME_PATHS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    str(Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
]


class PdfError(Exception):
    """Something went wrong making the PDF (message is safe to show)."""


def find_chrome():
    for path in CHROME_PATHS:
        if Path(path).exists():
            return path
    for name in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    raise PdfError("Google Chrome is needed to make PDFs, and it wasn't found.")


def page_to_pdf(url):
    """Open url in invisible Chrome and return the PDF as bytes."""
    chrome = find_chrome()
    # A throwaway Chrome profile, so this never touches your own Chrome
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "page.pdf"
        command = [
            chrome, "--headless=new", "--disable-gpu", "--no-first-run",
            "--no-default-browser-check", "--user-data-dir=" + str(Path(tmp) / "profile"),
            "--no-pdf-header-footer", "--virtual-time-budget=5000",
            "--print-to-pdf=" + str(out), url,
        ]
        try:
            subprocess.run(command, capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            raise PdfError("Making the PDF took too long. Try again.")
        if not out.exists() or out.stat().st_size == 0:
            raise PdfError("Chrome couldn't make the PDF. Try again.")
        return out.read_bytes()
