#!/usr/bin/env python3
"""
Test suite for the string search server.

This module covers core functionality, performance benchmarks, SSL
configurations, and various edge cases to ensure the server operates reliably.
"""

import datetime
import logging
import os
import shutil
import socket
import ssl
import tempfile
import threading
import time
import platform
from contextlib import closing
from pathlib import Path
from typing import Any, Generator, List, Tuple, Union, Callable

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

# Assuming src is directly accessible or in PYTHONPATH
from src.client import (  # pylint: disable=import-error,wrong-import-position
    StringSearchClient,
)
from src.server import (  # pylint: disable=import-error,wrong-import-position
    StringSearchServer,
)


# Configure basic logging for tests
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - [%(threadName)s] - %(message)s"
)
LOGGER = logging.getLogger(__name__)

# Constants
SERVER_HOST = "localhost"
SERVER_PORT = 44445  # Ensure this matches server's default or test config
SERVER_START_TIMEOUT = 5.0  # Increased timeout for server startup
DEFAULT_CONFIG_DIR = Path(tempfile.gettempdir()) / "test_string_search_config"
DEFAULT_CERT_DIR = DEFAULT_CONFIG_DIR / "ssl_test_certs"
DEFAULT_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
DEFAULT_CERT_DIR.mkdir(parents=True, exist_ok=True)


def wait_for_server(
    host: str, port: int, timeout: float = SERVER_START_TIMEOUT
) -> None:
    """
    Wait for the server to start accepting connections.

    Args:
        host: The server host.
        port: The server port.
        timeout: Maximum time to wait in seconds.

    Raises:
        TimeoutError: If the server does not start within the timeout period.
    """
    LOGGER.info("Waiting for server at %s:%s to start...", host, port)
    start_time = time.monotonic()
    while time.monotonic() - start_time < timeout:
        try:
            with closing(
                socket.create_connection((host, port), timeout=0.5)
            ):
                LOGGER.info("Server at %s:%s is up.", host, port)
                return
        except (ConnectionRefusedError, socket.timeout, socket.error) as e:
            LOGGER.debug(
                "Server not yet up (%s:%s): %s. Retrying...", host, port, e
            )
            time.sleep(0.2)
    raise TimeoutError(
        f"Server at {host}:{port} failed to start within {timeout} seconds."
    )


def find_free_port() -> int:
    """Find a free port to use for testing."""
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
        s.bind(('', 0))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def self_signed_certs() -> Generator[Tuple[Path, Path], None, None]:
    """
    Generates self-signed SSL certificate and key for testing.

    These are session-scoped to avoid regenerating for every test.
    Cleans them up afterwards.

    Yields:
        A tuple containing paths to the certificate file and key file.
    """
    DEFAULT_CERT_DIR.mkdir(parents=True, exist_ok=True)
    cert_path = DEFAULT_CERT_DIR / "test_server.crt"
    key_path = DEFAULT_CERT_DIR / "test_server.key"

    if not (cert_path.exists() and key_path.exists()):  # Generate if not there
        LOGGER.info(
            "Generating self-signed SSL certificate for testing at %s",
            DEFAULT_CERT_DIR
        )
        private_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048,
        )
        subject = issuer = x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME, "localhost_test_server")
        ])
        cert_builder = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(private_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(
                datetime.datetime.utcnow() - datetime.timedelta(days=1)
            )
            # Shorter validity for tests
            .not_valid_after(
                datetime.datetime.utcnow() + datetime.timedelta(days=30)
            )
            .add_extension(
                # Self-signed CA
                x509.BasicConstraints(ca=True, path_length=None), critical=True
            )
        )
        cert = cert_builder.sign(private_key, hashes.SHA256())

        with open(key_path, "wb") as f_key:
            f_key.write(
                private_key.private_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PrivateFormat.PKCS8,  # Modern format
                    encryption_algorithm=serialization.NoEncryption(),
                )
            )
        with open(cert_path, "wb") as f_cert:
            f_cert.write(cert.public_bytes(serialization.Encoding.PEM))
        LOGGER.info("Self-signed SSL certificate generated.")
    else:
        LOGGER.info(
            "Using existing self-signed SSL certificate from %s",
            DEFAULT_CERT_DIR
        )

    yield cert_path, key_path


