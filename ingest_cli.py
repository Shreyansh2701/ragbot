#!/usr/bin/env python3
"""
CLI tool for ingesting knowledge base files into the vector store.

Usage:
    # Ingest a single file
    python ingest_cli.py path/to/file.csv
    
    # Ingest all supported files in a directory
    python ingest_cli.py path/to/knowledge/
    
    # Ingest multiple files
    python ingest_cli.py file1.csv file2.pdf file3.docx
"""

import argparse
import sys
import json
from pathlib import Path

# Configure logging before importing app modules
import logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

from app.ingestion import ingest_file, ingest_directory


def main():
    parser = argparse.ArgumentParser(
        description="Ingest knowledge base files into the GlobalChatbot vector store.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    python ingest_cli.py knowledge/employees.csv
    python ingest_cli.py knowledge/
    python ingest_cli.py doc1.pdf doc2.docx data.csv
        """,
    )
    parser.add_argument(
        "paths",
        nargs="+",
        help="File(s) or directory to ingest. Supported formats: .csv, .pdf, .docx",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output results as JSON",
    )
    
    args = parser.parse_args()
    all_results = []
    
    for path_str in args.paths:
        path = Path(path_str)
        
        if path.is_dir():
            results = ingest_directory(str(path))
            all_results.extend(results)
        elif path.is_file():
            try:
                result = ingest_file(str(path))
                all_results.append(result)
            except ValueError as e:
                print(f"Error: {e}", file=sys.stderr)
                all_results.append({
                    "file": path.name,
                    "chunks": 0,
                    "status": f"error: {str(e)}",
                })
        else:
            print(f"Warning: '{path_str}' not found, skipping.", file=sys.stderr)
    
    # Print results
    if args.json:
        print(json.dumps(all_results, indent=2))
    else:
        print("\n" + "=" * 60)
        print("INGESTION RESULTS")
        print("=" * 60)
        total_chunks = 0
        for r in all_results:
            status_icon = "✅" if r["status"] == "success" else "❌"
            print(f"  {status_icon} {r['file']}: {r['chunks']} chunks ({r['status']})")
            if r["status"] == "success":
                total_chunks += r["chunks"]
        print(f"\nTotal: {len(all_results)} files, {total_chunks} chunks ingested")
        print("=" * 60)


if __name__ == "__main__":
    main()
