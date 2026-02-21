#!/usr/bin/env python3
"""
Lightweight load test for Feature Usage Analytics API.

Provides baseline benchmarks for:
- Analytics query performance (cache effectiveness)
- Ingestion throughput (concurrent writes)
- Mixed workload behavior

This is a LOCAL baseline tool, NOT a production benchmark.
"""
import asyncio
import argparse
import time
import statistics
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any
import httpx


class LoadTestResults:
    """Container for load test results with stats calculation."""

    def __init__(self, scenario: str):
        self.scenario = scenario
        self.latencies: List[float] = []
        self.status_codes: Dict[int, int] = {}
        self.errors: List[str] = []
        self.start_time: float = 0
        self.end_time: float = 0

    def record_request(self, status_code: int, latency: float):
        """Record a successful request."""
        self.latencies.append(latency)
        self.status_codes[status_code] = self.status_codes.get(status_code, 0) + 1

    def record_error(self, error: str):
        """Record a failed request."""
        self.errors.append(error)

    def calculate_stats(self) -> Dict[str, Any]:
        """Calculate summary statistics."""
        total_requests = len(self.latencies) + len(self.errors)
        success_count = len(self.latencies)
        error_count = len(self.errors)
        elapsed = self.end_time - self.start_time

        stats = {
            "scenario": self.scenario,
            "total_requests": total_requests,
            "success": success_count,
            "errors": error_count,
            "elapsed_seconds": round(elapsed, 2),
            "requests_per_sec": round(success_count / elapsed, 2) if elapsed > 0 else 0,
        }

        if self.latencies:
            stats["avg_latency_ms"] = round(statistics.mean(self.latencies) * 1000, 2)
            stats["p50_latency_ms"] = round(statistics.median(self.latencies) * 1000, 2)
            if len(self.latencies) > 1:
                stats["p95_latency_ms"] = round(statistics.quantiles(self.latencies, n=20)[18] * 1000, 2)
            else:
                stats["p95_latency_ms"] = stats["p50_latency_ms"]
            stats["min_latency_ms"] = round(min(self.latencies) * 1000, 2)
            stats["max_latency_ms"] = round(max(self.latencies) * 1000, 2)

        stats["status_codes"] = self.status_codes

        return stats

    def print_summary(self):
        """Print formatted summary."""
        stats = self.calculate_stats()

        print(f"\n{'='*60}")
        print(f"Scenario: {stats['scenario']}")
        print(f"{'='*60}")
        print(f"Total Requests:    {stats['total_requests']}")
        print(f"Success:           {stats['success']}")
        print(f"Errors:            {stats['errors']}")
        print(f"Elapsed:           {stats['elapsed_seconds']}s")
        print(f"Requests/sec:      {stats['requests_per_sec']}")

        if self.latencies:
            print(f"\nLatency (ms):")
            print(f"  Min:             {stats['min_latency_ms']}")
            print(f"  Average:         {stats['avg_latency_ms']}")
            print(f"  p50:             {stats['p50_latency_ms']}")
            print(f"  p95:             {stats['p95_latency_ms']}")
            print(f"  Max:             {stats['max_latency_ms']}")

        if stats['status_codes']:
            print(f"\nStatus Codes:")
            for code, count in sorted(stats['status_codes'].items()):
                print(f"  {code}: {count}")

        if self.errors:
            print(f"\nSample Errors (first 3):")
            for error in self.errors[:3]:
                print(f"  - {error}")