@pytest.fixture(scope="session", autouse=True)
def cleanup_generated_files() -> Generator[None, None, None]:
    """
    Cleans up generated files after all tests in a session.
    """
    yield  # Tests run here
    LOGGER.info("Cleaning up generated test files and directories...")
    if DEFAULT_CERT_DIR.exists():
        try:
            shutil.rmtree(DEFAULT_CERT_DIR)
            LOGGER.info(
                "Removed test certificate directory: %s", DEFAULT_CERT_DIR
            )
        except OSError as e:
            LOGGER.error(
                "Error removing test certificate directory %s: %s",
                DEFAULT_CERT_DIR, e
            )

    # Clean up base config directory if empty
    if DEFAULT_CONFIG_DIR.exists() and not any(DEFAULT_CONFIG_DIR.iterdir()):
        try:
            DEFAULT_CONFIG_DIR.rmdir()
            LOGGER.info(
                "Removed empty base config directory: %s", DEFAULT_CONFIG_DIR
            )
        except OSError as e:
            LOGGER.error(
                "Error removing base config directory %s: %s",
                DEFAULT_CONFIG_DIR, e
            )


@pytest.fixture
def sample_file_content() -> List[str]:
    """Provides standard content for the sample file."""
    # Generate 250,000 lines to ensure all test strings exist
    return [f"test string {i}\n" for i in range(1, 250000)]


@pytest.fixture
def sample_file(sample_file_content: List[str]) -> Generator[str, None, None]:
    """
    Creates a temporary file with sample data for testing.

    Args:
        sample_file_content: List of strings to write to the file.

    Yields:
        The path (str) to the temporary file.
    """
    with tempfile.NamedTemporaryFile(
        mode="w", delete=False, encoding="utf-8"
    ) as tmp_file:
        tmp_file.writelines(sample_file_content)
        file_path = tmp_file.name
    LOGGER.debug("Created sample file: %s", file_path)
    yield file_path
    try:
        os.unlink(file_path)
        LOGGER.debug("Removed sample file: %s", file_path)
    except OSError as e:
        LOGGER.error("Error removing sample file %s: %s", file_path, e)


def create_test_config_file(
    file_path_to_search: str,
    reread_on_query: bool = False,
    ssl_enabled: bool = False,
    cert_path: Union[str, Path, None] = None,
    key_path: Union[str, Path, None] = None,
    port: int = SERVER_PORT
) -> str:
    """Helper to create a temporary server configuration file."""
    # Convert to absolute path to avoid relative path issues
    abs_file_path = os.path.abspath(file_path_to_search)

    config_content = f"""
[search]
linuxpath = {abs_file_path}
reread_on_query = {str(reread_on_query).lower()}
algorithm = mmap

[server]
host = {SERVER_HOST}
port = {port}

[security]
ssl_enabled = {str(ssl_enabled).lower()}
"""
    if ssl_enabled:
        if not cert_path or not key_path:
            raise ValueError(
                "Certificate and key paths must be provided if SSL is enabled."
            )
        # Convert to absolute paths
        abs_cert_path = os.path.abspath(str(cert_path))
        abs_key_path = os.path.abspath(str(key_path))
        config_content += f"cert_path = {abs_cert_path}\n"
        config_content += f"key_path = {abs_key_path}\n"

    with tempfile.NamedTemporaryFile(
        mode="w", delete=False, suffix=".conf", encoding="utf-8"
    ) as tmp_conf:
        tmp_conf.write(config_content)
        config_file_path = tmp_conf.name
    LOGGER.debug("Created test config file: %s", config_file_path)
    return config_file_path


ServerManagerFixture = Callable[..., Tuple[StringSearchServer,
                                           StringSearchClient]]


