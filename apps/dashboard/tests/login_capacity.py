"""Run against disposable loopback databases only. No production connections."""

import asyncio
import hashlib
import os
import ssl
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from time import sleep
from uuid import uuid4

import asyncpg
import httpx

api = "http://127.0.0.1:8225"
first = "http://127.0.0.1:3225"
second = "http://127.0.0.1:3226"
route = "/api/workspace"
login = {"path": "login"}
read = {"path": "/v1/workspaces", "method": "GET"}


@contextmanager
def node(origin, verify=True, **extra):
    process = subprocess.Popen(
        ["node", "ingress.mjs"],
        env=dict(
            os.environ, WORKFLO_DASHBOARD_ORIGIN=origin, WORKFLO_LOCAL_TEST="1", **extra
        ),
    )
    try:
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError("Dashboard exited")
            try:
                if httpx.get(origin, trust_env=False, verify=verify).status_code == 200:
                    break
            except httpx.TransportError:
                pass
            sleep(0.15)
        else:
            raise RuntimeError("Dashboard unavailable")
        yield
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=15)


def headers(origin):
    return {"Origin": origin, "X-Workflo": "workspace"}


def tls_check(data):
    origin = "https://127.0.0.1:3227"
    with tempfile.TemporaryDirectory() as tmp:
        key, cert = tmp + "/key.pem", tmp + "/cert.pem"
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-keyout",
                key,
                "-out",
                cert,
                "-days",
                "1",
                "-subj",
                "/CN=127.0.0.1",
                "-addext",
                "subjectAltName=IP:127.0.0.1",
            ],
            check=True,
            stderr=subprocess.DEVNULL,
        )
        tls = ssl.create_default_context(cafile=cert)
        with (
            node(origin, tls, WORKFLO_TLS_KEY_FILE=key, WORKFLO_TLS_CERT_FILE=cert),
            httpx.Client(verify=tls, trust_env=False, timeout=30) as client,
        ):
            response = client.post(
                origin + route, headers=headers(origin), json={**login, "body": data}
            )
            assert response.status_code == 200
            cookie = response.headers["set-cookie"].lower()
            assert cookie.startswith("__host-workflo=") and all(
                part in cookie
                for part in ("secure", "httponly", "samesite=strict", "path=/")
            )
            assert (
                client.post(
                    origin + route, headers=headers(origin), json=read
                ).status_code
                == 200
            )
            print("PASS loopback TLS hostname validation and secure host-only session")