async def analytics_benchmark(
    base_url: str,
    api_key: str,
    requests: int,
    concurrency: int
) -> LoadTestResults:
    """
    Benchmark analytics query performance (cache effectiveness).

    Tests repeated queries to the same endpoint to measure:
    - Cold query latency (first request)
    - Warm query latency (cached responses)
    - Cache effectiveness
    """
    results = LoadTestResults("Analytics Repeated Query (Cache Effectiveness)")

    endpoint = f"{base_url}/v1/analytics/top-features?limit=5"
    headers = {"X-API-Key": api_key}

    # Track first request separately (cold cache)
    cold_latency = None

    async with httpx.AsyncClient(timeout=30.0) as client:
        results.start_time = time.time()

        # Make requests in batches for concurrency
        batch_size = concurrency
        for batch_start in range(0, requests, batch_size):
            batch_end = min(batch_start + batch_size, requests)
            tasks = []

            for i in range(batch_start, batch_end):
                tasks.append(make_request(client, endpoint, headers, results, i))

            batch_results = await asyncio.gather(*tasks, return_exceptions=True)

            # Capture first request latency (cold cache)
            if batch_start == 0 and batch_results and not isinstance(batch_results[0], Exception):
                cold_latency = batch_results[0]

        results.end_time = time.time()

    # Print cache effectiveness note
    if cold_latency and len(results.latencies) > 1:
        warm_latencies = results.latencies[1:]
        avg_warm = statistics.mean(warm_latencies) * 1000
        cold_ms = cold_latency * 1000
        print(f"\nCache Effectiveness:")
        print(f"  Cold (1st request):  {cold_ms:.2f}ms")
        print(f"  Warm (avg 2+):       {avg_warm:.2f}ms")
        print(f"  Speedup:             {cold_ms / avg_warm:.2f}x")

    return results


