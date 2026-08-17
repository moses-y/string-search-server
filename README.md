# High-Performance String Search Server

A high-performance TCP server for searching strings in text files with SSL support and extensive configuration options.

## Features

- Fast string searching with multiple algorithm implementations
- SSL authentication support with configurable security settings
- Concurrent connection handling with efficient multithreading
- Configurable file reading behavior (reread on query or cached)
- Comprehensive error handling and detailed logging
- Extensive test coverage
- PEP8 compliant with full type annotations

## Requirements

The project requires Python 3.11+ and the following packages:

- See `requirements.txt` for production dependencies
- See `requirements.lock.txt` for specific version constraints

## Installation

For quick local setup:

1. Create a Python virtual environment:
```bash
python -m venv .venv
source .venv/bin/activate  # On Linux
# or
.venv\Scripts\activate     # On Windows
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

For detailed production deployment instructions on Linux systems, including daemon setup, security configurations, and SSL setup, please see [INSTALL.md](INSTALL.md).

## Configuration

Create a configuration file based on the example in `config/server.conf`:

```ini
[search]
file_path=/path/to/your/search/file.txt
reread_on_query=false

[server]
host=localhost
port=44445

[security]
ssl_enabled=true
cert_path=/path/to/cert.pem
key_path=/path/to/key.pem
```

## Usage

### Starting the Server

```bash
python -m src.server config/server.conf
```

### Using the Client

```bash
python -m src.client --host localhost --port 44445 --ssl true --query "search string"
```

## Running Tests

```bash
pytest tests/
```

For test coverage:
```bash
pytest --cov=src tests/
```

## Performance Optimization

The server implements multiple search algorithms optimized for different scenarios:

1. Set-based search - Optimal for cached mode with small to medium files
2. Memory-mapped search - Best for large files with frequent access
3. Simple search - Efficient for small files
4. Regex search - Flexible pattern matching for complex queries
5. Grep-based search - Utilizes system grep for compatibility

See the performance report in `benchmark_results/reports/string_search_performance_report.pdf` for detailed benchmarks.

## Project Structure

- `src/` - Source code
  - `server.py` - Main server implementation
  - `client.py` - Client for testing and usage
  - `search_algorithms.py` - Search algorithm implementations
  - `benchmark.py` - Performance testing utilities
- `tests/` - Test suite
- `config/` - Configuration files and SSL certificates
- `200k.txt` - Sample search file for testing

## Security

- SSL authentication between server and client
- Buffer overflow protection
- Configurable SSL settings
- Input validation and sanitization
- Proper error handling for malformed requests

## License

Copyright (c) 2025. All rights reserved.