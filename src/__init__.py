"""String search server package."""

import sys
from pathlib import Path
# Path manipulation for sibling imports
# running scripts from certain contexts.
# Structure the project or PYTHONPATH to avoid this in __init__.py.
# This ensures the project root is in sys.path.
_project_root = Path(__file__).parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from .search_algorithms import (  # noqa: E402
    SearchAlgorithm,
    SearchResult,
    SimpleSearch,
    MemoryMappedSearch,
    SetBasedSearch,
    RegexSearch,
    GrepSearch,
    BoyerMooreSearch,  # Add the new algorithm
    create_search_algorithm
)
from .client import StringSearchClient  # noqa: E402
from .server import StringSearchServer  # noqa: E402

__all__ = [
    'SearchAlgorithm',
    'SearchResult',
    'SimpleSearch',
    'MemoryMappedSearch',
    'SetBasedSearch',
    'RegexSearch',
    'GrepSearch',
    'BoyerMooreSearch',  # Add to __all__
    'StringSearchClient',
    'StringSearchServer',
    'create_search_algorithm',
]
