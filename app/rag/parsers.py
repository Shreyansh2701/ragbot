"""
Document parser module.
Handles parsing of CSV, PDF, DOCX, TXT, and JSON files into clean text chunks with rich metadata.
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

import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_CSV_JS_NOISE_RE = re.compile(
    r"\b(?:var\s+\w+\s*=|document\.getElementById|window\.Sentry|sentryScript)\b"
)
_CSV_EMPTY_VALUES = {"", "n/a", "na", "none", "null", "nan"}


def _clean_csv_cell(val: Any, drop_noise: bool = False) -> Optional[str]:
    """Normalize a CSV cell value and optionally filter empty/JS-boilerplate cells."""
    text = re.sub(r"\s+", " ", str(val)).strip()
    text = re.sub(r",+\s*$", "", text).strip()
    if not text:
        return None
    if drop_noise and (text.lower() in _CSV_EMPTY_VALUES or _CSV_JS_NOISE_RE.search(text)):
        return None
    return text


def parse_csv(file_path: str, chunk_size: int = 5) -> List[Dict[str, Any]]:
    """
    Parse a CSV file into text chunks.
    
    Each row is converted into key-value text pairs.
    Detailed/wide rows are emitted one row per chunk with one ``Column: Value``
    pair per line so line-level context compaction and embeddings stay clean.
    Small/sparse tables are grouped into batches of `chunk_size` rows.
    
    Args:
        file_path: Path to the CSV file.
        chunk_size: Number of rows per chunk (default: 5).
        
    Returns:
        List of chunk dicts with 'text' and 'metadata'.
    """
    import pandas as pd

    logger.info(f"Parsing CSV: {file_path}")
    df = pd.read_csv(file_path)
    source_name = Path(file_path).name
    chunks = []
    
    # Adaptive chunk size: if rows are detailed/rich (e.g., product/medicine records with 4+ columns
    # or long descriptions), chunk row-by-row (chunk_size=1) so each entity has its own focused embedding.
    # For small/sparse tables, group by chunk_size (default 5).
    effective_chunk_size = chunk_size
    if len(df.columns) >= 4 and len(df) > 0:
        # Check sample row length
        sample_row = " | ".join(f"{col}: {val}" for col, val in df.iloc[0].items() if pd.notna(val))
        if len(sample_row) > 100:
            effective_chunk_size = 1

    for start_row in range(0, len(df), effective_chunk_size):
        end_row = min(start_row + effective_chunk_size, len(df))
        batch = df.iloc[start_row:end_row]
        
        if effective_chunk_size == 1:
            row = batch.iloc[0]
            field_lines = []
            for col, val in row.items():
                if pd.isna(val):
                    continue
                cleaned = _clean_csv_cell(val, drop_noise=True)
                if cleaned is not None:
                    field_lines.append(f"{col}: {cleaned}")
            chunk_text = "\n".join(field_lines)
        else:
            row_texts = []
            for _, row in batch.iterrows():
                pairs = []
                for col, val in row.items():
                    if pd.isna(val):
                        continue
                    cleaned = _clean_csv_cell(val, drop_noise=False)
                    if cleaned is not None:
                        pairs.append(f"{col}: {cleaned}")
                if pairs:
                    row_texts.append(" | ".join(pairs))
            chunk_text = "\n".join(row_texts)

        if not chunk_text.strip():
            continue

        chunk_index = start_row // effective_chunk_size
        
        chunks.append({
            "text": chunk_text,
            "metadata": {
                "source_file": source_name,
                "source_type": "csv",
                "rows": f"{start_row + 1}-{end_row}" if start_row + 1 != end_row else str(start_row + 1),
                "chunk_index": chunk_index,
            },
        })
    
    logger.info(f"CSV parsed: {len(chunks)} chunks from {len(df)} rows (batch size {effective_chunk_size})")
    return chunks


def parse_pdf(file_path: str, chunk_size: int = 200) -> List[Dict[str, Any]]:
    """
    Parse a PDF file into line-preserving text chunks.

    Supports `pdfplumber`, `PyPDF2`, or `pypdf` depending on which is available.
    Text is extracted page-by-page and grouped by lines up to `chunk_size` words
    so headings, bullet items, and section boundaries remain intact.

    Args:
        file_path: Path to the PDF file.
        chunk_size: Approximate maximum number of words per chunk.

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

    def _emit_pdf_chunk(page_num: int, chunk_lines: List[str]) -> None:
        nonlocal chunk_index
        chunk_text = "\n".join(chunk_lines).strip()
        if chunk_text:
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

    for page_num, text in pages_text:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        current_lines: List[str] = []
        current_words = 0

        for line in lines:
            line_words = line.split()
            if len(line_words) > chunk_size:
                if current_lines:
                    _emit_pdf_chunk(page_num, current_lines)
                    current_lines = []
                    current_words = 0
                for start in range(0, len(line_words), chunk_size):
                    _emit_pdf_chunk(page_num, [" ".join(line_words[start : start + chunk_size])])
                continue

            if current_lines and current_words + len(line_words) > chunk_size:
                _emit_pdf_chunk(page_num, current_lines)
                current_lines = []
                current_words = 0

            current_lines.append(line)
            current_words += len(line_words)

        if current_lines:
            _emit_pdf_chunk(page_num, current_lines)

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


