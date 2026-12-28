import threading

import fitz  # PyMuPDF

# Routes run in worker threads, and PyMuPDF is not thread-safe.
_lock = threading.Lock()


def extract_pdf_text(pdf_bytes: bytes) -> str:
    with _lock:
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            if doc.needs_pass:
                raise ValueError("it is password-protected")
            return "".join(page.get_text() for page in doc)
