"""Dual-product: `hextunnel` y `nexora-tunnel` son el mismo producto.

Decisión de Pedro (2026-12-02): el servidor debe aceptar AMBOS valores de
`product` mientras el panel activo en la VPS siga siendo la versión 1.1.0
(que manda `hextunnel`) y el cliente nuevo 1.2.0 mande `nexora-tunnel`.

Estos tests cubren el camino COMPLETO, no solo la comparación de producto:
en `authorize`, la release activa se resuelve ANTES de comparar el producto
(`app/services.py: active_release`), así que un cliente `nexora-tunnel`
debe resolver la release activa registrada bajo `hextunnel` — no hay
ninguna release `nexora-tunnel` registrada en ninguno de estos tests.
"""
from __future__ import annotations

import base64
import time

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

from app.signing import canonical_lease


def admin_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def register_release(env: dict, product: str = "hextunnel", version: str = "1.0.0") -> dict:
    response = env["client"].post(
        "/api/v1/admin/releases",
        headers=admin_headers(env["admin_token"]),
        json={
            "product": product,
            "version": version,
            "relative_path": "hextunnel-1.0.0.tar.gz",
            "entrypoint": "bin/hextunnel-private-install",
            "activate": True,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_license(env: dict, **overrides) -> dict:
    payload = {
        "product": "hextunnel",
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


def test_old_client_lease_ok_against_hextunnel_license(test_environment: dict) -> None:
    """(1) Cliente viejo (`hextunnel`) renueva lease OK contra licencia `hextunnel`."""
    env = test_environment
    register_release(env)
    license_data = create_license(env)
    install = authorize(env, product="hextunnel", nonce="a" * 48, key=license_data["key"])
    assert install.status_code == 200, install.text

    response = lease(env, activation_token=install.json()["activation_token"], product="hextunnel")
    assert response.status_code == 200, response.text
    assert response.json()["product"] == "hextunnel"


def test_new_client_lease_ok_against_same_hextunnel_license(test_environment: dict) -> None:
    """(2) Cliente nuevo (`nexora-tunnel`) renueva lease OK contra la MISMA
    licencia `hextunnel`, y la respuesta sigue haciendo echo del product que
    mandó el cliente (es lo que el cliente verifica contra su constante)."""
    env = test_environment
    register_release(env)
    license_data = create_license(env)
    install = authorize(env, product="hextunnel", nonce="b" * 48, key=license_data["key"])
    assert install.status_code == 200, install.text

    response = lease(env, activation_token=install.json()["activation_token"], product="nexora-tunnel")
    assert response.status_code == 200, response.text
    lease_data = response.json()
    assert lease_data["product"] == "nexora-tunnel"

    # La firma cubre el product con echo: el cliente nuevo la verifica
    # contra su constante `nexora-tunnel`.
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


def test_other_product_still_rejected_in_lease_and_authorize(test_environment: dict) -> None:
    """(3) Un producto distinto (`other`) sigue dando 403 en lease y en authorize."""
    env = test_environment
    release = register_release(env)
    license_data = create_license(env)
    install = authorize(env, product="hextunnel", nonce="c" * 48, key=license_data["key"])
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


def test_upgrade_with_new_client_product(test_environment: dict) -> None:
    """(4) Authorize upgrade con `nexora-tunnel` contra licencia `hextunnel`
    + release `hextunnel` activa funciona (sin release `nexora-tunnel`)."""
    env = test_environment
    release = register_release(env)
    license_data = create_license(env)
    install = authorize(env, product="hextunnel", nonce="e" * 48, key=license_data["key"])
    assert install.status_code == 200, install.text

    upgrade = authorize(
        env,
        product="nexora-tunnel",
        nonce="f" * 48,
        action="upgrade",
        activation_token=install.json()["activation_token"],
    )
    assert upgrade.status_code == 200, upgrade.text
    payload = upgrade.json()
    assert payload["status"] == "valid"
    # La release resuelta es la registrada bajo `hextunnel`.
    assert payload["version"] == release["version"]
    assert payload["package_sha256"] == release["sha256"]
    assert payload["activation_token"] != install.json()["activation_token"]

    # Y el lease posterior con el token nuevo también acepta `nexora-tunnel`.
    renewed = lease(env, activation_token=payload["activation_token"], product="nexora-tunnel")
    assert renewed.status_code == 200, renewed.text


def test_install_with_new_client_product(test_environment: dict) -> None:
    """(5) Authorize install con `nexora-tunnel` contra key `hextunnel` funciona
    (sin release `nexora-tunnel` registrada: resuelve la `hextunnel`)."""
    env = test_environment
    release = register_release(env)
    license_data = create_license(env)

    install = authorize(env, product="nexora-tunnel", nonce="1" * 48, key=license_data["key"])
    assert install.status_code == 200, install.text
    payload = install.json()
    assert payload["status"] == "valid"
    assert payload["version"] == release["version"]
    assert payload["package_sha256"] == release["sha256"]


def test_new_client_without_any_release_still_503(test_environment: dict) -> None:
    """El alias no inventa una release: sin release activa (de ningún
    alias), un cliente `nexora-tunnel` sigue dando 503 como el viejo."""
    env = test_environment
    license_data = create_license(env)

    install = authorize(env, product="nexora-tunnel", nonce="2" * 48, key=license_data["key"])
    assert install.status_code == 503, install.text
    assert install.json()["detail"] == "No existe una versión publicada para este producto"
