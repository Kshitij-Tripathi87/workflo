from click.testing import CliRunner

from workflo_cli.main import cli


def test_via_api_requires_full_lowercase_sha():
    result = CliRunner().invoke(
        cli,
        [
            "run",
            "--repo",
            "https://github.com/example/repo.git",
            "--test",
            "--via-api",
            "http://localhost:8000",
            "--api-key",
            "synthetic-key",
            "--commit-sha",
            "abc1234",
        ],
    )
    assert result.exit_code != 0
    assert "lowercase hexadecimal" in result.output


def test_via_api_rejects_uppercase_sha():
    result = CliRunner().invoke(
        cli,
        [
            "run",
            "--repo",
            "https://github.com/example/repo.git",
            "--test",
            "--via-api",
            "http://localhost:8000",
            "--api-key",
            "synthetic-key",
            "--commit-sha",
            "A" * 40,
        ],
    )
    assert result.exit_code != 0
    assert "lowercase hexadecimal" in result.output