def parse_json(file_path: str) -> List[Dict[str, Any]]:
    """
    Parse a JSON file into text chunks.

    Strategy
    --------
    - If the JSON is a **list of objects**, each object becomes its own chunk,
      serialised as ``key: value`` pairs (similar to CSV rows) so that
      fine-grained retrieval works (e.g. each product, FAQ entry, or record is
      individually searchable).
    - If the JSON is a **single object** (dict), its top-level keys become
      individual chunks when the value is non-trivial (list / dict), or the
      entire object is emitted as one chunk when it is small and flat.
    - Any other JSON value (string, number, array of primitives) is serialised
      to text and emitted as a single chunk.

    Args:
        file_path: Path to the JSON file.

    Returns:
        List of chunk dicts with 'text' and 'metadata'.
    """
    logger.info(f"Parsing JSON: {file_path}")
    source_name = Path(file_path).name

    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        raw = f.read().strip()

    # Auto-detect JSONL (JSON Lines): each non-empty line is a separate JSON object.
    # Detection heuristic: try standard json.loads first; if it raises "Extra data"
    # (meaning there is more than one top-level value), fall back to JSONL parsing.
    data = None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        if "Extra data" in str(exc) or data is None:
            # Try JSONL: parse each non-empty line independently
            lines = [l.strip() for l in raw.splitlines() if l.strip()]
            parsed_lines = []
            errors = []
            for i, line in enumerate(lines, 1):
                try:
                    parsed_lines.append(json.loads(line))
                except json.JSONDecodeError as line_exc:
                    errors.append(f"line {i}: {line_exc}")
            if not parsed_lines:
                raise ValueError(
                    f"Invalid JSON/JSONL file '{source_name}': {exc}"
                ) from exc
            if errors:
                logger.warning(
                    "JSONL parse: %d lines OK, %d skipped (%s…)",
                    len(parsed_lines), len(errors), errors[0],
                )
            data = parsed_lines
        else:
            raise ValueError(f"Invalid JSON file '{source_name}': {exc}") from exc

    chunks: List[Dict[str, Any]] = []

    def _obj_to_text(obj: Any) -> str:
        """
        Flatten a dict to a readable key-value string.
        If the object has a 'retrieval_text' field, prefer that as the primary
        text since it was designed to be embedded (self-contained paragraph).
        Still append key fields so structured lookups (price, name) also work.
        """
        if not isinstance(obj, dict):
            return str(obj)

        # If a pre-built retrieval_text exists, use it as the base
        retrieval_text = obj.get("retrieval_text", "")

        # Also build a structured summary for exact-match lookups
        parts = []
        for k, v in obj.items():
            if k in ("retrieval_text", "verification", "sources") or k.startswith("_"):
                continue
            if v in (None, "", [], {}):
                continue
            if isinstance(v, list):
                v_str = ", ".join(str(i) for i in v if i not in (None, ""))
            elif isinstance(v, dict):
                # Flatten one level of nested dict
                v_str = "; ".join(
                    f"{sk}: {sv}" for sk, sv in v.items()
                    if sv not in (None, "", [], {}) and not sk.startswith("_")
                )
            else:
                v_str = str(v)
            if v_str:
                parts.append(f"{k}: {v_str}")

        structured = " | ".join(parts)

        if retrieval_text:
            # Combine: retrieval text first (best for semantic search),
            # then structured fields (best for exact/keyword lookup)
            return f"{retrieval_text}\n{structured}"
        return structured

    def _add_chunk(text: str, chunk_index: int, extra_meta: Optional[Dict[str, Any]] = None) -> None:
        if not text.strip():
            return
        meta: Dict[str, Any] = {
            "source_file": source_name,
            "source_type": "json",
            "chunk_index": chunk_index,
        }
        if extra_meta:
            meta.update(extra_meta)
        chunks.append({"text": text, "metadata": meta})

    if isinstance(data, list):
        # List of items → one chunk per item
        for idx, item in enumerate(data):
            _add_chunk(_obj_to_text(item), chunk_index=idx)
    elif isinstance(data, dict):
        total_chars = len(json.dumps(data))

        # -------------------------------------------------------------------
        # Priority 1: Detect a "records list" pattern — a top-level key whose
        # value is a non-empty list of dicts (e.g. "medicines", "products",
        # "records", "items"). This always wins regardless of total size, so
        # that structured KB files are chunked per-record from the start.
        # -------------------------------------------------------------------
        record_keys = [
            k for k, v in data.items()
            if isinstance(v, list) and v and isinstance(v[0], dict)
        ]

        if record_keys:
            idx = 0
            # Collect non-record fields (e.g. "metadata") into a context chunk
            meta_parts = {k: v for k, v in data.items() if k not in record_keys}
            if meta_parts:
                _add_chunk(_obj_to_text(meta_parts), chunk_index=idx,
                           extra_meta={"section": "metadata"})
                idx += 1

            # One chunk per record in every record-list key
            for key in record_keys:
                for elem in data[key]:
                    _add_chunk(_obj_to_text(elem), chunk_index=idx,
                               extra_meta={"section": key})
                    idx += 1

        elif total_chars <= 2000:
            # Priority 2: Small flat dict — single chunk
            _add_chunk(_obj_to_text(data), chunk_index=0)

        else:
            # Priority 3: Large flat dict — split by top-level key
            idx = 0
            for key, value in data.items():
                if isinstance(value, list):
                    for elem in value:
                        text = f"{key}: {_obj_to_text(elem)}"
                        _add_chunk(text, chunk_index=idx, extra_meta={"section": key})
                        idx += 1
                else:
                    text = f"{key}: {_obj_to_text(value)}"
                    _add_chunk(text, chunk_index=idx, extra_meta={"section": key})
                    idx += 1
    else:
        # Primitive or unexpected top-level type
        _add_chunk(str(data), chunk_index=0)

    logger.info(f"JSON parsed: {len(chunks)} chunks from {source_name}")
    return chunks


def parse_file(file_path: str) -> List[Dict[str, Any]]:
    """
    Auto-detect file format and parse into text chunks.
    
    Supported formats: .csv, .pdf, .docx, .txt, .md, .json
    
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
        ".json": parse_json,
    }
    
    parser = parser_map.get(suffix)
    if parser is None:
        raise ValueError(
            f"Unsupported file format: '{suffix}'. "
            f"Supported formats: {', '.join(parser_map.keys())}"
        )
    
    return parser(file_path)
