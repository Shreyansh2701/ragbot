"""
Document parser module.
Handles parsing of CSV, PDF, DOCX, and TXT files into clean text chunks with rich metadata.
Each parser returns a list of chunk dictionaries:
    {
        "text": str,
        "metadata": {
            "source_file": str,
            "source_type": str,
            "page" / "rows" / "chunk_index": ...,
            ...
        }
    }
"""

import logging
from pathlib import Path
from typing import Any, Dict, List
import pandas as pd

logger = logging.getLogger(__name__)


def parse_csv(file_path: str, chunk_size: int = 5) -> List[Dict[str, Any]]:
    """
    Parse a CSV file into text chunks.
    
    Each row is converted into key-value text pairs.
    Rows are grouped into batches of `chunk_size` for semantic coherence.
    
    Args:
        file_path: Path to the CSV file.
        chunk_size: Number of rows per chunk (default: 5).
        
    Returns:
        List of chunk dicts with 'text' and 'metadata'.
    """
    logger.info(f"Parsing CSV: {file_path}")
    df = pd.read_csv(file_path)
    source_name = Path(file_path).name
    chunks = []
    
    for start_row in range(0, len(df), chunk_size):
        end_row = min(start_row + chunk_size, len(df))
        batch = df.iloc[start_row:end_row]
        
        row_texts = []
        for _, row in batch.iterrows():
            row_text = " | ".join(
                f"{col}: {val}" for col, val in row.items()
                if pd.notna(val)
            )
            row_texts.append(row_text)
        
        chunk_text = "\n".join(row_texts)
        chunk_index = start_row // chunk_size
        
        chunks.append({
            "text": chunk_text,
            "metadata": {
                "source_file": source_name,
                "source_type": "csv",
                "rows": f"{start_row + 1}-{end_row}",
                "chunk_index": chunk_index,
            },
        })
    
    logger.info(f"CSV parsed: {len(chunks)} chunks from {len(df)} rows")
    return chunks


def parse_pdf(file_path: str, chunk_size: int = 500) -> List[Dict[str, Any]]:
    """
    Parse a PDF file into text chunks.
    
    Supports `pdfplumber` or `pypdf`/`PyPDF2` depending on which is available.
    Text is extracted page-by-page and chunked into windowed segments.
    
    Args:
        file_path: Path to the PDF file.
        chunk_size: Approximate number of words per chunk.
        
    Returns:
        List of chunk dicts with 'text' and 'metadata'.
    """
    logger.info(f"Parsing PDF: {file_path}")
    source_name = Path(file_path).name
    chunks = []
    chunk_index = 0
    pages_text: List[tuple[int, str]] = []

    # Attempt pdfplumber first
    try:
        import pdfplumber
        with pdfplumber.open(file_path) as pdf:
            for idx, page in enumerate(pdf.pages, start=1):
                txt = page.extract_text() or ""
                if txt.strip():
                    pages_text.append((idx, txt))
    except ImportError:
        try:
            from PyPDF2 import PdfReader
            reader = PdfReader(file_path)
            for idx, page in enumerate(reader.pages, start=1):
                txt = page.extract_text() or ""
                if txt.strip():
                    pages_text.append((idx, txt))
        except ImportError:
            try:
                from pypdf import PdfReader
                reader = PdfReader(file_path)
                for idx, page in enumerate(reader.pages, start=1):
                    txt = page.extract_text() or ""
                    if txt.strip():
                        pages_text.append((idx, txt))
            except ImportError:
                raise ImportError(
                    "No supported PDF library found. Please install 'pdfplumber' or 'pypdf'."
                )

    for page_num, text in pages_text:
        words = text.split()
        for start in range(0, len(words), chunk_size):
            chunk_words = words[start : start + chunk_size]
            chunk_text = " ".join(chunk_words)
            if chunk_text.strip():
                chunks.append({
                    "text": chunk_text,
                    "metadata": {
                        "source_file": source_name,
                        "source_type": "pdf",
                        "page": page_num,
                        "chunk_index": chunk_index,
                    },
                })
                chunk_index += 1

    logger.info(f"PDF parsed: {len(chunks)} chunks from {len(pages_text)} pages")
    return chunks


