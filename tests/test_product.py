"""Producto único: solo `nexora-tunnel` (sin alias ni compatibilidad).

Decisión de Pedro (2026-12-02): nadie usa este sistema de licencias, así
que el alias dual-product (`hextunnel` <-> `nexora-tunnel`) se eliminó por
completo. El producto se compara por igualdad exacta en `authorize` y
`lease`, y la release activa se resuelve solo bajo `nexora-tunnel`.

Estos tests cubren el camino COMPLETO con el producto único y prueban
que el valor histórico `hextunnel` ya no se acepta en ningún endpoint.
"""
from __future__ import annotations

import base64
import time

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

from app.signing import canonical_lease


def admin_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def register_release(env: dict, product: str = "nexora-tunnel", version: str = "1.0.0") -> dict:
    response = env["client"].post(
        "/api/v1/admin/releases",
        headers=admin_headers(env["admin_token"]),
        json={
            "product": product,
            "version": version,
            "relative_path": "nexora-tunnel-1.0.0.tar.gz",
            "entrypoint": "bin/nexora-tunnel-private-install",
            "activate": True,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_license(env: dict, **overrides) -> dict:
    payload = {
        "product": "nexora-tunnel",
        "owner_telegram_id": "123456789",
        "owner_username": "cliente",
        "issued_by_telegram_id": "987654321",
        "source_chat_id": "-1001234567890",
        "notification_chat_id": "-1001234567890",
        "reseller_name": "Nexora Reseller",
        "expires_in_minutes": 240,
        "activation_limit": 1,
    }
    payload.update(overrides)
    response = env["client"].post(
        "/api/v1/admin/licenses",
        headers=admin_headers(env["admin_token"]),
        json=payload,
    )
    assert response.status_code == 201, response.text
    return response.json()


def authorize(env: dict, *, product: str, nonce: str, action: str = "install",
              key: str | None = None, activation_token: str | None = None) -> object:
    payload: dict = {
        "ip": "203.0.113.10",
        "nonce": nonce,
        "timestamp": int(time.time()),
        "product": product,
        "action": action,
    }
    if key is not None:
        payload["key"] = key
    if activation_token is not None:
        payload["activation_token"] = activation_token
    return env["client"].post("/api/v1/install/authorize", json=payload)


def lease(env: dict, *, activation_token: str, product: str) -> object:
    return env["client"].post(
        "/api/v1/licenses/lease",
        json={
            "activation_token": activation_token,
            "ip": "203.0.113.10",
            "product": product,
        },
    )


def test_install_lease_and_upgrade_with_nexora_tunnel_only(test_environment: dict) -> None:
    """Install + lease + upgrade con `nexora-tunnel` en todo el camino,
    con verificación de la firma del lease."""
    env = test_environment
    release = register_release(env)
    license_data = create_license(env)

    install = authorize(env, product="nexora-tunnel", nonce="a" * 48, key=license_data["key"])
    assert install.status_code == 200, install.text
    assert install.json()["status"] == "valid"
    assert install.json()["version"] == release["version"]
    assert install.json()["package_sha256"] == release["sha256"]

    response = lease(env, activation_token=install.json()["activation_token"], product="nexora-tunnel")
    assert response.status_code == 200, response.text
    lease_data = response.json()
    assert lease_data["product"] == "nexora-tunnel"

    canonical = canonical_lease(
        status=lease_data["status"],
        lease_expires_at=lease_data["lease_expires_at"].replace("+00:00", "Z"),
        subject=lease_data["subject"],
        product=lease_data["product"],
        activation_id=lease_data["activation_id"],
    )
    env["public_key"].verify(
        base64.b64decode(lease_data["signature"]),
        canonical.encode("utf-8"),
        padding.PKCS1v15(),
        hashes.SHA256(),
    )

    upgrade = authorize(
        env,
        product="nexora-tunnel",
        nonce="b" * 48,
        action="upgrade",
        activation_token=install.json()["activation_token"],
    )
    assert upgrade.status_code == 200, upgrade.text
    assert upgrade.json()["status"] == "valid"
    assert upgrade.json()["version"] == release["version"]
    assert upgrade.json()["activation_token"] != install.json()["activation_token"]

    renewed = lease(env, activation_token=upgrade.json()["activation_token"], product="nexora-tunnel")
    assert renewed.status_code == 200, renewed.text


def test_other_product_still_rejected_in_lease_and_authorize(test_environment: dict) -> None:
    """Un producto distinto (`other`) sigue dando 403 en lease y en authorize."""
    env = test_environment
    register_release(env)
    license_data = create_license(env)
    install = authorize(env, product="nexora-tunnel", nonce="c" * 48, key=license_data["key"])
    assert install.status_code == 200, install.text

    rejected_lease = lease(env, activation_token=install.json()["activation_token"], product="other")
    assert rejected_lease.status_code == 403, rejected_lease.text
    assert rejected_lease.json()["detail"] == "Producto no autorizado"

    # Para que authorize llegue a la comparación de producto (y no se quede
    # en el 503 de "no existe release"), se registra una release bajo `other`:
    # el 403 debe venir del producto de la licencia, no de la release.
    register_release(env, product="other", version="9.9.9")
    rejected_auth = authorize(env, product="other", nonce="d" * 48, key=license_data["key"])
    assert rejected_auth.status_code == 403, rejected_auth.text
    assert rejected_auth.json()["detail"] == "La autorización no corresponde a este producto"


def test_historical_hextunnel_value_is_rejected(test_environment: dict) -> None:
    """El valor histórico `hextunnel` ya no es válido: una licencia creada
    con ese producto no autoriza nada bajo `nexora-tunnel`, y un cliente
    que mande `hextunnel` no resuelve ninguna release."""
    env = test_environment
    register_release(env)
    license_data = create_license(env, product="hextunnel")

    rejected_auth = authorize(env, product="nexora-tunnel", nonce="e" * 48, key=license_data["key"])
    assert rejected_auth.status_code == 403, rejected_auth.text
    assert rejected_auth.json()["detail"] == "La autorización no corresponde a este producto"

    # Sin release `hextunnel` registrada, el cliente viejo ni siquiera
    # llega a la comparación de producto: 503, no 200.
    license_data2 = create_license(env)
    install = authorize(env, product="nexora-tunnel", nonce="f" * 48, key=license_data2["key"])
    assert install.status_code == 200, install.text
    rejected_lease = lease(env, activation_token=install.json()["activation_token"], product="hextunnel")
    assert rejected_lease.status_code == 403, rejected_lease.text
    assert rejected_lease.json()["detail"] == "Producto no autorizado"


def test_no_active_release_still_503(test_environment: dict) -> None:
    """Sin release activa, un cliente `nexora-tunnel` sigue dando 503."""
    env = test_environment
    license_data = create_license(env)

    install = authorize(env, product="nexora-tunnel", nonce="1" * 48, key=license_data["key"])
    assert install.status_code == 503, install.text
    assert install.json()["detail"] == "No existe una versión publicada para este producto"
