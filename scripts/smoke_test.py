# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import argparse
import json
import os

import httpx


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"} if token else {}


def run_smoke(base_url: str, *, memory: bool, chat: bool) -> dict[str, object]:
    api_key = os.environ.get("SOVRANO_API_KEY", "")
    admin_key = os.environ.get("SOVRANO_ADMIN_API_KEY", "") or api_key
    api_headers = _headers(api_key)
    admin_headers = _headers(admin_key)
    base = base_url.rstrip("/")
    results: dict[str, object] = {}
    with httpx.Client(timeout=60.0) as client:
        health = client.get(f"{base}/health")
        health_data = health.json()
        results["health"] = {
            "status_code": health.status_code,
            "status": health_data.get("status"),
            "models_available": health_data.get("models_available"),
            "public_model_id": health_data.get("public_model_id"),
            "copyright": health_data.get("copyright"),
        }

        models = client.get(f"{base}/v1/models", headers=api_headers)
        models_data = models.json()
        model_ids = [item.get("id") for item in models_data.get("data", [])]
        results["models"] = {
            "status_code": models.status_code,
            "ids": model_ids,
            "single_unified_identity": model_ids == ["sovrano-claud"],
        }

        resources = client.get(f"{base}/api/system/resources", headers=admin_headers)
        resource_data = resources.json()
        results["resources"] = {
            "status_code": resources.status_code,
            "memory_total_gb": resource_data.get("resources", {}).get("memory_total_gb"),
            "memory_available_gb": resource_data.get("resources", {}).get("memory_available_gb"),
            "memory_budget_gb": resource_data.get("budget", {}).get("memory_budget_gb"),
            "gpus": resource_data.get("resources", {}).get("gpus"),
        }

        model_status = client.get(f"{base}/api/models/status", headers=admin_headers)
        status_data = model_status.json()
        results["model_status"] = {
            "status_code": model_status.status_code,
            "models": {
                slot: {
                    "available": value.get("available"),
                    "compatible": value.get("compatible"),
                    "installed": value.get("installed"),
                    "reason": value.get("reason"),
                }
                for slot, value in status_data.get("models", {}).items()
            },
        }

        invalid_model = client.post(
            f"{base}/v1/chat/completions",
            headers=api_headers,
            json={
                "model": "modelo-inexistente",
                "messages": [{"role": "user", "content": "Olá"}],
            },
        )
        results["unknown_model_rejected"] = {
            "status_code": invalid_model.status_code,
            "code": invalid_model.json().get("error", {}).get("code"),
        }

        if memory:
            conversation_id = "smoke-test-isolated"
            created = client.post(
                f"{base}/api/memory",
                headers=admin_headers,
                json={
                    "content": "Registro isolado de smoke test do SOVRANO Claud.",
                    "kind": "note",
                    "conversation_id": conversation_id,
                    "tags": ["smoke"],
                },
            )
            record = created.json().get("record", {}) if created.status_code == 200 else {}
            record_id = record.get("id")
            search = client.post(
                f"{base}/api/memory/search",
                headers=api_headers,
                json={"query": "smoke test SOVRANO", "conversation_id": conversation_id},
            )
            results["memory_create"] = {
                "status_code": created.status_code,
                "record_id_present": bool(record_id),
            }
            results["memory_search"] = {
                "status_code": search.status_code,
                "mode": search.json().get("mode"),
                "found": any(
                    item.get("record", {}).get("id") == record_id
                    for item in search.json().get("results", [])
                ),
            }
            clear_without_confirm = client.post(
                f"{base}/api/memory/clear",
                headers=admin_headers,
                json={"confirm": False, "conversation_id": conversation_id},
            )
            results["memory_clear_requires_confirm"] = {
                "status_code": clear_without_confirm.status_code,
            }
            if record_id:
                deleted = client.delete(f"{base}/api/memory/{record_id}", headers=admin_headers)
                results["memory_delete_own_record"] = {
                    "status_code": deleted.status_code,
                    "deleted": deleted.json().get("deleted"),
                }

        if chat:
            payload = {
                "model": "sovrano-claud",
                "messages": [
                    {
                        "role": "user",
                        "content": "Responda apenas: SOVRANO Claud operacional.",
                    }
                ],
                "max_tokens": 64,
            }
            response = client.post(
                f"{base}/v1/chat/completions",
                headers=api_headers,
                json=payload,
            )
            if response.status_code == 200:
                body = response.json()
                results["chat"] = {
                    "status_code": 200,
                    "content": body.get("choices", [{}])[0].get("message", {}).get("content"),
                    "sovrano": body.get("sovrano"),
                    "usage": body.get("usage"),
                }
            else:
                results["chat"] = {
                    "status_code": response.status_code,
                    "error": response.json().get("error"),
                }
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke test HTTP do SOVRANO Claud.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--no-memory", action="store_true")
    parser.add_argument("--chat", action="store_true")
    args = parser.parse_args()
    results = run_smoke(args.base_url, memory=not args.no_memory, chat=args.chat)
    print(json.dumps(results, ensure_ascii=False, indent=2))
    health_ok = results.get("health", {}).get("status_code") == 200
    models_ok = results.get("models", {}).get("single_unified_identity") is True
    return 0 if health_ok and models_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