def parse_docx(file_path: str, chunk_size: int = 500) -> List[Dict[str, Any]]:
    """
    Parse a DOCX file into text chunks.

    Extracts both paragraph text and table content.  Tables are converted to
    pipe-separated key-value rows so that structured data (e.g. financial
    tables, comparison tables) is fully searchable.

    Strategy
    --------
    1. Walk the document body in order (paragraphs AND tables) using the raw
       XML child list so that table chunks appear in document-reading order.
    2. Collect all paragraph text into a running word buffer; flush into
       chunks of ~``chunk_size`` words.
    3. For each table, use the first row as a header (column names) and emit
       one chunk per row tagged with ``source_type: docx_table`` so retrieval
       knows they came from a table.

    Args:
        file_path: Path to the DOCX file.
        chunk_size: Approximate number of words per chunk for paragraph text.

    Returns:
        List of chunk dicts with 'text' and 'metadata'.
    """
    logger.info(f"Parsing DOCX: {file_path}")
    from docx import Document
    from docx.oxml.ns import qn

    doc = Document(file_path)
    source_name = Path(file_path).name
    chunks: List[Dict[str, Any]] = []
    chunk_index = 0

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    def _flush_paragraph_buffer(word_buffer: List[str]) -> None:
        """Convert accumulated paragraph words into sized chunks."""
        nonlocal chunk_index
        for start in range(0, len(word_buffer), chunk_size):
            chunk_words = word_buffer[start : start + chunk_size]
            chunk_text = " ".join(chunk_words)
            if chunk_text.strip():
                chunks.append({
                    "text": chunk_text,
                    "metadata": {
                        "source_file": source_name,
                        "source_type": "docx",
                        "chunk_index": chunk_index,
                    },
                })
                chunk_index += 1

    def _table_to_chunks(table) -> None:
        """
        Convert a python-docx Table object into one or more text chunks.

        The first row is treated as a header row (column names).  Each
        subsequent row becomes a pipe-separated ``Header: Value`` string.
        Rows are emitted individually so that fine-grained retrieval works
        (e.g. "Operations & Team Hiring ~$17,500" is its own chunk).
        """
        nonlocal chunk_index

        rows = table.rows
        if not rows:
            return

        # Extract headers from first row; fall back to "Col N" labels
        headers = [cell.text.strip() or f"Col {i}" for i, cell in enumerate(rows[0].cells)]

        # Detect if the first row really is a header (has at least one non-empty,
        # non-purely-numeric cell)
        has_header = any(
            h and not h.replace(".", "").replace(",", "").replace("%", "").replace("~", "").replace("$", "").isdigit()
            for h in headers
        )

        data_rows = rows[1:] if has_header else rows

        # Emit the whole table header as context once per chunk
        header_line = " | ".join(headers)

        for row in data_rows:
            cell_values = [cell.text.strip() for cell in row.cells]

            if not any(cell_values):  # skip entirely blank rows
                continue

            if has_header:
                row_text = " | ".join(
                    f"{h}: {v}" for h, v in zip(headers, cell_values) if v
                )
            else:
                row_text = " | ".join(v for v in cell_values if v)

            if row_text.strip():
                # Prepend the header context so each chunk is self-contained
                full_text = f"[Table] {header_line}\n{row_text}"
                chunks.append({
                    "text": full_text,
                    "metadata": {
                        "source_file": source_name,
                        "source_type": "docx_table",
                        "chunk_index": chunk_index,
                    },
                })
                chunk_index += 1

    # ------------------------------------------------------------------ #
    # Walk document body children in order: <w:p> (paragraphs) and
    # <w:tbl> (tables).  This preserves reading order so context is natural.
    # ------------------------------------------------------------------ #
    para_word_buffer: List[str] = []

    for child in doc.element.body:
        tag = child.tag

        if tag == qn("w:p"):
            # Paragraph node -- accumulate text
            from docx.text.paragraph import Paragraph
            para = Paragraph(child, doc)
            text = para.text.strip()
            if text:
                para_word_buffer.extend(text.split())

        elif tag == qn("w:tbl"):
            # Table node -- first flush any pending paragraph words, then
            # process the table so chunks appear in document order.
            if para_word_buffer:
                _flush_paragraph_buffer(para_word_buffer)
                para_word_buffer = []

            from docx.table import Table
            tbl = Table(child, doc)
            _table_to_chunks(tbl)

    # Flush any remaining paragraph text after the last table
    if para_word_buffer:
        _flush_paragraph_buffer(para_word_buffer)

    logger.info(f"DOCX parsed: {len(chunks)} chunks (paragraphs + tables)")
    return chunks


def parse_txt(file_path: str, chunk_size: int = 200) -> List[Dict[str, Any]]:
    """
    Parse a plain text (.txt or .md) file into chunks.
    
    Splits by paragraphs or lines, grouping into readable chunks.
    """
    logger.info(f"Parsing TXT/MD: {file_path}")
    source_name = Path(file_path).name
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        lines = [line.strip() for line in f if line.strip()]
        
    chunks = []
    # If file has short discrete lines (like policy bullet points)
    current_chunk = []
    current_len = 0
    chunk_index = 0
    
    for line in lines:
        current_chunk.append(line)
        current_len += len(line.split())
        if current_len >= chunk_size:
            chunks.append({
                "text": "\n".join(current_chunk),
                "metadata": {
                    "source_file": source_name,
                    "source_type": "text",
                    "chunk_index": chunk_index,
                },
            })
            chunk_index += 1
            current_chunk = []
            current_len = 0
            
    if current_chunk:
        chunks.append({
            "text": "\n".join(current_chunk),
            "metadata": {
                "source_file": source_name,
                "source_type": "text",
                "chunk_index": chunk_index,
            },
        })
        
    logger.info(f"Text file parsed: {len(chunks)} chunks")
    return chunks


def parse_file(file_path: str) -> List[Dict[str, Any]]:
    """
    Auto-detect file format and parse into text chunks.
    
    Supported formats: .csv, .pdf, .docx, .txt, .md
    
    Args:
        file_path: Path to the file.
        
    Returns:
        List of chunk dicts.
        
    Raises:
        ValueError: If the file format is not supported.
    """
    path = Path(file_path)
    suffix = path.suffix.lower()
    
    parser_map = {
        ".csv": parse_csv,
        ".pdf": parse_pdf,
        ".docx": parse_docx,
        ".txt": parse_txt,
        ".md": parse_txt,
    }
    
    parser = parser_map.get(suffix)
    if parser is None:
        raise ValueError(
            f"Unsupported file format: '{suffix}'. "
            f"Supported formats: {', '.join(parser_map.keys())}"
        )
    
    return parser(file_path)
