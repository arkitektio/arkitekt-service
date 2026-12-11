"""The config blocks most services share, written from a hub's facts.

Every service of a hub is a Django server on the same Postgres, redis and object store, and
spells those four blocks the same way. They are here so that a service's ``render`` says only
what is its own. A release that spells one of them differently writes that block itself.
"""

from __future__ import annotations

from arkitekt_service.contract.contract import Refused
from arkitekt_service.contract.description import MAIN_DATABASE
from arkitekt_service.contract.facts import Facts
from arkitekt_service.contract.json_types import JSON

#: The offer a hub's rekuest makes to the services that report to it: the agents' endpoint.
AGENT = "agent"

#: The offer of the collector a hub's operator chose: where OTLP over HTTP is sent.
OTLP = "otlp"


def django(facts: Facts) -> dict[str, JSON]:
    """``django``: the server's own settings."""
    admin = facts.me.admin
    return {
        "admin": {
            "username": admin.username,
            "password": admin.password,
            "email": admin.email,
        }
        if admin
        else None,
        "csrf_trusted_origins": [*facts.hub.origins],
        "debug": facts.me.debug,
        "force_script_name": facts.me.path,
        "hosts": [*facts.me.allowed_hosts],
        "secret_key": facts.me.secret_key,
    }


def postgres(facts: Facts, name: str = MAIN_DATABASE) -> dict[str, JSON]:
    """``postgres``: one of the service's databases, by the name it asked for it under."""
    database = facts.databases.get(name)
    if database is None:
        raise Refused(
            f"it needs a database called `{name}`, and this hub gives it none"
        )
    return {
        "host": database.host,
        "port": database.port,
        "db_name": database.name,
        "username": database.username,
        "password": database.password,
    }


def redis(facts: Facts) -> dict[str, JSON]:
    """``redis``: the hub's redis."""
    if facts.redis is None:
        raise Refused("it needs a redis, and this hub gives it none")
    return {"host": facts.redis.host, "port": facts.redis.port}


def datalayer(facts: Facts, *required: str) -> dict[str, JSON]:
    """``datalayer``: the object store, and a ``<purpose>: {bucket: …}`` entry per bucket made for the service."""
    if facts.storage is None:
        raise Refused("it needs object storage, and this hub gives it none")
    storage = facts.storage
    missing = [purpose for purpose in required if purpose not in storage.buckets]
    if missing:
        raise Refused(
            f"it needs a bucket for {', '.join(missing)}, and this hub made none"
        )
    return {
        "access_key": storage.access_key,
        "secret_key": storage.secret_key,
        "host": storage.host,
        "port": storage.port,
        "protocol": storage.protocol,
        "region": storage.region,
        **({"role_arn": storage.role_arn} if storage.role_arn else {}),
        **(
            {"session_duration_seconds": storage.session_duration_seconds}
            if storage.session_duration_seconds
            else {}
        ),
        **{purpose: {"bucket": bucket} for purpose, bucket in storage.buckets.items()},
    }


def instance(facts: Facts) -> dict[str, JSON]:
    """``instance``: the service's own key, and whom it trusts."""
    if facts.instance is None:
        raise Refused("it needs an instance key, and this hub gives it none")
    block: dict[str, JSON] = {
        "private_key": facts.instance.private_key,
        "trust": facts.instance.trust.model_dump(exclude_none=True),
    }
    if facts.instance.settings_uri:
        block["settings_uri"] = facts.instance.settings_uri
    return block


def rekuest_hook(facts: Facts) -> dict[str, JSON] | None:
    """``rekuest_hook``: where the service reports to, when the hub runs a rekuest."""
    for peer in facts.offering(AGENT).values():
        return {"rekuest_url": peer.offers[AGENT]}
    return None


def telemetry(facts: Facts) -> dict[str, JSON] | None:
    """``telemetry``: the collector the hub's operator chose, when the hub has one.

    A hub that names none gets no block, and the service records nothing. ``metrics`` is switched
    off for a collector that says it takes none; what else the operator sets (``sample_ratio``,
    ``statements``) is laid over as any override is.
    """
    for peer in facts.offering(OTLP).values():
        block: dict[str, JSON] = {"endpoint": peer.offers[OTLP]}
        if peer.settings.get("metrics", "").strip().lower() == "false":
            block["metrics"] = False
        return block
    return None


def server(facts: Facts) -> dict[str, JSON]:
    """The four blocks every service has: ``django``, ``postgres``, ``redis``, ``authentikate``.

    And ``telemetry``, on a hub whose operator turned it on: every service sends to the same
    collector, so it is written here once rather than by each release.
    """
    document: dict[str, JSON] = {
        "django": django(facts),
        "postgres": postgres(facts),
        "redis": redis(facts),
        "authentikate": facts.hub.auth,
    }
    collector = telemetry(facts)
    if collector is not None:
        document["telemetry"] = collector
    return document