@pytest.fixture
def server_instance_manager(
    request: Any, sample_file: str, self_signed_certs: Tuple[Path, Path]
) -> Generator[ServerManagerFixture, None, None]:  # type: ignore[type-arg]
    """
    Manages server instances for tests.
    Allows parameterization for SSL and REREAD_ON_QUERY.
    """
    reread_param = getattr(request, "param", {}).get("reread", False)
    ssl_param = getattr(request, "param", {}).get("ssl", False)

    active_servers: List[StringSearchServer] = []
    active_threads: List[threading.Thread] = []
    temp_config_files: List[str] = []

    def _start_server(
        reread_override: bool = reread_param,
        ssl_override: bool = ssl_param,
        custom_port: int = SERVER_PORT
    ) -> Tuple[StringSearchServer, StringSearchClient]:
        cert_p, key_p = self_signed_certs
        config_path = create_test_config_file(
            sample_file,
            reread_on_query=reread_override,
            ssl_enabled=ssl_override,
            cert_path=cert_p if ssl_override else None,
            key_path=key_p if ssl_override else None,
            port=custom_port
        )
        temp_config_files.append(config_path)

        server = StringSearchServer(config_path)
        # Pass the correct cert_path for client SSL verification
        # If SSL is enabled for the server
        client_cert_path = str(cert_p) if ssl_override else None
        client = StringSearchClient(
            SERVER_HOST,
            custom_port,
            use_ssl=ssl_override,
            cert_path=client_cert_path  # Pass CA cert to client
        )

        server_thread = threading.Thread(
            target=server.start, name=f"TestServerThread-{custom_port}"
        )
        server_thread.daemon = True
        server_thread.start()
        active_servers.append(server)
        active_threads.append(server_thread)

        try:
            wait_for_server(SERVER_HOST, custom_port)
        except TimeoutError:
            LOGGER.error(
                "Server failed to start for test. Stopping attempted server."
            )
            server.stop()
            server_thread.join(timeout=1.0)
            raise  # Re-raise the TimeoutError to fail the test

        return server, client

    yield _start_server

    LOGGER.debug(
        "Cleaning up server instances from server_instance_manager..."
        )
    for server in active_servers:
        server.stop()
    for thread in active_threads:
        thread.join(timeout=2.0)
        if thread.is_alive():
            LOGGER.warning(
                "Server thread %s did not stop cleanly.", thread.name
                )
    for conf_path in temp_config_files:
        try:
            os.unlink(conf_path)
        except OSError as e:
            LOGGER.error(
                "Error removing temp config file %s: %s", conf_path, e
            )


# --- Test Cases ---

def test_server_initialization(sample_file: str) -> None:
    """Test server initialization with a valid configuration file."""
    config_path = create_test_config_file(sample_file)
    try:
        server = StringSearchServer(config_path)
        assert server._file_path == Path(sample_file), \
            "File path not set correctly."
        assert hasattr(server, "_reread_on_query"), \
            "Attribute _reread_on_query missing."
        assert hasattr(server, "_use_ssl"), "Attribute _use_ssl missing."
        assert server._port == SERVER_PORT, "Default port not set correctly."
    finally:
        os.unlink(config_path)


@pytest.mark.parametrize(
    "server_instance_manager",
    [{"reread": False, "ssl": False}],
    indirect=True
)
def test_string_found(server_instance_manager: ServerManagerFixture) -> None:
    """Test searching for an existing string (non-SSL, no reread)."""
    _server, client = server_instance_manager()
    response, _ = client.search_string("test string 1")
    assert "STRING EXISTS" in response, \
        f"Expected 'STRING EXISTS', got '{response}'"


@pytest.mark.parametrize(
    "server_instance_manager",
    [{"reread": False, "ssl": False}],
    indirect=True
)
def test_string_not_found(server_instance_manager: ServerManagerFixture) -> None:
    """Test searching for a non-existent string."""
    _server, client = server_instance_manager()
    response, _ = client.search_string("nonexistent string")
    assert "STRING NOT FOUND" in response, \
        f"Expected 'STRING NOT FOUND', got '{response}'"


@pytest.mark.parametrize(
    "server_instance_manager",
    [{"reread": False, "ssl": False}],
    indirect=True
)
def test_empty_string_search(server_instance_manager: ServerManagerFixture) -> None:
    """Test searching for an empty string."""
    _server, client = server_instance_manager()
    response, _ = client.search_string("")
    # Assuming "NOT FOUND" is the expected behavior for an empty query.
    assert "STRING NOT FOUND" in response, \
        f"Expected 'STRING NOT FOUND' for empty query, got '{response}'"


@pytest.mark.parametrize(
    "server_instance_manager",
    [{"reread": False, "ssl": False}],
    indirect=True
)
def test_partial_match_not_found(server_instance_manager: ServerManagerFixture) -> None:
    """Test that partial matches are not considered full matches."""
    _server, client = server_instance_manager()
    response, _ = client.search_string("test string")  # Partial
    assert "STRING NOT FOUND" in response, \
        f"Partial match incorrectly found: '{response}'"


