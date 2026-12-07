"""Keep extracted payslip content out of the service logs.

Content can reach a log three ways, each closed here or in the OCR client:
- document parsers logging what they read (pdfminer logs every content-stream token at DEBUG):
  their loggers are silenced outright, whatever level the service runs at;
- an exception message quoting a value: every record keeps its message, but an attached exception is
  reduced to its type name, with no message and no traceback;
- a subprocess writing to the inherited stderr: the OCR worker's stderr is discarded in
  `doc2sheet_extraction.ocr`.
"""

from __future__ import annotations

import logging

LOGGERS = ("", "uvicorn", "uvicorn.error", "uvicorn.access", "fastapi", "dramatiq", "doc2sheet")
# Libraries that read document content. Nothing they log is needed to run the service.
SILENCED = ("pdfminer", "pdfplumber", "pypdf", "pypdfium2", "PIL", "reportlab")


class ContentFreeFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info and record.exc_info[0] is not None:
            record.msg = f"{record.getMessage()} [{record.exc_info[0].__name__}, details withheld]"
            record.args = None
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        return True


def install() -> None:
    """Attach the filter to every handler (and logger) the service may write through. Idempotent."""
    for name in SILENCED:
        logger = logging.getLogger(name)
        logger.setLevel(logging.CRITICAL + 1)
        logger.propagate = False
        logger.disabled = False  # level + no propagation is the guard; keep it inspectable
    content_free = ContentFreeFilter()
    for name in LOGGERS:
        logger = logging.getLogger(name)
        targets: list[logging.Filterer] = [logger, *logger.handlers]
        for target in targets:
            if not any(isinstance(f, ContentFreeFilter) for f in target.filters):
                target.addFilter(content_free)
