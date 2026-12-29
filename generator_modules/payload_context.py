from typing import List

from ocppuzz.storage.entities.generate_message_entity import GenerateMessageEntity


class PayloadContext:
    REPORT_REQUESTS = {
        "NotifyReportRequest": ("GetBaseReportRequest", "GetReportRequest"),
        "NotifyMonitoringReportRequest": ("GetMonitoringReportRequest",),
        "NotifyCustomerInformationRequest": ("CustomerInformationRequest",),
        "NotifyEventRequest": (),
    }

    def __init__(self, generate_message_entity_list:List[GenerateMessageEntity] = None):
        self.required_reservation_id_constraint = False
        self.required_id_token_constraint = False
        self.generate_message_entity_list = generate_message_entity_list if generate_message_entity_list is not None else []
        self.event_type = None
        self.force_event_type = None
        self.force_remove_id_token = False
        self.trigger_reason = None
        self.variable_map = {}
        self.once_per_transaction_map = {}
        self.ev_connection_trigger_reason_list = [
            "CablePluggedIn"
        ]
        self.ev_connection_trigger = False
        self.force_trigger_reason = None


    def _latest_payload(self, action):
        for message in reversed(self.generate_message_entity_list):
            if message.action == action:
                return message.get_payload_dict() or {}
        return {}

    def _transaction_messages(self):
        """Walk the current transaction newest first, stopping at its boundary."""
        for message in reversed(self.generate_message_entity_list):
            if message.action != "TransactionEventRequest":
                yield message.action, None
                continue
            payload = message.get_payload_dict() or {}
            event = payload.get("eventType")
            if event == "Ended":
                break
            yield message.action, payload
            if event == "Started":
                break

    def _transaction_events(self):
        for action, payload in self._transaction_messages():
            if action == "TransactionEventRequest":
                yield payload

    def sent_public_key(self):
        return any(self.contains_public_key(event) for event in self._transaction_events())

    def set_force_trigger_reason(self, reason):
        self.force_trigger_reason = reason

    def get_started_id_token(self):
        for event in self._transaction_events():
            if event.get("eventType") == "Started":
                return event.get("idToken") or False
        return False

    def contains_public_key(self, obj):
        if isinstance(obj, dict):
            if "publicKey" in obj and obj["publicKey"]:
                return True
            return any(self.contains_public_key(v) for v in obj.values())
        elif isinstance(obj, list):
            return any(self.contains_public_key(item) for item in obj)
        return False

    def set_variable_data_list(self, variable_data_list):
        for variable_data in variable_data_list:
            self.variable_map[(variable_data["component"]["name"], variable_data["variable"]["name"])] = variable_data["attributeValue"]

    def get_variable_value(self, component_name, variable_name):
        return self.variable_map.get((component_name, variable_name))

    def set_event_type(self, event_type):
        self.event_type = event_type

    def refresh(self):
        self.event_type = None
        self.trigger_reason = None

    def take_transaction_overrides(self):
        fields = {"eventType": self.force_event_type, "triggerReason": self.force_trigger_reason}
        self.force_event_type = self.force_trigger_reason = None
        return {name: value for name, value in fields.items() if value is not None}

    def update_transaction_fields(self, payload):
        self.event_type = payload.get("eventType")
        self.trigger_reason = payload.get("triggerReason")

    def get_trigger_reason(self, values):
        if self.trigger_reason in values:
            return self.trigger_reason
        for message in reversed(self.generate_message_entity_list):
            if message.action in values:
                return message.action
        return None

    def pending_remote_start_id(self):
        """F01.FR.25 / F02.FR.01. Match the next event in this scenario."""
        for message in reversed(self.generate_message_entity_list):
            if message.action == "TransactionEventRequest":
                break
            if message.action == "RequestStartTransactionResponse":
                if (message.get_payload_dict() or {}).get("status") == "Rejected":
                    break
            if message.action == "RequestStartTransactionRequest":
                return (message.get_payload_dict() or {}).get("remoteStartId")
        return None

    def get_provided_in_id(self, message_name):
        sources = {message_name} if isinstance(message_name, str) else set(message_name)
        if sources == {"RequestStartTransactionRequest"}:
            return self.pending_remote_start_id()
        # The descriptive text abbreviates GetMonitoringReportRequest.
        if "GetMonitoringRequest" in sources:
            sources.add("GetMonitoringReportRequest")
        for message in reversed(self.generate_message_entity_list):
            if message.action in sources:
                key = "remoteStartId" if message.action == "RequestStartTransactionRequest" else "requestId"
                value = message.get_payload_dict().get(key)
                if value is not None:
                    return value
        return None

    def last_transaction_event_type(self):
        return self._latest_payload("TransactionEventRequest").get("eventType")

    def previous_transaction_event(self, transaction_id=None, evse_id=None):
        """Find the last event for the selected transaction, even if it omitted evse."""
        if self.event_type == "Started":
            return {}
        if transaction_id is None and evse_id is None:
            return next(self._transaction_events(), {})
        latest = {}
        for message in reversed(self.generate_message_entity_list):
            if message.action != "TransactionEventRequest":
                continue
            event = message.get_payload_dict() or {}
            key = (event.get("transactionInfo") or {}).get("transactionId")
            if key is None:
                continue
            latest.setdefault(key, event)
            if transaction_id is not None:
                if key != transaction_id:
                    continue
            elif (event.get("evse") or {}).get("id") != evse_id:
                continue
            return {} if latest[key].get("eventType") == "Ended" else latest[key]
        return {}

    def next_report_sequence(self, action):
        sources = self.REPORT_REQUESTS.get(action)
        if sources is None:
            return None
        request_id = self.get_provided_in_id(sources) if sources else None
        for message in reversed(self.generate_message_entity_list):
            if message.action in sources:
                break
            if message.action != action:
                continue
            previous = message.get_payload_dict() or {}
            if previous.get("requestId") != request_id:
                continue
            if previous.get("tbc") is True:
                return previous.get("seqNo", -1) + 1
            break
        return 0

    def is_stopped_by_request_stop_transaction_request(self):
        return self.get_stopped_by_message() == "RequestStopTransactionRequest"

    def certificate_type_provided_in_sign_request(self):
        return self._latest_payload("SignCertificateRequest").get("certificateType") is not None

    def get_saved_transaction_id(self):
        for event in self._transaction_events():
            transaction_id = (event.get("transactionInfo") or {}).get("transactionId")
            if transaction_id is not None:
                return transaction_id
        return None

    def set_trigger_reason(self, trigger_reason):
        self.trigger_reason = trigger_reason

    def is_trigger_by_trigger_message_request(self):
        for generate_message_entity in self.generate_message_entity_list:
            if generate_message_entity.action == "TriggerMessageRequest":
                return True
        return False

    def get_stopped_by_message(self):
        for action, _ in self._transaction_messages():
            if action in ("RequestStopTransactionRequest", "ResetRequest"):
                return action
        return None

    def is_first_transaction(self):
        return next(self._transaction_events(), None) is None

    def set_force_event_type(self, event_type):
        self.force_event_type = event_type

    def set_force_remove_id_token(self):
        self.force_remove_id_token = True

    def set_ev_connection_trigger(self, ev_connection_trigger):
        self.ev_connection_trigger = ev_connection_trigger
    def required_reservation_id(self):
        self.required_reservation_id_constraint = True

    def required_id_token(self):
        self.required_id_token_constraint = True

    def firmware_update_ongoing(self):
        status = self._latest_payload("FirmwareStatusNotificationRequest").get("status")
        return status in {
            "Downloading", "DownloadScheduled", "DownloadPaused", "Downloaded",
            "SignatureVerified", "Installing", "InstallRebooting", "InstallScheduled",
        }

    def has_sent_public_key_before(self):
        return "true" if self.sent_public_key() else "false"

    def get_reservation_id(self):
        return self._latest_payload("ReserveNowRequest").get("id")

    def is_first_transaction_event_with_reservation_id(self):
        return not any(event.get("reservationId") is not None for event in self._transaction_events())

    def is_first_transaction_event_after_ev_connection_equal_true(self, trigger_reason):
        if trigger_reason in self.ev_connection_trigger_reason_list:
            return True
        return self.exist_ev_connection()

    def exist_ev_connection(self):
        return not any(
            event.get("triggerReason") in self.ev_connection_trigger_reason_list or event.get("evse") is not None
            for event in self._transaction_events()
        )

    def is_first_transaction_event_after_authorization(self):
        for message in reversed(self.generate_message_entity_list):
            if message.action == "AuthorizeRequest":
                return True
            if message.action == "TransactionEventRequest":
                return False
        return False

    def token_sent_since_authorization(self):
        for action, event in self._transaction_messages():
            if action == "AuthorizeRequest":
                return False
            if event is not None and event.get("idToken") is not None:
                return True
        return False