async def main():
    gate = asyncio.Barrier(12)
    accounts = []
    async with httpx.AsyncClient(trust_env=False, timeout=30) as cp:
        for _ in range(12):
            data = {"email": f"{uuid4()}@example.invalid", "password": uuid4().hex}
            res = await cp.post(api + "/v1/auth/signup", data=data)
            res.raise_for_status()
            accounts.append((data, res.json()["user_id"]))
        direct = await cp.post(
            api + "/v1/auth/login",
            data=accounts[0][0],
            headers={"X-Forwarded-For": "192.0.2.8"},
        )
        assert direct.status_code == 403

    async def attempt(i, ip, origin, sync=False):
        async with httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(local_address=ip),
            timeout=30,
            trust_env=False,
        ) as client:
            data, uid = accounts[i]
            fake = f"192.0.2.{i + 1}"
            forged = {
                **headers(origin),
                "Forwarded": "for=" + fake,
                "X-Forwarded-For": fake,
                "X-Real-IP": fake,
                "X-Workflo-Login": "untrusted",
            }
            if sync:
                await gate.wait()
            result = await client.post(
                origin + route, headers=forged, json={**login, "body": data}
            )
            if not sync:
                return result.status_code
            assert result.status_code == 200, (i, result.status_code)
            assert set(result.json()) == {"expiresIn"}
            check = await client.post(
                second + route, headers=headers(second), json=read
            )
            assert check.status_code == 200 and check.json()[0]["user_id"] == uid
            return result.cookies["workflo-local"], check.headers["x-workflo-context"]

    await asyncio.to_thread(tls_check, accounts[0][0])
    with node(second):
        with node(first):
            sessions = await asyncio.gather(
                *(attempt(i, f"127.0.0.{10 + i}", first, True) for i in range(12))
            )
            assert len({s[0] for s in sessions}) == 12
            print(
                "PASS 12/12 concurrent distinct socket IPs, independent accounts verified across replicas"
            )
            codes = await asyncio.gather(
                *(
                    attempt(i, "127.0.0.33", first if i % 2 else second)
                    for i in range(6)
                )
            )
            assert sorted(codes) == [200] * 5 + [429], codes
            print(
                "PASS one IP across two replicas, five allowed and one 429 despite changing headers"
            )
        with node(first):
            sid, context = sessions[0]
            async with httpx.AsyncClient(trust_env=False) as client:
                h = {"Cookie": "workflo-local=" + sid, "X-Workflo-Context": context}

                async def check(origin):
                    return await client.post(
                        origin + route, headers={**headers(origin), **h}, json=read
                    )

                assert (await check(first)).json()[0]["user_id"] == accounts[0][1]
                out = await client.post(
                    first + route,
                    headers={**headers(first), **h},
                    json={"path": "logout"},
                )
                assert (
                    out.status_code == 200 and (await check(second)).status_code == 401
                )
                print(
                    "PASS restart continuity, revocation and old-cookie rejection across replicas"
                )
                db = await asyncpg.connect(os.environ["WORKFLO_SESSION_DATABASE"])
                try:
                    rows = await db.fetch(
                        "SELECT handle_hash,sealed FROM dashboard.sessions"
                    )
                    assert all(
                        len(row["handle_hash"]) == 64
                        and b'"token"' not in row["sealed"]
                        for row in rows
                    )
                    await db.execute("""INSERT INTO dashboard.sessions SELECT n,md5(n::text),decode('00','hex'),now()+interval '2 minutes'
                    FROM generate_series(1,500) n WHERE NOT EXISTS(SELECT FROM dashboard.sessions WHERE slot=n)""")
                    assert await attempt(0, "127.0.0.42", second) == 503
                    assert (
                        await db.fetchval("SELECT count(*) FROM dashboard.sessions")
                        == 500
                    )
                    print("PASS bounded session store rejects overflow at 500 slots")
                finally:
                    await db.execute(
                        "DELETE FROM dashboard.sessions WHERE sealed=decode('00','hex')"
                    )
                    await db.close()
                assert (await client.get(first + "/v1/auth/login")).status_code == 404
                owner = await asyncpg.connect(
                    "postgresql://wf_owner@127.0.0.1:55433/wf_sessions"
                )
                try:
                    sid, context = sessions[1]
                    h = {"Cookie": "workflo-local=" + sid, "X-Workflo-Context": context}
                    await owner.execute(
                        "UPDATE dashboard.sessions SET sealed=set_byte(sealed,0,get_byte(sealed,0)#1) WHERE handle_hash=$1",
                        hashlib.sha256(sid.encode()).hexdigest(),
                    )
                    assert (await check(first)).status_code == 503
                    sid, context = sessions[2]
                    h = {"Cookie": "workflo-local=" + sid, "X-Workflo-Context": context}
                    async with owner.transaction():
                        await owner.execute(
                            "REVOKE SELECT ON dashboard.sessions FROM wf_dashboard"
                        )
                    try:
                        assert (await check(first)).status_code == 503
                        result = await client.post(
                            first + route,
                            headers={**headers(first), **h},
                            json={"path": "logout"},
                        )
                        assert (
                            result.status_code == 502
                            and "Max-Age=0" in result.headers["set-cookie"]
                        )
                    finally:
                        await owner.execute(
                            "GRANT SELECT ON dashboard.sessions TO wf_dashboard"
                        )
                    print(
                        "PASS damaged record, store failure, logout uncertainty and no catch-all forwarding"
                    )
                finally:
                    await owner.close()
            await asyncio.to_thread(
                subprocess.run,
                [sys.executable, "tests/workspace_browser.py"],
                check=True,
            )


if __name__ == "__main__":
    if (
        os.environ["WORKFLO_SESSION_DATABASE"]
        != "postgresql://wf_dashboard@127.0.0.1:55433/wf_sessions"
    ):
        raise RuntimeError("Disposable local session database required")
    asyncio.run(main())
