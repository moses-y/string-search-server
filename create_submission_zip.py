#!/usr/bin/env python3
"""Create submission zip file with required files and directories."""

import os
import zipfile
from pathlib import Path
from typing import List, Set

def get_files_to_include() -> Set[str]:
    """Get set of files and directories to include in submission."""
    return {
        'src/server.py',
        'src/client.py',
        'src/benchmark.py',
        'src/search_algorithms.py',
        'src/__init__.py',
        'tests/test_server.py',
        'tests/__init__.py',
        'config/server.conf',
        'config/string-search.service',
        'config/ssl/server.crt',
        'config/ssl/server.key',
        '200k.txt',
        'README.md',
        'requirements.txt',
        'requirements.lock.txt',
        'mypy.ini'
    }

def should_exclude(path: str) -> bool:
    """Check if path should be excluded."""
    exclude_patterns = {
        'report_generator.py',
        'benchmark_results',
        'venv',
        '.mypy_cache',
        '.pytest_cache',
        '.venv',
        '.vscode',
        'plan.md',
        'PRD.md',
        'reporting_templates.md',
        'Algorithmic Sciences - Introductory Task.md',
        '__pycache__',
        '.git'
    }
    
    return any(pattern in path for pattern in exclude_patterns)

def create_submission_zip() -> None:
    """Create submission zip file with required files."""
    base_dir = Path(__file__).parent
    zip_path = base_dir / 'submission.zip'
    include_files = get_files_to_include()
    
    print(f"Creating submission zip at: {zip_path}")
    
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        # Add specified files
        for file_path in include_files:
            abs_path = base_dir / file_path
            if abs_path.exists():
                print(f"Adding: {file_path}")
                zf.write(abs_path, file_path)
            else:
                print(f"Warning: File not found: {file_path}")

    print("\nZip file created successfully!")
    print(f"\nIncluded files:")
    with zipfile.ZipFile(zip_path, 'r') as zf:
        for file in zf.namelist():
            print(f"- {file}")

if __name__ == '__main__':
    create_submission_zip()