#!/usr/bin/env python3
"""
Benchmarking module for string search algorithms.

This script generates performance comparison data for various search
algorithms across different file sizes and operating modes (cached vs. reread).
Results are saved as tables and graphical plots.
"""

import json
import logging
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Generator, List, Union

# Ensure matplotlib runs in a headless environment if no display is available.
try:
    import matplotlib
    matplotlib.use("Agg")  # Use a non-interactive backend
    import matplotlib.pyplot as plt
except ImportError:
    plt = None  # Matplotlib is optional if only raw data is needed
    logging.warning(
        "Matplotlib not found. Graphical reports will not be generated."
    )

from tabulate import tabulate

# Add project root to sys.path if necessary (similar to test_server.py)
# SCRIPT_DIR = Path(__file__).resolve().parent
# PROJECT_ROOT = SCRIPT_DIR.parent
# sys.path.insert(0, str(PROJECT_ROOT))

# pylint: disable=import-error,wrong-import-position
from .search_algorithms import (create_search_algorithm,
                                SearchAlgorithm,
                                SearchResult,
                                )


# Configure basic logging for the benchmark script
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
LOGGER = logging.getLogger(__name__)


@contextmanager
def generate_test_file(
    num_lines: int, prefix: str = "benchmark_"
) -> Generator[Path, None, None]:
    """
    Generates a temporary test file with a specified number of lines.

    Args:
        num_lines: The number of lines to write to the file.
        prefix: Prefix for the temporary file name.

    Yields:
        A Path object pointing to the temporary file.
    """
    temp_file_path: Union[Path, None] = None
    try:
        # delete=False is important as create_search_algorithm needs to open
        # it by path
        with tempfile.NamedTemporaryFile(
            mode="w", delete=False, prefix=prefix, suffix=".txt",
            encoding="utf-8"
        ) as tmp_f:
            LOGGER.debug(
                "Generating test file with %s lines at %s",
                num_lines, tmp_f.name
            )
            for i in range(num_lines):
                tmp_f.write(f"test string {i}\n")
            temp_file_path = Path(tmp_f.name)

        if temp_file_path is None:  # Should not happen with delete=False
            raise IOError("Failed to create temporary file path.")

        yield temp_file_path
    finally:
        if temp_file_path and temp_file_path.exists():
            try:
                os.unlink(temp_file_path)
                LOGGER.debug("Cleaned up test file: %s", temp_file_path)
            except OSError as e:
                LOGGER.error(
                    "Error cleaning up test file %s: %s", temp_file_path, e
                )