@pytest.mark.parametrize(
    "server_instance_manager",
    [{"reread": False, "ssl": False}],
    indirect=True
)
def test_max_payload_size(server_instance_manager: ServerManagerFixture) -> None:
    """Test handling of a query at the maximum payload size."""
    _server, client = server_instance_manager()
    long_string = "x" * 1024
    response, _ = client.search_string(long_string)
    assert "STRING NOT FOUND" in response, \
        f"Max payload query failed: '{response}'"


@pytest.mark.parametrize(
    "server_instance_manager",
    [{"reread": False, "ssl": False}],
    indirect=True
)
def test_null_byte_stripping(server_instance_manager: ServerManagerFixture) -> None:
    """Test that null bytes in the query are properly stripped."""
    _server, client = server_instance_manager()
    response, _ = client.search_string("test string 1\x00\x00")
    assert "STRING EXISTS" in response, \
        f"Null byte stripping failed: '{response}'"


@pytest.mark.parametrize(
    "server_instance_manager",
    [{"reread": True, "ssl": False}],
    indirect=True
)
def test_reread_on_query(
    server_instance_manager: ServerManagerFixture, sample_file: str
) -> None:
    """Test REREAD_ON_QUERY=True behavior."""
    _server, client = server_instance_manager(reread_override=True)

    response, _ = client.search_string("test string 2")
    assert "STRING EXISTS" in response, \
        "Initial string not found with reread=True."

    new_dynamic_string = f"new dynamic string {time.time_ns()}"
    with open(sample_file, "a", encoding="utf-8") as f:
        f.write(f"{new_dynamic_string}\n")
    LOGGER.info(
        "Appended '%s' to sample file %s", new_dynamic_string, sample_file
    )

    response, _ = client.search_string(new_dynamic_string)
    assert "STRING EXISTS" in response, \
        f"Newly added string '{new_dynamic_string}' not found with reread=True"

    response, _ = client.search_string("test string 1")
    assert "STRING EXISTS" in response, \
        "Old string not found after file modification with reread=True."


@pytest.mark.parametrize(
    "server_instance_manager",
    [{"reread": False, "ssl": False}],
    indirect=True
)
def test_concurrent_connections(server_instance_manager: ServerManagerFixture) -> None:
    """Test handling of multiple concurrent client connections."""
    _server_obj, _first_client = server_instance_manager()

    num_clients = 10
    clients = [
        StringSearchClient(SERVER_HOST,
                           SERVER_PORT,
                           use_ssl=False) for _ in range(num_clients)
    ]
    results: list[str] = []
    result_lock = threading.Lock()

    def run_client_query(
            client_instance: StringSearchClient, query: str) -> None:
        try:
            resp, _ = client_instance.search_string(query)
            with result_lock:
                results.append(resp.split("\n")[0].strip())
        except Exception as e:  # pylint: disable=broad-except
            LOGGER.error("Client query failed in concurrent test: %s", e)
            with result_lock:
                results.append(f"ERROR: {e}")

    threads = [
        threading.Thread(target=run_client_query, args=(c, "test string 10"))
        for c in clients
    ]

    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10.0)

    assert len(results) == num_clients, "Not all client threads completed."
    assert all(res == "STRING EXISTS" for res in results), \
        f"Not all concurrent queries succeeded. Results: {results}"


@pytest.mark.parametrize(
    "server_instance_manager",
    [{"reread": False, "ssl": False}],
    indirect=True
)
def test_performance_cached_reads(server_instance_manager: ServerManagerFixture) -> None:
    """Test search performance with REREAD_ON_QUERY=False (cached)."""
    _server, client = server_instance_manager()
    client.search_string("test string 1")  # Warm-up

    start_perf_time = time.perf_counter()
    response, _ = client.search_string("test string 50")
    end_perf_time = time.perf_counter()
    execution_time_ms = (end_perf_time - start_perf_time) * 1000

    LOGGER.info("Cached read performance: %.3f ms", execution_time_ms)
    assert "STRING EXISTS" in response, \
        "String not found in cached performance test."
    assert execution_time_ms < 5.0, \
        "Cached read performance exceeded threshold."