async def ingestion_benchmark(
    base_url: str,
    api_key: str,
    requests: int,
    concurrency: int,
    batch_size: int
) -> LoadTestResults:
    """
    Benchmark ingestion throughput with concurrent writes.

    Tests concurrent POST /v1/events with fresh valid events.
    """
    results = LoadTestResults("Ingestion Burst (Concurrent Writes)")

    endpoint = f"{base_url}/v1/events"
    headers = {
        "X-API-Key": api_key,
        "Content-Type": "application/json"
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        results.start_time = time.time()

        # Make requests in batches for concurrency
        for batch_start in range(0, requests, concurrency):
            batch_end = min(batch_start + concurrency, requests)
            tasks = []

            for i in range(batch_start, batch_end):
                # Generate fresh event data with valid timestamp
                now = datetime.now(timezone.utc)
                offset_seconds = i % 3600  # Vary timestamps within last hour
                event_time = now - timedelta(seconds=offset_seconds)

                if batch_size == 1:
                    # Single event
                    payload = {
                        "timestamp": event_time.isoformat(),
                        "user_id": f"load-test-user-{i}",
                        "feature": f"load_test_feature_{i % 5}",
                        "metadata": {"plan": "pro", "device": "web"}
                    }
                else:
                    # Batch events
                    payload = []
                    for j in range(batch_size):
                        payload.append({
                            "timestamp": (event_time - timedelta(seconds=j)).isoformat(),
                            "user_id": f"load-test-user-{i}-{j}",
                            "feature": f"load_test_feature_{j % 5}",
                            "metadata": {"plan": "pro", "device": "web"}
                        })

                tasks.append(make_post_request(client, endpoint, headers, payload, results, i))

            await asyncio.gather(*tasks, return_exceptions=True)

        results.end_time = time.time()

    return results


async def mixed_benchmark(
    base_url: str,
    api_key: str,
    duration_seconds: int,
    concurrency: int
) -> LoadTestResults:
    """
    Mixed workload: 80% ingestion, 20% analytics.
    """
    results = LoadTestResults("Mixed Workload (80% Ingestion, 20% Analytics)")

    analytics_endpoint = f"{base_url}/v1/analytics/usage"
    ingest_endpoint = f"{base_url}/v1/events"
    headers = {"X-API-Key": api_key, "Content-Type": "application/json"}

    request_count = 0

    async with httpx.AsyncClient(timeout=30.0) as client:
        results.start_time = time.time()
        end_time = results.start_time + duration_seconds

        while time.time() < end_time:
            tasks = []

            for _ in range(concurrency):
                # 80% ingestion, 20% analytics
                if request_count % 5 == 0:
                    # Analytics (20%)
                    tasks.append(make_request(client, analytics_endpoint, headers, results, request_count))
                else:
                    # Ingestion (80%)
                    now = datetime.now(timezone.utc)
                    payload = {
                        "timestamp": now.isoformat(),
                        "user_id": f"mixed-user-{request_count}",
                        "feature": "mixed_test",
                        "metadata": {"plan": "pro"}
                    }
                    tasks.append(make_post_request(client, ingest_endpoint, headers, payload, results, request_count))

                request_count += 1

            await asyncio.gather(*tasks, return_exceptions=True)

        results.end_time = time.time()

    return results


async def make_request(client: httpx.AsyncClient, url: str, headers: dict, results: LoadTestResults, idx: int) -> float:
    """Make a GET request and record results."""
    try:
        start = time.time()
        response = await client.get(url, headers=headers)
        latency = time.time() - start
        results.record_request(response.status_code, latency)
        return latency
    except Exception as e:
        results.record_error(f"Request {idx}: {str(e)}")
        return 0


async def make_post_request(client: httpx.AsyncClient, url: str, headers: dict, payload: dict, results: LoadTestResults, idx: int) -> float:
    """Make a POST request and record results."""
    try:
        start = time.time()
        response = await client.post(url, headers=headers, json=payload)
        latency = time.time() - start
        results.record_request(response.status_code, latency)
        return latency
    except Exception as e:
        results.record_error(f"Request {idx}: {str(e)}")
        return 0


async def run_load_test(args):
    """Run load test scenarios based on CLI arguments."""
    print(f"\n{'#'*60}")
    print(f"# Feature Usage Analytics API - Load Test")
    print(f"{'#'*60}")
    print(f"\nConfiguration:")
    print(f"  Base URL:      {args.base_url}")
    print(f"  API Key:       {args.api_key[:8]}...")
    print(f"  Scenario:      {args.scenario}")
    print(f"  Requests:      {args.requests}")
    print(f"  Concurrency:   {args.concurrency}")
    if args.scenario in ['ingest', 'all']:
        print(f"  Batch Size:    {args.batch_size}")

    # Health check first
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{args.base_url}/health")
            if response.status_code == 200:
                print(f"\n✓ Health check passed")
            else:
                print(f"\n✗ Health check failed: {response.status_code}")
                return
    except Exception as e:
        print(f"\n✗ Cannot connect to API: {e}")
        return

    results_list = []

    # Run selected scenarios
    if args.scenario in ['analytics', 'all']:
        print(f"\nRunning analytics benchmark...")
        results = await analytics_benchmark(
            args.base_url,
            args.api_key,
            args.requests,
            args.concurrency
        )
        results.print_summary()
        results_list.append(results)

    if args.scenario in ['ingest', 'all']:
        print(f"\nRunning ingestion benchmark...")
        results = await ingestion_benchmark(
            args.base_url,
            args.api_key,
            args.requests,
            args.concurrency,
            args.batch_size
        )
        results.print_summary()
        results_list.append(results)

    if args.scenario == 'mixed':
        print(f"\nRunning mixed workload benchmark...")
        results = await mixed_benchmark(
            args.base_url,
            args.api_key,
            args.duration,
            args.concurrency
        )
        results.print_summary()
        results_list.append(results)

    # Summary
    print(f"\n{'='*60}")
    print(f"Load Test Complete")
    print(f"{'='*60}")
    print(f"\nDisclaimer:")
    print(f"  - Local Docker baseline only (NOT production benchmark)")
    print(f"  - SQLite single-writer limits ingestion concurrency")
    print(f"  - Cache significantly improves analytics query performance")
    print(f"  - Results vary by machine specs and Docker resources")


def main():
    parser = argparse.ArgumentParser(
        description="Lightweight load test for Feature Usage Analytics API"
    )
    parser.add_argument(
        "--base-url",
        default="http://localhost:8000",
        help="API base URL (default: http://localhost:8000)"
    )
    parser.add_argument(
        "--api-key",
        default="dev-key-12345",
        help="API key for authentication (default: dev-key-12345)"
    )
    parser.add_argument(
        "--scenario",
        choices=['analytics', 'ingest', 'mixed', 'all'],
        default='all',
        help="Test scenario to run (default: all)"
    )
    parser.add_argument(
        "--requests",
        type=int,
        default=100,
        help="Total requests per scenario (default: 100)"
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=10,
        help="Concurrent requests (default: 10)"
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=1,
        help="Events per batch for ingestion (default: 1)"
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=10,
        help="Duration in seconds for mixed scenario (default: 10)"
    )

    args = parser.parse_args()

    # Validate
    if args.requests < 1:
        print("Error: --requests must be at least 1")
        return
    if args.concurrency < 1:
        print("Error: --concurrency must be at least 1")
        return

    asyncio.run(run_load_test(args))


if __name__ == "__main__":
    main()
