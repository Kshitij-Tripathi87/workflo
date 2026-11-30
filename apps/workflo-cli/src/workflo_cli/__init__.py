"""workflo CLI — `workflo run --repo <repo-url> --test --security` runs the full sandbox pipeline.

This is the user-facing command that ties everything together:
  - probe-engine generates the default probe config based on flags
  - sandbox-executor mounts tmpfs, clones the repo, creates a Docker container
    with --network none, runs the tests via the probe engine, tears down,
    and signs the receipt
  - CLI prints the signed receipt JSON to stdout

Usage:
    workflo run --repo https://github.com/example/repo.git --test
    workflo run --repo https://github.com/example/repo.git --deep-test --security
    workflo run --repo https://github.com/example/repo.git --aggressive-test
    workflo verify --receipt receipt.json --pubkey public.pem
    workflo keygen
"""

__all__ = ["cli"]

__version__ = "1.1.1"


def __getattr__(name: str):
    """Load the command tree only when callers request it.

    Keeping package metadata and small utilities importable without importing
    the entire CLI avoids coupling focused tests to optional runtime packages.
    The console entry point still receives the same ``workflo_cli:cli`` object.
    """
    if name == "cli":
        from workflo_cli.main import cli

        return cli
    raise AttributeError(name)