@pytest.mark.parametrize(
    "server_instance_manager",
    [{"reread": True, "ssl": False}],
    indirect=True
)
def test_performance_reread_mode(
    server_instance_manager: ServerManagerFixture,
    sample_file_content: List[str]
) -> None:
    """Test search performance with REREAD_ON_QUERY=True."""
    _server, client = server_instance_manager(reread_override=True)
    query_string = f"test string {len(sample_file_content) - 5}"
    time.sleep(0.1)  # Allow server to be fully ready

    start_perf_time = time.perf_counter()
    response, _ = client.search_string(query_string)
    end_perf_time = time.perf_counter()
    execution_time_ms = (end_perf_time - start_perf_time) * 1000

    LOGGER.info(
        "Reread mode performance for query '%s': %.3f ms",
        query_string, execution_time_ms
    )
    assert "STRING EXISTS" in response, \
        f"String '{query_string}' not found in reread performance test."
    assert execution_time_ms < 40.0, \
        "Reread mode performance exceeded 40ms threshold."


def test_algorithm_selection_logic(sample_file: str) -> None:
    """Test server correctly selects search algorithms."""
    config_path_cached = create_test_config_file(
        sample_file, reread_on_query=False
    )
    try:
        server_cached = StringSearchServer(config_path_cached)
        algo_name = server_cached.search_algorithm.__class__.__name__
        assert algo_name in ["MemoryMappedSearch", "SetBasedSearch"], \
            f"Unexpected algorithm for cached mode: {algo_name}"
    finally:
        os.unlink(config_path_cached)

    config_path_reread = create_test_config_file(
        sample_file, reread_on_query=True
    )
    try:
        server_reread = StringSearchServer(config_path_reread)
        algo_name = server_reread.search_algorithm.__class__.__name__
        assert algo_name == "MemoryMappedSearch", \
            f"Unexpected algorithm for reread mode: {algo_name}"
    finally:
        os.unlink(config_path_reread)


@pytest.mark.parametrize(
    "server_instance_manager",
    [{"reread": False, "ssl": True}],
    indirect=True
)
def test_ssl_connection_successful(
    server_instance_manager: ServerManagerFixture,
    self_signed_certs: Tuple[Path, Path]
) -> None:
    """Test a successful SSL connection."""
    cert_path, _ = self_signed_certs
    _server, client_ssl = server_instance_manager(ssl_override=True)

    # Client's StringSearchClient should already be configured with cert_path
    # by the server_instance_manager if ssl_override is True.
    # We might need to adjust client's SSL context for hostname verification
    # if the cert's CN doesn't match SERVER_HOST perfectly
    # (e.g. "localhost_test_server" vs "localhost")

    if client_ssl._context:
        # Check if context exists (it should if use_ssl=True)
        # For self-signed certs where CN might
        # Be specific like "localhost_test_server"
        # and we connect to "localhost", disable hostname check.
        # In production, ensure CN matches hostname.
        client_ssl._context.check_hostname = False
        # The client should have load_verify_locations(cafile=cert_path)
        # called in its _create_ssl_context if cert_path provided during init.

    LOGGER.info(
        "Attempting SSL connection to server with client trusting: %s",
        cert_path
    )
    try:
        response, _ = client_ssl.search_string("test string 123")
        assert "STRING EXISTS" in response, \
            f"SSL connection test failed to find string: '{response}'"
        LOGGER.info("SSL connection test successful.")
    except ssl.SSLCertVerificationError as e:
        LOGGER.error(
            "SSL Certificate Verification Error: %s. Client might not be "
            "correctly configured to trust the server's self-signed cert. "
            "Client cert_path: %s", e, client_ssl.cert_path
        )
        pytest.fail(f"SSL Certificate Verification Error: {e}")
    except ConnectionRefusedError as e:
        LOGGER.error(
            "Connection refused during SSL test. Is SSL server running? %s", e
        )
        pytest.fail(f"Connection refused during SSL test: {e}")
    except Exception as e:  # pylint: disable=broad-except
        LOGGER.error(
            "An unexpected error occurred during SSL connection test: %s", e
        )
        pytest.fail(f"Unexpected error during SSL test: {e}")


@pytest.mark.skip(reason="Complex scenario, implement if specific need arises")
def test_server_reconfig_and_restart(
    sample_file: str, server_instance_manager: ServerManagerFixture
    # pylint: disable=unused-argument
) -> None:
    """Test server behavior after stopping, changing config, and restarting."""
    # server1, client1 = server_instance_manager(reread_override=False)
    # response1, _ = client1.search_string("test string 1")
    # assert "STRING EXISTS" in response1
    # server1.stop()
    LOGGER.info(
        "Scenario: Server reconfig and restart - not fully implemented."
    )


