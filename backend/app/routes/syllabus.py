from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.dependencies import get_verified_token
from app.services.pdf import extract_pdf_text
from app.services.syllabus_extraction import ExtractionError, extract_syllabus

router = APIRouter(prefix="/upload-syllabus", tags=["syllabus"])

# Gemini takes requests up to 20 MB, and the PDF grows by a third when encoded
MAX_PDF_BYTES = 14_000_000


@router.post("/")
def upload_syllabus(
    file: UploadFile = File(...),
    token: str = Depends(get_verified_token),
):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted.")

    document = file.file.read()

    try:
        text = extract_pdf_text(document)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Could not read PDF: {e}")

    if len(document) > MAX_PDF_BYTES:
        if not text.strip():
            raise HTTPException(status_code=413, detail="This scanned PDF is too large. Try one under 14 MB.")
        document = text

    try:
        return extract_syllabus(document)
    except ExtractionError:
        raise HTTPException(
            status_code=422,
            detail="Could not read the course details from this PDF. Please try again.",
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Gemini API error: {e}")