class Benchmarker:
    """
    Benchmarks different search algorithms across various file sizes and modes.
    """

    def __init__(self, output_dir: Union[str, Path] = "benchmark_results"):
        """
        Initialize the benchmarker.

        Args:
            output_dir: Directory to store benchmark results (tables, graphs,
                        raw data).
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        LOGGER.info("Benchmark results will be saved to: %s", self.output_dir)

        self.algorithms_to_test: List[str] = [
            "simple", "set", "mmap", "regex", "grep", "boyer_moore"
        ]
        # Rest of the initialization remains the same
        self.file_sizes_lines: List[int] = [
            10_000, 50_000, 100_000, 250_000, 500_000, 1_000_000
        ]
        self.results: Dict[str, Dict[str, Dict[int, List[float]]]] = {}
        self.num_warmup_queries: int = 20
        self.num_benchmark_queries: int = 100

    def _run_single_benchmark(
        self,
        algorithm_instance: SearchAlgorithm,
        file_path: Path,
        reread_mode: bool,
        num_queries: int,
        is_warmup: bool = False
    ) -> List[float]:
        """Helper to run a set of queries for warmup or benchmarking."""
        execution_times_ms: List[float] = []
        # Approximate max line index for query generation
        # Assumes lines are "test string 0" to "test string N-1"
        # and average line length is ~10 bytes for "test string X\n"
        # This is a rough estimate.
        approx_avg_line_len = len(f"test string {num_queries}\n")
        if approx_avg_line_len == 0:  # Avoid division by zero
            approx_avg_line_len = 10
        max_line_index = int(file_path.stat().st_size / approx_avg_line_len)
        if max_line_index <= 0:
            max_line_index = 1  # Handle tiny or empty files

        for i in range(num_queries):
            # Vary queries: half existing (randomly chosen), half non-existing
            if i % 2 == 0:
                # Ensure query index is within file bounds
                query_idx = i % max_line_index
                query = f"test string {query_idx}"
            else:
                query = f"nonexistent query string {i}"

            try:
                search_result: SearchResult = algorithm_instance.search(
                    query, file_path, reread=reread_mode
                )
                if not is_warmup:
                    execution_times_ms.append(search_result.execution_time_ms)
            except RuntimeError as e:
                LOGGER.error(
                    "RuntimeError for %s query '%s'(reread=%s, warmup=%s): %s",
                    algorithm_instance.__class__.__name__, query,
                    reread_mode, is_warmup, e
                )
                if not is_warmup:  # Record failure as a very high time
                    execution_times_ms.append(float('inf'))
            except Exception as e:  # pylint: disable=broad-except
                LOGGER.error(
                    "Unexpected error for %s query '%s' (reread=%s, "
                    "warmup=%s): %s",
                    algorithm_instance.__class__.__name__, query,
                    reread_mode, is_warmup, e, exc_info=True
                )
                if not is_warmup:
                    execution_times_ms.append(float('inf'))

        return execution_times_ms

    def benchmark_algorithm_on_file(
        self,
        algo_name: str,
        file_path: Path,
        reread_mode: bool
    ) -> List[float]:
        """
        Benchmarks a single algorithm on a given file and mode.

        Args:
            algo_name: Name of the algorithm (e.g., "mmap").
            file_path: Path to the test file.
            reread_mode: True if file should be reread for each query,
                         False for cached access.

        Returns:
            A list of execution times in milliseconds for benchmark queries.
        """
        LOGGER.debug(
            "Benchmarking algorithm '%s' on file '%s' (reread=%s)...",
            algo_name, file_path.name, reread_mode
        )
        try:
            algorithm_instance = create_search_algorithm(algo_name, file_path)
        except Exception as e:  # pylint: disable=broad-except
            LOGGER.error(
                "Failed to add algorithm instance for '%s': %s", algo_name, e
            )
            return []

        # Warmup phase
        self._run_single_benchmark(
            algorithm_instance, file_path, reread_mode,
            self.num_warmup_queries, is_warmup=True
        )
        LOGGER.debug(
            "Warmup complete for %s (reread=%s).", algo_name, reread_mode
        )

        # Benchmark phase
        times_ms = self._run_single_benchmark(
            algorithm_instance, file_path, reread_mode,
            self.num_benchmark_queries, is_warmup=False
        )

        # Filter out any 'inf' values that might have resulted from errors
        valid_times_ms = [t for t in times_ms if t != float('inf')]
        if not valid_times_ms and times_ms:  # All queries failed
            LOGGER.warning(
                "All benchmark queries failed for %s on %s (reread=%s).",
                algo_name, file_path.name, reread_mode
            )
            return []  # Return empty if all failed

        return valid_times_ms

    def run_all_benchmarks(self) -> None:
        """Runs benchmarks for all configured algorithms, file sizes, modes."""
        LOGGER.info("Starting all benchmarks...")
        for file_size_ln in self.file_sizes_lines:
            LOGGER.info(
                "--- Benchmarking with file size: %s lines ---",
                f"{file_size_ln:,}"
            )
            with generate_test_file(file_size_ln) as current_test_file:
                for algo_name in self.algorithms_to_test:
                    if algo_name not in self.results:
                        self.results[algo_name] = {"reread": {}, "cached": {}}

                    for mode_is_reread in [True, False]:
                        mode_str = "reread" if mode_is_reread else "cached"

                        LOGGER.info(
                            "Benchmarking: Algo=%s, Mode=%s, FileSizeLines=%s",
                            algo_name, mode_str, f"{file_size_ln:,}"
                        )

                        exec_times = self.benchmark_algorithm_on_file(
                            algo_name, current_test_file, mode_is_reread
                        )

                        self.results[algo_name][mode_str][file_size_ln] = \
                            exec_times

                        if exec_times:
                            avg_time = sum(exec_times) / len(exec_times)
                            log_msg = (
                                f"Result: Algo={algo_name}, Mode={mode_str}, "
                                f"FileSizeLines={file_size_ln:,}, "
                                f"AvgTime={avg_time:.3f} ms "
                                f"(from {len(exec_times)} queries)"
                            )
                            LOGGER.info(log_msg)
                        else:
                            log_msg = (
                                f"Result: Algo={algo_name}, Mode={mode_str}, "
                                f"FileSizeLines={file_size_ln:,} - "
                                "No valid times recorded."
                            )
                            LOGGER.warning(log_msg)
        LOGGER.info("All benchmarks completed.")
        self.save_raw_results()

    def save_raw_results(self) -> None:
        """Saves the raw benchmark timing data to a JSON file."""
        raw_results_path = self.output_dir / "raw_benchmark_results.json"
        try:
            with open(raw_results_path, "w", encoding="utf-8") as f:
                json.dump(self.results, f, indent=2)
            LOGGER.info("Raw benchmark results saved to: %s", raw_results_path)
        except IOError as e:
            LOGGER.error("Failed to save raw benchmark results: %s", e)

    def generate_summary_report(self) -> None:
        """Generates and saves summary reports (tables and graphs)."""
        if not self.results:
            LOGGER.warning("No benchmark results available to generate report")
            return

        LOGGER.info("Generating summary report...")
        summary_stats: Dict[str, Dict[str, Dict[int, Dict[str, float]]]] = {}

        for algo, modes_data in self.results.items():
            summary_stats[algo] = {}
            for mode, sizes_data in modes_data.items():
                summary_stats[algo][mode] = {}
                for size, times in sizes_data.items():
                    if times:
                        summary_stats[algo][mode][size] = {
                            "min": min(times),
                            "max": max(times),
                            "avg": sum(times) / len(times),
                            "count": float(len(times))
                        }

        report_str_parts = []

        for mode in ["cached", "reread"]:
            report_str_parts.append(
                f"\n--- Performance Report: {mode.upper()} Mode ---"
            )
            table_data = []
            headers = ["Algorithm"] + [
                f"{size_ln:,} lines (avg ms)" for size_ln in
                self.file_sizes_lines
            ]

            for algo_name in self.algorithms_to_test:
                row = [algo_name]
                for size_ln in self.file_sizes_lines:
                    try:
                        avg_time = summary_stats[algo_name][mode][size_ln]["avg"]
                        row.append(f"{avg_time:.3f}")
                    except KeyError:
                        row.append("N/A")  # No data for this combo
                table_data.append(row)

            table_str = tabulate(table_data, headers=headers, tablefmt="grid")
            report_str_parts.append(table_str)

            # Generate graph if matplotlib is available
            if plt:
                self._generate_plot(summary_stats, mode)
            report_str_parts.append("\n")

        # Save text report
        full_report_str = "\n".join(report_str_parts)
        report_file_path = self.output_dir / "benchmark_summary_report.txt"
        try:
            with open(report_file_path, "w", encoding="utf-8") as f:
                f.write("String Search Algorithm Benchmark Report\n")
                f.write("=" * 40 + "\n")
                f.write(full_report_str)
            LOGGER.info("Benchmark text report saved: %s", report_file_path)
        except IOError as e:
            LOGGER.error("Failed to save benchmark text report: %s", e)

        print("\n" + full_report_str)  # Also print to console

    def _generate_plot(
        self,
        summary_stats: Dict[str, Dict[str, Dict[int, Dict[str, float]]]],
        mode: str
    ) -> None:
        """Helper function to generate a single plot."""
        if not plt:
            return

        plt.figure(figsize=(14, 7))
        for algo_name in self.algorithms_to_test:
            plot_sizes: List[int] = []
            plot_times: List[float] = []
            for size_ln in self.file_sizes_lines:
                try:
                    avg_time = summary_stats[algo_name][mode][size_ln]["avg"]
                    plot_sizes.append(size_ln)
                    plot_times.append(avg_time)
                except KeyError:
                    continue  # Skip if no data
            if plot_sizes:  # Only plot if there's data
                plt.plot(
                    plot_sizes, plot_times, marker="o",
                    linestyle="-", label=algo_name
                )

        plt.xlabel("File Size (Number of Lines)")
        plt.ylabel("Average Execution Time (ms)")
        plt.title(f"Algorithm Performance ({mode.title()} Mode)")
        plt.legend()
        plt.grid(True, which="both", linestyle="--", linewidth=0.5)
        plt.xscale("log")  # File sizes often benefit from log scale
        plt.yscale("log")  # Times can also vary widely

        graph_file_path = self.output_dir / f"performance_comparison_{mode}.png"
        try:
            plt.savefig(graph_file_path)
            LOGGER.info("Performance graph saved: %s", graph_file_path)
        except Exception as e:  # pylint: disable=broad-except
            LOGGER.error(
                "Failed to save performance graph %s: %s", graph_file_path, e
            )
        plt.close()  # Close the figure to free memory


def main() -> None:
    """Main function to run the benchmarker and generate reports."""
    LOGGER.info("Starting String Search Benchmarker...")
    try:
        benchmarker = Benchmarker(output_dir="benchmark_results")
        benchmarker.run_all_benchmarks()
        benchmarker.generate_summary_report()
        LOGGER.info("Benchmarking process completed successfully.")
    except Exception as e:  # pylint: disable=broad-except
        LOGGER.critical("Benchmark process failed: %s", e, exc_info=True)
        # Depending on context, might want to sys.exit(1) here


if __name__ == "__main__":
    main()