@pytest.mark.parametrize(
    "server_instance_manager",
    [{"reread": False, "ssl": False}],
    indirect=True
)
def test_malformed_queries(server_instance_manager: ServerManagerFixture) -> None:
    """Test server handling of malformed queries."""
    _server, client = server_instance_manager()

    # Test with binary data
    binary_data = bytes([0x00, 0xFF, 0x7F, 0x80])
    response, _ = client.search_string(
        binary_data.decode('utf-8', errors='replace'))
    assert "STRING NOT FOUND" in response or "ERROR" in response

    # Test with very long query (potential buffer overflow)
    very_long_query = "A" * 10000
    response, _ = client.search_string(very_long_query)
    assert "STRING NOT FOUND" in response or "ERROR" in response


def test_invalid_file_path() -> None:
    """Test server behavior when a file becomes invalid after server startup"""
    # Create a temporary file that will exist during server startup
    with tempfile.NamedTemporaryFile(mode="w", delete=False, encoding="utf-8") as tmp_file:
        tmp_file.write("test string for invalid path test\n")
        file_path = tmp_file.name

    # Make sure the file exists
    assert os.path.exists(file_path), "Test file was not created properly"

    config_path = create_test_config_file(
        file_path,
        reread_on_query=True,
        ssl_enabled=False
        )
    server = None
    server_thread = None

    try:
        # Create server with valid file path
        server = StringSearchServer(config_path)
        server_thread = threading.Thread(target=server.start)
        server_thread.daemon = True
        server_thread.start()

        # Give server time to start
        wait_for_server(SERVER_HOST, SERVER_PORT)

        # Skip the initial verification and test the invalid file scenario
        # Delete the file to simulate it becoming invalid
        os.unlink(file_path)
        assert not os.path.exists(file_path), "Failed to delete test file"

        # Server should handle the now-invalid file when reread_on_query=True
        client = StringSearchClient(SERVER_HOST, SERVER_PORT, use_ssl=False)
        response, _ = client.search_string("any test string")

        # The server should respond with an error or not found message
        assert "ERROR" in response or "NOT FOUND" in response, \
            f"Server did not handle invalid file path gracefully: {response}"

    finally:
        if server:
            server.stop()
        if server_thread and server_thread.is_alive():
            server_thread.join(timeout=2.0)
        if os.path.exists(config_path):
            os.unlink(config_path)
        # File should already be deleted, but just in case
        if os.path.exists(file_path):
            os.unlink(file_path)


def test_cross_platform_path_handling(sample_file: str) -> None:
    """Test that the server handles paths correctly across platforms."""
    # Convert to platform-specific path format
    if platform.system() == "Windows":
        # Use Windows-style path with backslashes
        platform_path = Path(sample_file).as_posix().replace("/", "\\")
    else:
        # Use Unix-style path with forward slashes
        platform_path = Path(sample_file).as_posix()

    config_path = create_test_config_file(platform_path, ssl_enabled=False)
    try:
        server = StringSearchServer(config_path)
        assert server._file_path.exists(), "File path not correctly resolved"

        # Start server and test basic functionality
        server_thread = threading.Thread(target=server.start)
        server_thread.daemon = True
        server_thread.start()

        try:
            wait_for_server(SERVER_HOST, SERVER_PORT)
            client = StringSearchClient(
                SERVER_HOST,
                SERVER_PORT,
                use_ssl=False
                )
            response, _ = client.search_string("test string 1")
            assert "STRING EXISTS" in response, \
                f"Cross-platform path handling failed: {response}"
        finally:
            server.stop()
            server_thread.join(timeout=2.0)
    finally:
        os.unlink(config_path)


def test_dynamic_port_allocation() -> None:
    """Test server with dynamically allocated port to avoid conflicts."""
    # Find a free port
    dynamic_port = find_free_port()
    LOGGER.info(f"Using dynamically allocated port: {dynamic_port}")

    # Create a sample file
    with tempfile.NamedTemporaryFile(mode="w", delete=False, encoding="utf-8") as tmp_file:
        tmp_file.write("test string for dynamic port\n")
        file_path = tmp_file.name

    config_path = create_test_config_file(
        file_path,
        reread_on_query=False,
        ssl_enabled=False,
        port=dynamic_port
    )

    try:
        server = StringSearchServer(config_path)
        assert server._port == dynamic_port, "Dynamic port not set correctly"

        server_thread = threading.Thread(target=server.start)
        server_thread.daemon = True
        server_thread.start()

        try:
            wait_for_server(SERVER_HOST, dynamic_port)
            # Explicitly set use_ssl=False
            client = StringSearchClient(
                SERVER_HOST,
                dynamic_port,
                use_ssl=False
                )
            response, _ = client.search_string("test string for dynamic port")
            assert "STRING EXISTS" in response, \
                f"Dynamic port test failed: {response}"
        finally:
            server.stop()
            server_thread.join(timeout=2.0)
    finally:
        os.unlink(config_path)
        os.unlink(file_path)


