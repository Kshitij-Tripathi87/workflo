"""QA is distinct from the integrity of the signed evidence envelope."""


def reported_outcome(report) -> str:
    counts = (report.passed, report.failed, report.skipped)
    if (report.collection_error or report.pytest_timed_out
            or any(n < 0 for n in counts) or sum(counts) != report.total
            or report.passed + report.failed == 0
            or report.pytest_exit_code != int(bool(report.failed))):
        return "incomplete"
    return "reported_failed" if report.failed else "reported_passed"


def qa_notice(report) -> str:
    label = {
        "incomplete": "INCOMPLETE",
        "reported_failed": "FAILURES REPORTED",
        "reported_passed": "PASS REPORTED",
    }[reported_outcome(report)]
    return f"QA: {label} (workload-reported, not independently verified)"
