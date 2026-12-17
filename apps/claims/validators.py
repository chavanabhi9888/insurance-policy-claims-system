from django.conf import settings

from apps.common.exceptions import DomainError

SIGNATURES = {
    "pdf": (b"%PDF-",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "png": (b"\x89PNG\r\n\x1a\n",),
}


def validate_upload(upload) -> None:
    """Check size, extension and that the content really is what the extension claims."""
    if upload.size > settings.CLAIM_DOCUMENT_MAX_BYTES:
        raise DomainError("File is too large.", code="file_too_large")
    extension = upload.name.rsplit(".", 1)[-1].lower() if "." in upload.name else ""
    signatures = SIGNATURES.get(extension)
    if signatures is None:
        raise DomainError("Only PDF, JPG and PNG files are accepted.", code="unsupported_file_type")
    head = upload.read(8)
    upload.seek(0)
    if not head.startswith(signatures):
        raise DomainError("File content does not match its extension.", code="file_content_mismatch")
