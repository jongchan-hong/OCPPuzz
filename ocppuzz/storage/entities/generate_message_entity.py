import random

from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import relationship
from ocppuzz.storage.entities.base_entity import BaseEntity, session
from sqlalchemy import Column, String, Integer, ForeignKey
import json

from ocppuzz.storage.entities.test_execution_entity import TestExecutionEntity
from ocppuzz.exceptions.uncreatable_value_exception import UncreatableValueException
from dateutil import parser
from datetime import datetime, timedelta, timezone


def _normalize_nonnegative_int32(values, key):
    if key in values and values[key] < 0:
        # The absolute value of the smallest signed integer is out of range.
        values[key] = min(-values[key], 2**31 - 1)


def _normalize_schedule(schedule, kind, start):
    periods = schedule.get("chargingSchedulePeriod", [])
    if periods:
        periods[0]["startPeriod"] = 0
    for period in periods:
        limit = period.get("limit")
        if isinstance(limit, str):
            try:
                limit = float(limit)
            except ValueError:
                continue
        if isinstance(limit, (int, float)):
            period["limit"] = round(limit, 1)

    if kind == "Relative":
        schedule.pop("startSchedule", None)
    elif kind in ("Absolute", "Recurring"):
        schedule.setdefault("startSchedule", start.isoformat(timespec="milliseconds"))


def _normalize_profile(payload, context, test):
    profile = payload["chargingProfile"]
    purpose = profile["chargingProfilePurpose"]
    if purpose == "ChargingStationExternalConstraints":
        choices = ["ChargingStationMaxProfile", "TxDefaultProfile"]
        if context.get_saved_transaction_id():
            choices.append("TxProfile")
        purpose = profile["chargingProfilePurpose"] = random.choice(choices)
    if purpose == "ChargingStationMaxProfile":
        payload["evseId"] = 0
        if profile["chargingProfileKind"] == "Relative":
            profile["chargingProfileKind"] = random.choice(["Recurring", "Absolute"])
    if purpose == "TxProfile":
        transaction_id = context.get_saved_transaction_id()
        if not transaction_id and not test:
            raise UncreatableValueException("TxProfile Must Have Transaction ID")
        profile["transactionId"] = transaction_id or "temp-transaction-id"

    now = datetime.now(timezone.utc)
    if "validTo" in profile and parser.isoparse(profile["validTo"]) < now:
        profile["validTo"] = (now + timedelta(weeks=1)).isoformat(timespec="milliseconds")
    for schedule in profile.get("chargingSchedule", []):
        _normalize_schedule(schedule, profile["chargingProfileKind"], now)


class GenerateMessageEntity(BaseEntity):
    __tablename__ = 'generate_message'

    message_type_id = Column(Integer, nullable=False)
    action = Column(String(100), nullable=False)
    payload = Column(LONGTEXT, nullable=False)

    generate_rule_combination_id = Column(Integer, ForeignKey('generate_rule_combination.id'))
    generate_rule_combination_entity = relationship("GenerateRuleCombinationEntity", back_populates="generate_message_list")

    test_id = Column(Integer, ForeignKey("test.id"))
    test_entity = relationship("TestEntity", back_populates="generate_message_list")

    scenario_test_detail_set_id = Column(Integer, ForeignKey("scenario_test_detail_set.id"))
    scenario_test_detail_set_entity = relationship("ScenarioTestDetailSetEntity", back_populates="generate_message_list")


    test_execution_list = relationship(
        argument=TestExecutionEntity,
        back_populates="generate_message_entity",
        cascade="all, delete-orphan"
    )

    send_trigger_entity = relationship(
        argument="SendTriggerEntity",
        back_populates="generate_message_entity",
        uselist=False
    )

    def patch_payload(self, context, test=False):
        payload = self.get_payload_dict()
        action = self.action.removesuffix("Request")
        if action in ("SetChargingProfile", "RequestStartTransaction", "ReserveNow"):
            _normalize_nonnegative_int32(payload, "evseId")
        if action in ("SetChargingProfile", "RequestStartTransaction"):
            _normalize_nonnegative_int32(payload.get("chargingProfile", {}), "stackLevel")

        if action == "SetChargingProfile":
            _normalize_profile(payload, context, test)
        elif action == "GetChargingProfiles":
            profile = payload["chargingProfile"]
            if "chargingProfileId" in profile:
                for key in ("chargingProfilePurpose", "stackLevel", "chargingLimitSource"):
                    profile.pop(key, None)
        elif action == "CancelReservation":
            reservation_id = context.get_reservation_id()
            if reservation_id is not None:
                payload["reservationId"] = reservation_id
        self.payload = json.dumps(payload, ensure_ascii=False)
        session.commit()
        return payload.get("evseId")

    def get_payload_dict(self):
        try:
            parsed_payload = json.loads(self.payload)
            return parsed_payload
        except json.JSONDecodeError as e:
            import traceback
            traceback.print_exc()
            return None

    def get_call_json(self):
        return json.dumps([
            self.message_type_id,
            str(self.id),
            self.action.removesuffix("Request"),
            self.get_payload_dict()
        ], ensure_ascii=False)

    def get_call_result_json(self):
        return json.dumps([
            self.message_type_id,
            str(self.id),
            self.get_payload_dict()
        ], ensure_ascii=False)


