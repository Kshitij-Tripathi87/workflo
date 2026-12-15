"""Private readiness probe. Emit only stage names, never raw provider errors."""
import asyncio
import json
import sys


async def probe():
    stage = "configuration"
    try:
        from app.core.config import settings
        from app.core.startup_guards import enforce_production_config, is_production

        if not is_production(settings):
            raise RuntimeError
        enforce_production_config(settings)
        stage = "quota"
        from app.core.rate_limit import verify_shared_limiter

        await asyncio.to_thread(verify_shared_limiter)
        stage = "tenant_database"
        from app.db.database import async_session_factory, verify_production_database
        from app.services.oauth_token_service import verify_key_overlap

        await verify_production_database()
        stage = "lookup_key_history"
        async with async_session_factory() as session:
            await verify_key_overlap(session)
    except Exception:  # noqa: BLE001 - fail closed without logging credentials
        print(json.dumps({"ready": False, "failed": stage}))
        return 1
    print(json.dumps({"ready": True}))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(probe()))