def test_corrupted_file_handling() -> None:
    """Test server's handling of corrupted or binary files."""
    # Create a binary/corrupted file
    with tempfile.NamedTemporaryFile(mode="wb", delete=False) as tmp_file:
        # Write some binary data that's not valid UTF-8
        tmp_file.write(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00')
        file_path = tmp_file.name

    config_path = create_test_config_file(file_path, ssl_enabled=False)

    try:
        server = StringSearchServer(config_path)
        server_thread = threading.Thread(target=server.start)
        server_thread.daemon = True
        server_thread.start()

        try:
            wait_for_server(SERVER_HOST, SERVER_PORT)
            client = StringSearchClient(
                SERVER_HOST,
                SERVER_PORT,
                use_ssl=False)
            response, _ = client.search_string("test")

            # Server should handle corrupted file gracefully
            assert "ERROR" in response or "NOT FOUND" in response, \
                f"Server did not handle corrupted file gracefully: {response}"
        finally:
            server.stop()
            server_thread.join(timeout=2.0)
    finally:
        os.unlink(config_path)
        os.unlink(file_path)


def test_invalid_ssl_connection_handling(self_signed_certs: Tuple[Path, Path]) -> None:
    """Test server's handling of invalid SSL connections."""
    # Create a sample file
    with tempfile.NamedTemporaryFile(mode="w", delete=False, encoding="utf-8") as tmp_file:
        tmp_file.write("test string for SSL error handling\n")
        file_path = tmp_file.name

    # Get certificate paths from the fixture
    cert_path, key_path = self_signed_certs

    # Configure server with SSL enabled
    config_path = create_test_config_file(
        file_path,
        ssl_enabled=True,
        cert_path=cert_path,
        key_path=key_path
    )

    try:
        # Set environment variable to
        # Disable strict certificate verification for testing
        original_testing_env = os.environ.get("TESTING")
        os.environ["TESTING"] = "true"

        server = StringSearchServer(config_path)
        server_thread = threading.Thread(target=server.start)
        server_thread.daemon = True
        server_thread.start()

        wait_for_server(SERVER_HOST, SERVER_PORT)

        # Test 1: Connect without SSL to an SSL-enabled server
        try:
            # Create a raw socket without SSL
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(2.0)
            sock.connect((SERVER_HOST, SERVER_PORT))

            # Send a query (this should fail gracefully)
            sock.send(b"test query\n")

            # Try to receive a response (should fail or receive an error)
            try:
                response = sock.recv(1024)
                # If we get here, the server should have sent an error message
                assert b"ERROR" in response or len(
                    response) == 0, "Server should reject non-SSL connection"
            except socket.error:
                # This is also acceptable - connection might be reset
                pass

        except Exception as e:
            # Connection attempt might fail, but server should not crash
            LOGGER.info(f"Expected connection failure: {e}")
        finally:
            sock.close()

        # Test 2: Verify server is still running after invalid connection
        # Use a proper SSL client to verify the server is still operational
        client = StringSearchClient(
            SERVER_HOST,
            SERVER_PORT,
            use_ssl=True,
            cert_path=str(cert_path)  # Pass the cert path to trust the server
        )

        # Manually modify the SSL context to accept self-signed certificates
        if client._context:
            client._context.check_hostname = False
            client._context.verify_mode = ssl.CERT_NONE

        response, _ = client.search_string("test string for SSL error handling")
        assert "STRING EXISTS" in response, " Operational Server after invalid SSL connection"

    finally:
        # Restore original environment variable
        if original_testing_env is not None:
            os.environ["TESTING"] = original_testing_env
        else:
            os.environ.pop("TESTING", None)

        if 'server' in locals():
            server.stop()
        if 'server_thread' in locals() and server_thread.is_alive():
            server_thread.join(timeout=2.0)
        os.unlink(config_path)
        os.unlink(file_path)
