"""Project-scoped v2 commands for the shared dashboard workflow."""

import json
import os
import ssl
from dataclasses import dataclass

import click
import httpx
from pydantic import ValidationError
from workflo_schema.contracts.canonical import digest_of
from workflo_schema.contracts.dispatch import Admission, Admitted, Policy


@dataclass
class SharedRuns:
    client: httpx.Client
    org: str
    project: str

    def request(self, method, path, *, scoped=True, review=False, **kwargs):
        params = {"org": self.org}
        if scoped:
            params["project"] = self.project
        if review:
            params["review"] = "true"
        try:
            response = self.client.request(method, path, params=params, **kwargs)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            raise click.ClickException(
                f"Control plane returned HTTP {exc.response.status_code}"
            ) from None
        except (httpx.HTTPError, ValueError):
            raise click.ClickException(
                "Request unconfirmed. Retry submissions with the same key."
            ) from None

    def detail(self, run_id):
        result = self.request("GET", f"/v2/runs/{run_id}")
        if not isinstance(result, dict) or result.get("id") != str(run_id):
            raise click.ClickException("Unexpected run identity.")
        return result


@click.group()
@click.option("--origin", envvar="WORKFLO_SHARED_ORIGIN", required=True)
@click.option("--org", type=click.UUID, required=True)
@click.option("--project", type=click.UUID, required=True)
@click.option("--ca", type=click.Path(exists=True, dir_okay=False))
@click.pass_context
def shared(ctx, origin, org, project, ca):
    """Use shared runs over HTTPS. Supply WORKFLO_SHARED_TOKEN from a secure session."""
    try:
        url = httpx.URL(origin)
    except httpx.InvalidURL:
        raise click.BadParameter("Invalid API origin") from None
    if (
        url.scheme != "https"
        or not url.host
        or url.userinfo
        or url.raw_path != b"/"
        or url.fragment
    ):
        raise click.BadParameter(
            "Expected an HTTPS origin without credentials, path or query"
        )
    token = os.environ.get("WORKFLO_SHARED_TOKEN")
    if not token or not token.isascii() or not token.isprintable() or " " in token:
        raise click.ClickException(
            "Set WORKFLO_SHARED_TOKEN to a valid user access token."
        )
    try:
        tls = ssl.create_default_context(cafile=ca)
    except OSError:
        raise click.ClickException("Cannot load CA certificate.") from None
    client = ctx.with_resource(
        httpx.Client(
            base_url=url,
            headers={"Authorization": "Bearer " + token},
            verify=tls,
            follow_redirects=False,
            trust_env=False,
            timeout=20,
        )
    )
    ctx.obj = SharedRuns(client, str(org), str(project))


@shared.command()
@click.option("--commit", required=True)
@click.option(
    "--key",
    type=click.UUID,
    required=True,
    help="Reuse this UUID when retrying the same submission.",
)
@click.pass_obj
def submit(api, commit, key):
    """Admit a full commit against the current project policy."""
    if commit == "0" * 40:
        raise click.BadParameter("A nonzero commit is required")
    pin = api.request("GET", f"/v2/projects/{api.project}/policy", scoped=False)
    try:
        policy = Policy.model_validate(pin["policy"])
        if digest_of(policy.model_dump(mode="json")) != pin["digest"]:
            raise click.ClickException("Policy digest mismatch.")
        body = Admission(
            schema_version="2",
            project_id=api.project,
            commit=commit,
            profile=policy.profile,
            repository=policy.repository,
            pool=policy.pool,
            policy_digest=pin["digest"],
        )
    except (KeyError, TypeError, ValidationError):
        raise click.ClickException(
            "Check the pinned policy and full lowercase commit SHA."
        ) from None
    reply = api.request(
        "POST",
        "/v2/runs",
        scoped=False,
        json=body.model_dump(mode="json"),
        headers={"Idempotency-Key": str(key)},
    )
    try:
        click.echo(Admitted.model_validate(reply).model_dump_json())
    except ValidationError:
        raise click.ClickException(
            "Invalid admission response. Retry with the same key."
        ) from None


@shared.command()
@click.argument("run_id", type=click.UUID)
@click.pass_obj
def status(api, run_id):
    """Show the same run detail and recent events as the dashboard."""
    click.echo(json.dumps(api.detail(run_id)))


@shared.command()
@click.argument("run_id", type=click.UUID)
@click.pass_obj
def cancel(api, run_id):
    """Withdraw a queued run or request a stop and host teardown."""
    click.echo(json.dumps(api.request("POST", f"/v2/runs/{run_id}/cancel")))


@shared.command()
@click.argument("run_id", type=click.UUID)
@click.pass_obj
def evidence(api, run_id):
    """Read protocol events and development inspection references."""
    detail = api.detail(run_id)
    missions = api.request("GET", f"/v2/runs/{run_id}/missions")
    click.echo(json.dumps({"run": detail, "missions": missions["items"]}))


@shared.command()
@click.argument("run_id", type=click.UUID)
@click.option("--key", type=click.UUID, required=True, help="Reuse for the same inspection retry.")
@click.pass_obj
def inspect(api, run_id, key):
    """Inspect admission and review development evidence without executing code."""
    result = api.request(
        "POST", f"/v2/runs/{run_id}/missions", review=True,
        headers={"Idempotency-Key": str(key)},
    )
    if not isinstance(result, dict) or result.get("run_id") != str(run_id):
        raise click.ClickException("Unexpected mission identity.")
    click.echo(json.dumps(result))
    tasks = result.get("tasks")
    if (result.get("status") != "completed" or not isinstance(tasks, list)
            or len(tasks) != 2 or not all(
                isinstance(task, dict) and task.get("task_id") == expected
                and task.get("status") == "completed"
                for task, expected in zip(tasks, ("admission-check", "review-admission"))
            )):
        raise click.ClickException("Admission evidence review incomplete.")


@shared.command()
@click.argument("run_id", type=click.UUID)
@click.option("--key", type=click.UUID, required=True)
@click.option("--graph", type=click.File("rb"), required=True)
@click.pass_obj
def schedule(api, run_id, key, graph):
    """Schedule an advisory DAG on explicitly selected enrolled runners."""
    from workflo_schema.contracts.agent_graph import Graph

    raw = graph.read(16385)
    if len(raw) > 16384:
        raise click.ClickException("Graph exceeds 16 KiB.")
    try:
        spec = Graph.model_validate_json(raw).model_dump(mode="json", exclude_none=True)
    except ValidationError:
        raise click.ClickException("Invalid task graph or dependencies.") from None
    result = api.request("POST", f"/v2/runs/{run_id}/agent-graphs", json=spec,
                         headers={"Idempotency-Key": str(key)})
    if (not isinstance(result, dict) or result.get("run_id") != str(run_id)
            or result.get("graph_digest") != digest_of(spec)):
        raise click.ClickException("Unexpected graph identity.")
    click.echo(json.dumps(result))


@shared.command()
@click.argument("graph_id", type=click.UUID)
@click.pass_obj
def graph(api, graph_id):
    """Inspect advisory tasks, lease history and artifact digests."""
    result = api.request("GET", f"/v2/agent-graphs/{graph_id}")
    if not isinstance(result, dict) or result.get("id") != str(graph_id):
        raise click.ClickException("Unexpected graph identity.")
    click.echo(json.dumps(result))
