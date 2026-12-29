"""Verify the stored request after scenario-specific adjustments, without a database."""

from datetime import datetime, timezone
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from jsonschema import Draft6Validator, FormatChecker

from ocppuzz.constants.version_config import version201
from ocppuzz.exceptions.uncreatable_value_exception import UncreatableValueException
from ocppuzz.generation.payload_context import PayloadContext
from ocppuzz.storage.entities.generate_message_entity import GenerateMessageEntity


class MessagePayloadTests(unittest.TestCase):
    def setUp(self):
        self.context = PayloadContext()

    def adjust(self, action, payload):
        entity = SimpleNamespace(action=action, payload=json.dumps(payload))
        entity.get_payload_dict = lambda: json.loads(entity.payload)
        with patch("ocppuzz.storage.entities.generate_message_entity.session") as session:
            evse = GenerateMessageEntity.patch_payload(entity, self.context)
            session.commit.assert_called_once_with()
        result = json.loads(entity.payload)
        self.assertEqual(evse, result.get("evseId"))
        return result

    @staticmethod
    def profile(purpose, kind="Absolute"):
        return {"evseId": 2, "chargingProfile": {
            "id": 17, "stackLevel": -4, "chargingProfilePurpose": purpose,
            "chargingProfileKind": kind, "validTo": "2020-01-01T00:00:00Z",
            "chargingSchedule": [{
                "id": 1, "chargingRateUnit": "W",
                "chargingSchedulePeriod": [{"startPeriod": 60, "limit": 15.27}],
            }],
        }}

    def test_schema_action_and_legacy_name_apply_the_same_schedule_rules(self):
        path = Path(__file__).resolve().parents[1] / version201.get_schema_path("SetChargingProfileRequest")
        validator = Draft6Validator(json.loads(path.read_text(encoding="utf-8")), format_checker=FormatChecker())
        for action in ("SetChargingProfileRequest", "SetChargingProfile"):
            with self.subTest(action=action):
                result = self.adjust(action, self.profile("ChargingStationMaxProfile"))
                validator.validate(result)
                self.assertEqual(result["evseId"], 0)
                profile = result["chargingProfile"]
                self.assertEqual(profile["stackLevel"], 4)
                schedule, = profile["chargingSchedule"]
                period, = schedule["chargingSchedulePeriod"]
                self.assertEqual(period, {"startPeriod": 0, "limit": 15.3})
                for value in (schedule["startSchedule"], profile["validTo"]):
                    self.assertRegex(value, r"\.\d{3}(Z|[+-]\d\d:\d\d)$")
                end = datetime.fromisoformat(profile["validTo"])
                self.assertGreater(end, datetime.now(timezone.utc))
                self.assertLess(datetime.fromisoformat(schedule["startSchedule"]), end)

    def test_relative_transaction_profile_uses_the_active_transaction(self):
        payload = self.profile("TxProfile", "Relative")
        payload["chargingProfile"]["chargingSchedule"][0]["startSchedule"] = "2020-01-01T00:00:00Z"
        with self.assertRaises(UncreatableValueException):
            self.adjust("SetChargingProfileRequest", payload)
        self.context.generate_message_entity_list.append(SimpleNamespace(
            action="TransactionEventRequest",
            get_payload_dict=lambda: {"eventType": "Started", "transactionInfo": {"transactionId": "current"}},
        ))
        profile = self.adjust("SetChargingProfileRequest", payload)["chargingProfile"]
        self.assertEqual(profile["transactionId"], "current")
        self.assertNotIn("startSchedule", profile["chargingSchedule"][0])

    def test_absolute_value_does_not_overflow_signed_int32(self):
        for action in ("ReserveNowRequest", "RequestStartTransactionRequest", "SetChargingProfileRequest"):
            with self.subTest(action=action):
                payload = self.profile("TxDefaultProfile") if action != "ReserveNowRequest" else {}
                payload["evseId"] = -(2**31)
                if "chargingProfile" in payload:
                    payload["chargingProfile"]["stackLevel"] = -(2**31)
                adjusted = self.adjust(action, payload)
                self.assertTrue(0 < adjusted["evseId"] < 2**31)
                if "chargingProfile" in adjusted:
                    self.assertTrue(0 <= adjusted["chargingProfile"]["stackLevel"] < 2**31)
