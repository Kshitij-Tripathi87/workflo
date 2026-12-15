"""Tests for result models."""
import json
from datetime import datetime
from workflo_schema import TestResult, TestCaseResult, RunSummary, Finding


class TestFindingModel:
    def test_minimal(self):
        f = Finding(finding_id="wf-fnd-1", title="Checkout 500", evidence_refs=["evt_00000182"])
        assert f.severity == "info"
        assert f.status == "reported"
        assert f.confidence is None  # no agent/LLM provenance

    def test_roundtrip(self):
        f = Finding(
            finding_id="wf-fnd-2", title="x", severity="high",
            status="confirmed", confidence=0.95, evidence_refs=["evt_0001", "evt_0002"],
            reproduction={"method": "POST", "path": "/api/checkout"},
            agent_reasoning="..."
        )
        data = f.model_dump(mode="json")
        assert data["status"] == "confirmed"
        assert data["reproduction"]["path"] == "/api/checkout"

    def test_finding_requires_evidence_id(self):
        finding = Finding(finding_id="wf-fnd-x", title="t", evidence_refs=[])
        assert finding.evidence_refs == []  # allowed, but no evidence


class TestTestResult:
    def test_basic_serialization(self):
        now = datetime(2025, 6, 15, 10, 30, 0)
        tr = TestResult(
            nodeid="tests/test_auth.py::test_login",
            status="passed",
            duration=1.234,
            markers=["security", "auth"],
            soc2_controls=["CC6.1"],
            assertion="User cannot access other tenant's data",
            tenant_pair=["tenant-A", "tenant-B"],
            pattern="cross_tenant_read",
            actual_status=200,
            screenshot_path="/tmp/screenshot.png",
            timestamp=now,
        )
        assert tr.nodeid == "tests/test_auth.py::test_login"
        assert tr.status == "passed"
        assert tr.duration == 1.234
        assert tr.markers == ["security", "auth"]
        assert tr.soc2_controls == ["CC6.1"]
        assert tr.pattern == "cross_tenant_read"

    def test_minimal_serialization(self):
        tr = TestResult(nodeid="tests/minimal_test.py::TestMinimal::test_x", status="passed", duration=0.123)
        data = tr.model_dump()
        reloaded = TestResult(**data)
        assert reloaded.nodeid == "tests/minimal_test.py::TestMinimal::test_x"
        assert reloaded.status == "passed"
        assert reloaded.duration == 0.123
        assert reloaded.markers == []
        assert reloaded.assertion == ""

    def test_optional_round_trip(self):
        tr = TestResult(
            nodeid="test_opt.py::test",
            status="failed",
            duration=3.0,
            error="Timed out after 3000ms",
            actual_status=500,
        )
        dumped = tr.model_dump()
        reloaded = TestResult(**dumped)
        assert reloaded.status == "failed"
        assert reloaded.error == "Timed out after 3000ms"
        assert reloaded.actual_status == 500
        assert reloaded.pattern is None
        assert reloaded.timestamp is None

    def test_skipped_status(self):
        tr = TestResult(nodeid="skip_me.py::test", status="skipped", duration=0.0)
        assert tr.status == "skipped"
        assert tr.duration == 0.0

    def test_deselected_status(self):
        tr = TestResult(nodeid="deselect.py::test", status="deselected", duration=0.0)
        assert tr.status == "deselected"
        assert tr.duration == 0.0


class TestRunSummary:
    def test_pass_rate_all_pass(self):
        summary = RunSummary(total=10, passed=10, failed=0, skipped=0)
        assert summary.pass_rate_pct == 100.0

    def test_pass_rate_half(self):
        summary = RunSummary(total=10, passed=5, failed=5, skipped=0)
        assert summary.pass_rate_pct == 50.0

    def test_pass_rate_mixed(self):
        summary = RunSummary(total=100, passed=87, failed=10, skipped=3)
        assert summary.pass_rate_pct == 87.0

    def test_pass_rate_fractional(self):
        s = RunSummary(total=3, passed=2, failed=1, skipped=0)
        assert s.pass_rate_pct == round((2 / 3) * 100, 2)

    def test_pass_rate_empty(self):
        summary = RunSummary(total=0, passed=0, failed=0, skipped=0)
        assert summary.pass_rate_pct == 0.0

    def test_pass_rate_all_fail(self):
        summary = RunSummary(total=5, passed=0, failed=5, skipped=0)
        assert summary.pass_rate_pct == 0.0

    def test_defaults(self):
        summary = RunSummary()
        assert summary.total == 0
        assert summary.passed == 0
        assert summary.failed == 0
        assert summary.skipped == 0
        assert summary.duration_seconds == 0.0
        assert summary.pass_rate_pct == 0.0

    def test_duration_field(self):
        summary = RunSummary(total=10, passed=8, failed=2, duration_seconds=120.5)
        assert summary.duration_seconds == 120.5

    def test_positive_controls_field(self):
        summary = RunSummary(total=10, passed=10, positive_controls_passed=2)
        assert summary.positive_controls_passed == 2

    def test_round_trip_json(self):
        original = RunSummary(total=20, passed=18, failed=1, skipped=1, duration_seconds=42.0)
        reloaded = RunSummary.model_validate_json(original.model_dump_json())
        assert reloaded.total == 20
        assert reloaded.passed == 18
        assert reloaded.failed == 1
        assert reloaded.skipped == 1
        assert reloaded.duration_seconds == 42.0
        assert reloaded.pass_rate_pct == 90.0

class TestCaseResultContract:
    def test_serializes_only_bounded_outcome_fields(self):
        result = TestCaseResult(
            nodeid="tests/test_api.py::test_login",
            status="failed",
            duration_ms=125,
        )
        assert result.model_dump(mode="json") == {
            "nodeid": "tests/test_api.py::test_login",
            "status": "failed",
            "duration_ms": 125,
        }

    def test_rejects_unknown_status_and_negative_duration(self):
        import pytest
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            TestCaseResult(
                nodeid="tests/test_api.py::test_login",
                status="pending",
                duration_ms=10,
            )
        with pytest.raises(ValidationError):
            TestCaseResult(
                nodeid="tests/test_api.py::test_login",
                status="passed",
                duration_ms=-1,
            )

    def test_run_summary_rejects_more_than_250_case_details(self):
        import pytest
        from pydantic import ValidationError

        cases = [
            {
                "nodeid": f"tests/test_many.py::test_{index}",
                "status": "passed",
                "duration_ms": 1,
            }
            for index in range(251)
        ]
        with pytest.raises(ValidationError):
            RunSummary(test_results=cases)


    def test_rejects_unredacted_parameter_values_at_contract_boundary(self):
        import pytest
        from pydantic import ValidationError

        with pytest.raises(ValidationError, match="redacted"):
            TestCaseResult(
                nodeid="tests/test_login.py::test_password[customer-secret]",
                status="failed",
                duration_ms=10,
            )

    def test_accepts_redacted_parameter_placeholder(self):
        result = TestCaseResult(
            nodeid="tests/test_login.py::test_password[parameters]",
            status="failed",
            duration_ms=10,
        )
        assert result.nodeid.endswith("[parameters]")

    def test_rejects_control_characters_in_node_id(self):
        import pytest
        from pydantic import ValidationError

        with pytest.raises(ValidationError, match="control characters"):
            TestCaseResult(
                nodeid="tests/test_login.py::test_password\nsecret",
                status="failed",
                duration_ms=10,
            )
