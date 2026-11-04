import hashlib
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from probe_evolution_templates import ProbeResponse, run_probe


class EvolutionTemplateProbeTests(unittest.TestCase):
    def test_run_probe_uses_only_get_and_redacts_instance_and_secret(self):
        calls = []

        def request(method, url, api_key, timeout):
            calls.append((method, url, api_key, timeout))
            if url.endswith("/instance/fetchInstances"):
                return ProbeResponse(
                    200,
                    [
                        {
                            "name": "synthetic-open",
                            "connectionStatus": "open",
                            "integration": "WHATSAPP-BAILEYS",
                            "businessId": None,
                            "token": "provider-secret",
                            "number": "+15550000001",
                        }
                    ],
                )
            if "/template/find/" not in url:
                return ProbeResponse(200, {"version": "2.3.7"})
            if api_key is None or api_key == "invalid-probe-key":
                return ProbeResponse(
                    401,
                    {
                        "status": 401,
                        "error": "Unauthorized",
                        "response": {"message": "Unauthorized"},
                    },
                )
            if url.endswith("/probe-no-such-instance"):
                return ProbeResponse(
                    404,
                    {
                        "status": 404,
                        "error": "Not Found",
                        "response": {"message": ["instance does not exist"]},
                    },
                )
            return ProbeResponse(
                400,
                {
                    "status": 400,
                    "error": "Bad Request",
                    "message": "Connection error: Error",
                    "details": {
                        "whatsapp_code": "UNKNOWN_ERROR",
                        "context": "template_find",
                    },
                },
            )

        result = run_probe(
            "http://127.0.0.1:8201",
            "real-secret",
            request=request,
        )

        self.assertTrue(calls)
        self.assertEqual({call[0] for call in calls}, {"GET"})
        self.assertEqual(
            result["target"]["instance_name_sha256_12"],
            hashlib.sha256(b"synthetic-open").hexdigest()[:12],
        )
        self.assertEqual(result["target"]["integration"], "WHATSAPP-BAILEYS")
        self.assertFalse(result["target"]["business_id_present"])
        self.assertEqual(result["checks"]["no_auth"]["status"], 401)
        self.assertEqual(result["checks"]["invalid_auth"]["status"], 401)
        self.assertEqual(result["checks"]["valid_auth"]["status"], 400)
        self.assertEqual(
            result["checks"]["valid_auth"]["provider_code"],
            "UNKNOWN_ERROR",
        )
        self.assertEqual(result["checks"]["missing_instance"]["status"], 404)
        serialized = str(result)
        self.assertNotIn("synthetic-open", serialized)
        self.assertNotIn("real-secret", serialized)
        self.assertNotIn("provider-secret", serialized)
        self.assertNotIn("+15550000001", serialized)

    def test_probe_marks_template_read_unavailable_for_baileys(self):
        def request(method, url, api_key, timeout):
            del method, api_key, timeout
            if url.endswith("/instance/fetchInstances"):
                return ProbeResponse(
                    200,
                    [
                        {
                            "name": "synthetic-open",
                            "connectionStatus": "open",
                            "integration": "WHATSAPP-BAILEYS",
                            "businessId": None,
                        }
                    ],
                )
            if url.endswith("/probe-no-such-instance"):
                return ProbeResponse(404, {"error": "Not Found"})
            if "/template/find/" in url:
                return ProbeResponse(
                    400,
                    {
                        "details": {
                            "whatsapp_code": "UNKNOWN_ERROR",
                            "context": "template_find",
                        }
                    },
                )
            return ProbeResponse(200, {"version": "2.3.7"})

        result = run_probe(
            "http://127.0.0.1:8201",
            "real-secret",
            request=request,
        )

        self.assertEqual(
            result["capabilities"]["template_read"],
            "unsupported_on_baileys_instance",
        )
        self.assertEqual(
            result["capabilities"]["template_send"],
            "unsupported_on_baileys_instance",
        )
        self.assertEqual(
            result["capabilities"]["template_sync"],
            "not_exposed_by_v2.3.7",
        )
        self.assertEqual(
            result["capabilities"]["template_response_fields"],
            "unverified_without_whatsapp_business_instance",
        )
        self.assertEqual(
            result["source_contract"]["send"]["required"],
            ["name", "language"],
        )
        self.assertEqual(
            result["source_contract"]["business_loader"]["template"],
            ["name", "language", "components"],
        )
        self.assertEqual(result["scope"]["methods"], ["GET"])
        self.assertFalse(result["scope"]["provider_writes_performed"])


if __name__ == "__main__":
    unittest.main()
