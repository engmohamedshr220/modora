"""Validate the effective private Compose configuration without printing secrets."""

import json
import sys


def main():
    config = json.load(sys.stdin)
    project, owner = sys.argv[1:3]
    services = config["services"]
    if set(services) != {"postgres", "redis", "migrate", "web", "worker", "beat", "verify"}:
        raise ValueError("Unexpected services")
    for name, service in services.items():
        if service.get("ports") or service.get("network_mode") or service.get("privileged"):
            raise ValueError(f"Unexpected exposure for {name}")
        if service.get("labels", {}).get("modora.owner") != owner:
            raise ValueError(f"Missing ownership for {name}")
        if service.get("networks") != {"default": None}:
            raise ValueError(f"Unexpected network for {name}")
    if set(config["networks"]) != {"default"} or set(config["volumes"]) != {
        "postgres_data",
        "legal_documents",
    }:
        raise ValueError("Unexpected storage or networking")
    for kind in ("networks", "volumes"):
        for resource in config[kind].values():
            if not resource["name"].startswith(project + "_") or resource.get("external"):
                raise ValueError("Resource outside project")
            if resource.get("labels", {}).get("modora.owner") != owner:
                raise ValueError("Resource ownership missing")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, ValueError) as error:
        sys.exit(f"Invalid private Compose configuration: {error}")
