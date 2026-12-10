import logging
import math
import time
from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import pytest

from dritimeseriesprocessor.metrics.metrics import Metrics


@pytest.fixture
def metrics() -> Metrics:
    return Metrics("dummy-url", "test-job", site="site-a")


@pytest.fixture
def mock_retry_sleep() -> Iterator[MagicMock]:
    """Skip the real wait between push attempts."""
    with patch.object(Metrics._push_to_gateway.retry, "sleep") as mock_sleep:
        yield mock_sleep


class TestMetrics:
    def test_histogram_time_records_duration(self, metrics: Metrics) -> None:
        """Test that histogram timing increases the recorded duration."""
        before = metrics.time_load._sum.get()
        wait_time = 0.1
        with metrics.time_load.time():
            time.sleep(wait_time)

        after = metrics.time_load._sum.get()
        assert math.isclose(after - before, wait_time, abs_tol=1e3)

    def test_counter_increments(self, metrics: Metrics) -> None:
        """Test that counters should increment correctly, per dataset label."""
        counter = metrics.success.labels(dataset="ds1")
        assert counter._value.get() == 0

        counter.inc()
        assert counter._value.get() == 1

        counter.inc(3)
        assert counter._value.get() == 4

        # A different dataset label tracks its own value.
        assert metrics.success.labels(dataset="ds2")._value.get() == 0

    def test_run_result_gauge(self, metrics: Metrics) -> None:
        """Test that the run_result gauge can be set to reflect overall run outcome."""
        metrics.run_result.set(1)
        assert metrics.run_result._value.get() == 1

        metrics.run_result.set(0)
        assert metrics.run_result._value.get() == 0

    def test_export_pushes_with_site_grouping_key(self, metrics: Metrics) -> None:
        """Test that exporting pushes the registry under the job name and a site grouping key."""
        with patch("dritimeseriesprocessor.metrics.metrics.push_to_gateway") as mock_push:
            metrics.export_metrics_to_pushgateway()

        mock_push.assert_called_once_with(
            gateway="dummy-url",
            job="test-job",
            registry=metrics.registry,
            grouping_key={"site": "site-a"},
        )

    @pytest.mark.usefixtures("mock_retry_sleep")
    def test_export_retries_then_warns_when_push_keeps_failing(
        self, metrics: Metrics, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Tests that a push that keeps failing is retried, then logged as a warning without raising."""
        with (
            caplog.at_level(logging.WARNING),
            patch(
                "dritimeseriesprocessor.metrics.metrics.push_to_gateway", side_effect=OSError("gateway down")
            ) as mock_push,
        ):
            metrics.export_metrics_to_pushgateway()

        assert mock_push.call_count > 1
        assert [record.levelno for record in caplog.records] == [logging.WARNING]
        assert "gateway down" in caplog.records[0].getMessage()
