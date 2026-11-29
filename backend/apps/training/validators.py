from django.core.exceptions import ValidationError


MAX_PDF_SIZE = 15 * 1024 * 1024


def validate_pdf_document(upload):
    if upload.size > MAX_PDF_SIZE:
        raise ValidationError("PDF documents must be 15 MB or smaller.")

    position = upload.tell()
    try:
        upload.seek(0)
        if upload.read(5) != b"%PDF-":
            raise ValidationError("The uploaded file is not a valid PDF document.")
    finally:
        upload.seek(position)


def validate_https_url(value):
    if value and not value.lower().startswith("https://"):
        raise ValidationError("Learning resource links must use HTTPS.")
