import sys
from enum import Enum
from typing import List
from sqlalchemy import and_
import re
from ocppuzz.generation.fix_value_container import FixValueContainer
from ocppuzz.parsing.parser import Parser
from ocppuzz.generation.payload_context import PayloadContext
from ocppuzz.collection.rules.rule_set import RuleSet
from ocppuzz.constants.format import Format
from ocppuzz.generation.value_config.integer import IntegerValueConfig
from ocppuzz.generation.value_config.number import NumberValueConfig
from ocppuzz.constants.iso_version import ISO_version_list
from ocppuzz.generation.value_config.string import StringValueConfig
from ocppuzz.constants.variable_default_value import get_default_measurand
from ocppuzz.collection.rules.condition_definitions import ConditionDefinitions, ConditionEnum
from ocppuzz.collection.rules.constraint_definitions import ConstraintDefinitions, ConstraintEnum
from ocppuzz.generation.constraints.length_constraint import MinLengthConstraint, MaxLengthConstraint
from ocppuzz.dto.constraint_collect_dto import Rule, Condition
from ocppuzz.generation.value_config.property import PropertyValueConfig
from ocppuzz.storage.entities.generate_rule_combination_entity import GenerateRuleCombinationEntity
from ocppuzz.storage.entities.generate_rule_combination_value_entity import GenerateRuleCombinationValueEntity
from ocppuzz.storage.entities.request_id_log_entity import RequestIdLogEntity
import json
from ocppuzz.exceptions.force_condition_exception import ForceConditionException
from ocppuzz.exceptions.insufficient_data_exception import InsufficientDataException
from ocppuzz.exceptions.uncreatable_value_exception import UncreatableValueException
from ocppuzz.exceptions.wait_for_another_property_used_exception import WaitForAnotherPropertyUsedException
from ocppuzz.generation.formats.rfc_2986 import RFC2986
from ocppuzz.generation.formats.rfc_5646 import RFC5646
from ocppuzz.generation.formats.der import DER
from ocppuzz.generation.formats.html import HTML
from ocppuzz.generation.formats.rfc_3339 import RFC3339
from ocppuzz.generation.make_properties_seed_result import MakePropertiesSeedResult
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization, hashes
from cryptography.x509 import Name, NameAttribute, CertificateBuilder, BasicConstraints
from cryptography.x509.oid import NameOID
import random
import string
import base64
import binascii
from datetime import datetime, timedelta

from ocppuzz.generation.formats.mac import MAC
from util.signature.signature import CITRINE_SIGNED_METHOD, CITRINE_ENCODING_METHOD, Signature


def chars_from_range(start, end):
    return [chr(i) for i in range(start, end + 1) if chr(i).isprintable()]

COMMON_UNICODE_PRINTABLES = (
    list(string.printable)
    + chars_from_range(0x00A0, 0x024F)  # Latin extended
    + chars_from_range(0xAC00, 0xD7A3)  # Hangul
    + chars_from_range(0x3040, 0x309F)  # Hiragana
    + chars_from_range(0x30A0, 0x30FF)  # Katakana
    + chars_from_range(0x4E00, 0x4E80)  # CJK
    + chars_from_range(0x1F600, 0x1F64F)  # Emojis
)
def rule_serializer(obj):
    if isinstance(obj, RuleSet):
        return list(obj)
    elif hasattr(obj, "__dict__"):
        return obj.__dict__
    return str(obj)

class PayloadGenerator(object):
    STAND_BY = "STAND_BY"
    EMPTY_VALUE = "EMPTY_VALUE"
    GEN_CNT = 1
    DEFAULT_MIN_LENGTH = 0
    DEFAULT_MAX_LENGTH = 12000
    DEFAULT_MIN_SIZE = 0
    DEFAULT_MAX_SIZE = 10
    MAX_SIZE_APPEND = 5
    INTEGER_MIN_SIZE = -sys.maxsize - 1
    INTEGER_MAX_SIZE = sys.maxsize

    def __init__(self, message_name:str,
                 rules:List[Rule],
                 generate_rule_combination_entity:GenerateRuleCombinationEntity,
                 fix_value_container:FixValueContainer,
                 parser:Parser,
                 test_controller_manager,
                 session
                 ):
        self.session = session
        self.message_name = message_name
        self.rules = rules
        self.generate_rule_combination_entity = generate_rule_combination_entity
        self.determine_generate_rule_combination_value = self.get_determine_generate_rule_combination_value()
        self.determine_rule = self.get_determine_rule(self.determine_generate_rule_combination_value)
        self.fix_value_container = fix_value_container
        self.test_controller_manager = test_controller_manager
        self.parser = parser
        self.signature_dict = {}
        self.used_token_set = set()
        self.determine_hit = False


        print("******************determine_rule***************** START")
        print(self.determine_rule)
        print("******************determine_rule***************** END")

    def get_determine_rule(self, determine_generate_rule_combination_value:GenerateRuleCombinationValueEntity):
        if determine_generate_rule_combination_value:
            return determine_generate_rule_combination_value.generate_rule_entity.to_dto()
        return None

    def get_determine_generate_rule_combination_value(self):
        return self.session.query(GenerateRuleCombinationValueEntity).filter(
            and_(
                GenerateRuleCombinationValueEntity.is_active == False,
                GenerateRuleCombinationValueEntity.generate_rule_combination_entity == self.generate_rule_combination_entity,
            )
        ).first()

    def is_determine_rule(self, rule):
        result = False
        if self.determine_generate_rule_combination_value:
            result = self.determine_generate_rule_combination_value.generate_rule_id == rule._generate_rule_entity.id
        return result


    def _previous_transaction_event(self):
        fixed = self.fix_value_container
        return self.context.previous_transaction_event(
            fixed.get_value("transactionInfo", "transactionId") if fixed else None,
            fixed.get_value("evse", "id") if fixed else None,
        )

    def _transaction_inputs(self):
        fields = self.context.take_transaction_overrides()
        trigger = self.rules["properties"].get("triggerReason")
        # F02.FR.21. Resolve the trigger before applying dependent rules.
        if trigger and self.context.pending_remote_start_id() is not None and not self.has_determine_value(trigger):
            fields.setdefault("triggerReason", "RemoteStart")
        return fields

    def create(self, context: PayloadContext = None):
        self.determine_hit = False
        self.context = context if context is not None else PayloadContext()
        transaction = self.message_name == "TransactionEventRequest"
        fixed = self._transaction_inputs() if transaction else {}
        seed = self.make_seed(self.message_name, self.rules, force_property_set=fixed)
        if transaction:
            # A rule may also have requested an override while building the payload.
            seed.update(self.context.take_transaction_overrides())
            self.context.update_transaction_fields(seed)
        if self.determine_rule and not self.determine_hit:
            raise UncreatableValueException(
                f"determine rule was not affected {self.determine_generate_rule_combination_value.generate_rule_id}"
            )
        return self.clean_json(seed)

    def print_generate_rule_entity_ids(self, data):
        if isinstance(data, dict):
            for key, value in data.items():
                if key == "rules":
                    for rule in value:
                        if hasattr(rule, "_generate_rule_entity") and hasattr(rule._generate_rule_entity, "id"):
                            print(rule._generate_rule_entity.id)
                        else:
                            print("No _generate_rule_entity or id in rule:", rule)
                else:
                    self.print_generate_rule_entity_ids(value)
        elif isinstance(data, list):
            for item in data:
                self.print_generate_rule_entity_ids(item)

    def print_any_rule_info(self, data):
        if isinstance(data, dict):
            for key, value in data.items():
                if key == "rules":
                    print("rules type:", type(value))
                    for rule in value:
                        print("rule type:", type(rule), "rule repr:", repr(rule))
                else:
                    self.print_any_rule_info(value)
        elif isinstance(data, list):
            for item in data:
                self.print_any_rule_info(item)

    @staticmethod
    def clean_json( result):
        result = json.dumps(result, ensure_ascii=False, default=rule_serializer)
        result = re.sub(r'[\x00-\x1F\x7F]', '', result)
        cleaned_json = json.loads(result)
        cleaned_json = json.dumps(cleaned_json, ensure_ascii=False)
        return cleaned_json

    def get_combination_value_entity(self, rule):
        rule_set = RuleSet()
        return next(
            (
                grcve for grcve in self.generate_rule_combination_entity.generate_rule_combination_value_entity_list
                if grcve.generate_rule_entity.object_name ==  rule._generate_rule_entity.object_name and
                   grcve.generate_rule_entity.field_name == rule._generate_rule_entity.field_name and
                   rule_set.get_equivalent_rule(rule = grcve.generate_rule_entity.to_dto()) == rule_set.get_equivalent_rule(rule = rule._generate_rule_entity.to_dto())
            ),
            None
        )
    def generate_random_x509_pem_cert(self, length):
        class Mode(Enum):
            Normal = 1
            BIG = 2
        mode = Mode.Normal

        if length > 5500:
            mode = Mode.BIG

        key_size = 2048 if mode == Mode.Normal else 8192

        def random_string(length=10):
            return ''.join(random.choices(string.ascii_letters, k=length))
        country = random_string(2)
        state = random_string(8 if mode == Mode.Normal else 1000)
        city = random_string(6 if mode == Mode.Normal else 1000)
        organization = random_string(12 if mode == Mode.Normal else 1000)
        common_name = f"{random_string(6 if mode == Mode.Normal else 60)}.com"

        days_valid = 365

        private_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=key_size
        )

        public_key = private_key.public_key()

        subject = issuer = Name([
            NameAttribute(NameOID.COUNTRY_NAME, country),
            NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, state),
            NameAttribute(NameOID.LOCALITY_NAME, city),
            NameAttribute(NameOID.ORGANIZATION_NAME, organization),
            NameAttribute(NameOID.COMMON_NAME, common_name),
        ])

        cert = CertificateBuilder() \
            .subject_name(subject) \
            .issuer_name(issuer) \
            .public_key(public_key) \
            .serial_number(1001) \
            .not_valid_before(datetime.now()) \
            .not_valid_after(datetime.now() + timedelta(days=days_valid)) \
            .add_extension(BasicConstraints(ca=True, path_length=None), critical=True) \
            .sign(private_key, hashes.SHA256())

        private_pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption()
        ).decode()

        cert_pem = cert.public_bytes(
            encoding=serialization.Encoding.PEM
        ).decode()
        return cert_pem

    def generate_random_url(self, length: int):
        # Keep host labels short even for long URLs.
        prefixes = [p for p in ("https://example.org/", "http://example.org/", "ftp://example.org/", "file:///")
                    if len(p) <= length]
        if not prefixes:
            raise UncreatableValueException("No URL fits the character limit")
        prefix = random.choice(prefixes)
        return prefix + "".join(random.choices(string.ascii_lowercase + string.digits, k=length - len(prefix)))

    def generate_random_string_value(self, config:StringValueConfig):
        if config.is_random_empty_value_status() == True:
            return PayloadGenerator.EMPTY_VALUE

        if config.remove:
            if config.required or config.is_determine_property:
                raise UncreatableValueException("String is both required and forbidden")
            return PayloadGenerator.EMPTY_VALUE
        if not config.is_determine_property:
            if config.signature:
                if config.base64_encoding:
                    return config.signature.get_public_key()
                else:
                    return config.signature.get_public_key(base64_encode=False)

        equal_value = config.get_equal_value()
        if equal_value is not None:
            return equal_value
        if config.is_enum_string():
            return config.get_random_enum_value()

        length = config.get_generate_value_random_length()
        if config.base64_encoding and not config.format_constraint:
            return base64.b64encode(random.randbytes(3 * (length // 4))).decode("ascii")
        result = None
        prefix = None
        if config.not_allowed_characters:
            config.population_constraint.set(
                value= self.generate_limit_charset_random_string(config.not_allowed_characters,config.population_constraint.value),
                level=9999
            )

        if config.allow_prefix_set:
            prefix = random.choice(sorted(config.allow_prefix_set))
            length -= len(prefix)
        length -= sum(map(len, config.required_characters))
        if length < 0:
            raise UncreatableValueException("Required characters exceed the available length")
        if config.format_constraint:
            match config.format_constraint.value:
                case Format.URL:
                    result = self.generate_random_url(length)
                case Format.PEM:
                    result = self.generate_random_x509_pem_cert(length * 0.8)
                case Format.NUMBER:
                    number_string = "".join(random.choices(string.digits, k=length))
                    if number_string:
                        return int(number_string)
                    return 0
                case Format.DATE_TIME:
                    places = config.max_decimal_places if config.max_decimal_places is not None else 3
                    result = RFC3339.random_generate(places)
                case Format.RFC5646:
                    result = RFC5646.generate_random_language_tag_value(
                        min_length=config.min_length_constraint.length if config.min_length_constraint else 0,
                        max_length=config.max_length_constraint.length if config.max_length_constraint else self.DEFAULT_MAX_LENGTH,
                    )
                case Format.RFC2986:
                    if config.exclude_pem:
                        raise UncreatableValueException("The CSR generator requires PEM encoding")
                    result = RFC2986.generate_random_value(length)
                case Format.HTML:
                    result = HTML.generate_fixed_length_html(length)
                case Format.DER:
                    if not config.base64_encoding:
                        raise UncreatableValueException("Binary DER requires a text encoding for JSON")
                    result = DER.generate_ocsp_response()
                case Format.MAC:
                    result = MAC.generate_random_value()
                    if config.min_length_constraint and config.min_length_constraint.length > len(result):
                        result = "".join(random.choices(config.population_constraint.value, k=(length)))
                case Format.NOTHING:
                    result = "".join(random.choices(config.population_constraint.value, k=(length)))
                case _:
                    print(f"unknown format in generate_random_value {config.format_constraint.value}")
        else:
            result = "".join(random.choices(config.population_constraint.value, k=(length)))



        if config.required_characters:
            for character in config.required_characters:
                result = self.insert_at_random_position(result, character)


        if prefix:
            result = prefix + result
        if config.base64_encoding:
            data = result.encode("utf-8") if isinstance(result, str) else result
            result = base64.b64encode(data).decode("ascii")
        return result

    def create_simple_value_with_except_type(self, except_type_list:List[str] = None):
        list = ["string", "number", "integer", "null", "boolean", "array", "object"]
        if except_type_list:
            for except_type in except_type_list:
                if except_type in list:
                    list.remove(except_type)
        type = random.choice(list)
        match type:
            case "string":
                return "".join(random.choices(string.printable, k=5))
            case "number":
                return random.uniform(PayloadGenerator.INTEGER_MIN_SIZE, PayloadGenerator.INTEGER_MAX_SIZE)
            case "integer":
                return random.randint(PayloadGenerator.INTEGER_MIN_SIZE, PayloadGenerator.INTEGER_MAX_SIZE)
            case "boolean":
                return random.choice([True, False])
            case "array":
                return [self.create_simple_value_with_except_type(["array"])]
            case "object":
                return {
                    "key": self.create_simple_value_with_except_type(["object"])
                }
            case "null":
                return None

    def generate_integer_value(self, property_value_generate_config:PropertyValueConfig):
        config = IntegerValueConfig()
        config.required = property_value_generate_config.is_array_item
        for rule in property_value_generate_config.property_value["rules"]:
            is_active: bool = self.is_active_rule(rule, property_value_generate_config)
            if is_active == False:
                config.is_determine_property = True

            if rule.conditions is not None:
                if self.check_condition_hit(rule, is_active, property_value_generate_config) == False:
                    continue
            constraint_enum = ConstraintDefinitions.get_constraint_enum(rule.constraint)
            match constraint_enum:
                case ConstraintEnum.TYPE_EQUAL:
                    if rule.constraint.values[0] == "integer":
                        if is_active == False:
                            return self.create_simple_value_with_except_type(["integer"])
                case ConstraintEnum.WAS_PROVIDED_IN:
                    if is_active:
                        provided_in_id = self.context.get_provided_in_id(rule.constraint.values)
                        if provided_in_id is None:
                            config.stand_by_raise_exception = InsufficientDataException(
                                f"No request ID from {rule.constraint.values}"
                            )
                        else:
                            config.restrict_values([provided_in_id])
                            if property_value_generate_config.property_key == "remoteStartId":
                                config.required = True
                    else:
                        request_id_log_entity = self.session.query(RequestIdLogEntity) \
                            .order_by(RequestIdLogEntity.id.desc()) \
                            .first()
                        start_id = request_id_log_entity.id if request_id_log_entity else 0
                        config.min_size_constraint.set(start_id + 1000000)
                        config.max_size_constraint.set(start_id + 1000200)
                case ConstraintEnum.REQUIRED_EQUAL_TRUE:
                    if is_active == False:
                        return PayloadGenerator.EMPTY_VALUE
                    else:
                        config.required = True
                case ConstraintEnum.VALUE_GE | ConstraintEnum.VALUE_GT:
                    minimum = int(rule.constraint.values[0]) + (constraint_enum == ConstraintEnum.VALUE_GT)
                    if is_active:
                        config.min_size_constraint.set(minimum)
                    else:
                        config.max_size_constraint.set(minimum - 1)
                case ConstraintEnum.NOT_LEADING_ZEROS:
                    if is_active == False:
                        raise UncreatableValueException("reverse [not leading zero] value is uncreatable value")
                case ConstraintEnum.BIT_EQUAL:
                    limit = 1 << (int(rule.constraint.values[0]) - 1)
                    config.restrict_range(-limit, limit - 1, is_active)
                case ConstraintEnum.PREFIX_NOT_EQUAL:
                    value = rule.constraint.values[0]
                    if value == "+":
                        if is_active == False:
                            raise UncreatableValueException("prefix [+] integer value is uncreatable value")
                case ConstraintEnum.VALUE_BETWEEN:
                    low, high = map(int, rule.constraint.values)
                    config.restrict_range(low, high, is_active)
                case ConstraintEnum.REMOVE_FIELD_EQUAL_TRUE:
                    if is_active:
                        config.remove = True
                    else:
                        config.required = True
                case ConstraintEnum.ENUM | ConstraintEnum.VALUE_EQUAL | ConstraintEnum.VALUE_NOT_EQUAL:
                    if is_active != (constraint_enum == ConstraintEnum.VALUE_NOT_EQUAL):
                        config.restrict_values(rule.constraint.values)
                    else:
                        for value in rule.constraint.values:
                            config.excluded_ranges.append((int(value), int(value)))
                case ConstraintEnum.MAXIMUM_EQUAL:
                    value = int(rule.constraint.values[0])
                    if is_active:
                        config.max_size_constraint.set(value)
                    else:
                        config.min_size_constraint.set(value + 1)
                case ConstraintEnum.ONCE_PER_TRANSACTION_EQUAL_TRUE:
                    match property_value_generate_config.property_key:
                        case "reservationId":
                            if is_active == True:
                                if self.context:
                                    if not self.context.is_first_transaction_event_with_reservation_id():
                                        config.remove = True
                            else:
                                if not self.context:
                                    raise UncreatableValueException("[ONCE_PER_TRANSACTION_EQUAL_TRUE] not self.context")

                                if self.context.is_first_transaction_event_with_reservation_id():
                                    raise UncreatableValueException("[ONCE_PER_TRANSACTION_EQUAL_TRUE] not have a reservation_id")
                                else:
                                    config.required = True
                case _:
                    if is_active == False:
                        raise UncreatableValueException("unknown constraint in generate_integer_value")

        if property_value_generate_config.property_key == "seqNo" and not config.is_determine_property:
            if self.message_name == "TransactionEventRequest":
                sequence = self._previous_transaction_event().get("seqNo", -1) + 1
            else:
                sequence = self.context.next_report_sequence(self.message_name)
            if sequence is not None:
                config.restrict_values([sequence])
        if self.context.required_reservation_id_constraint and property_value_generate_config.property_key == "reservationId":
            config.required = True
        if config.stand_by_raise_exception:
            if not config.required:
                return PayloadGenerator.EMPTY_VALUE
            raise config.stand_by_raise_exception

        if config.remove and config.required:
            raise UncreatableValueException("Integer is both required and forbidden")
        if config.remove or config.is_random_empty_value_status():
            return PayloadGenerator.EMPTY_VALUE
        return config.choose()

    def generate_random_decimal(self, config: NumberValueConfig):
        if config.min_decimal_places > config.max_decimal_places:
            raise UncreatableValueException("Conflicting decimal precision limits")
        # Keep enough significant digits for the fraction to survive JSON float serialization.
        places = config.min_decimal_places or config.max_decimal_places
        if places == 0:
            return random.randint(-10**12, 10**12)
        coefficient = random.randint(-10**13, 10**13) * 10 + random.randint(1, 9)
        return coefficient / (10 ** places)

    def generate_boolean_value(self, property_value_generate_config: PropertyValueConfig):
        required = property_value_generate_config.is_array_item
        allowed = {True, False}
        for rule in property_value_generate_config.property_value["rules"]:
            active = self.is_active_rule(rule, property_value_generate_config)
            if rule.conditions and not self.check_condition_hit(rule, active, property_value_generate_config):
                continue
            kind = ConstraintDefinitions.get_constraint_enum(rule.constraint)
            if kind == ConstraintEnum.TYPE_EQUAL and not active:
                return self.create_simple_value_with_except_type(["boolean"])
            if kind == ConstraintEnum.REQUIRED_EQUAL_TRUE:
                if not active:
                    return PayloadGenerator.EMPTY_VALUE
                required = True
            elif kind in (ConstraintEnum.VALUE_EQUAL, ConstraintEnum.VALUE_NOT_EQUAL,
                          ConstraintEnum.ENUM, ConstraintEnum.VALUE_IN_FALSE_AND_TRUE):
                values = {str(v).lower() == "true" for v in rule.constraint.values}
                if active != (kind == ConstraintEnum.VALUE_NOT_EQUAL):
                    allowed.intersection_update(values)
                else:
                    allowed.difference_update(values)
                if not active:
                    required = True
            elif not active:
                raise UncreatableValueException("Unknown boolean constraint")
        if not allowed:
            raise UncreatableValueException("No boolean satisfies the combined constraints")
        if not required and random.choice([True, False]):
            return PayloadGenerator.EMPTY_VALUE
        return random.choice(sorted(allowed))

    def generate_number_value(self, property_value_generate_config:PropertyValueConfig):
        config = NumberValueConfig()
        config.required = property_value_generate_config.is_array_item
        if property_value_generate_config.property_value["rules"]:
            for rule in property_value_generate_config.property_value["rules"]:
                is_active: bool = self.is_active_rule(rule, property_value_generate_config)
                if not is_active:
                    config.is_determine_property = True
                if rule.conditions is not None:
                    if not self.check_condition_hit(rule, is_active, property_value_generate_config):
                        continue
                constraint_enum = ConstraintDefinitions.get_constraint_enum(rule.constraint)
                match constraint_enum:
                    case ConstraintEnum.DECIMAL_PLACES_MAX:
                        max_decimal_places = int(rule.constraint.values[0])
                        if is_active:
                            config.max_decimal_places = min(config.max_decimal_places, max_decimal_places)
                        else:
                            config.min_decimal_places = max_decimal_places + 1
                    case ConstraintEnum.TYPE_EQUAL:
                        value = rule.constraint.values[0]
                        match value:
                            case "number":
                                if is_active == False:
                                    return self.create_simple_value_with_except_type(["number", "integer"])
                            case _:
                                print(f"unknown TYPE_EQUAL value in generate_number_value {value}")
                                continue
                    case ConstraintEnum.REQUIRED_EQUAL_TRUE:
                        if is_active:
                            config.required = True
                        else:
                            return PayloadGenerator.EMPTY_VALUE
                    case _:
                        if is_active == False:
                            raise UncreatableValueException("unknown constraint in generate_number_value")
        if config.is_random_empty_value_status():
            return PayloadGenerator.EMPTY_VALUE
        return self.generate_random_decimal(config)

    def is_variable_name(self, name):
        for variable in self.parser.referenced_components_and_variables_parser.variable_list:
            if name == variable.get_variable_name():
                return True

    def check_condition_hit(self, rule, is_active, property_value_generate_config:PropertyValueConfig)-> bool:
        result = True
        force_condition_list = []
        for condition in rule.conditions:
            target_value = ""
            target_type = None
            name = None
            if condition.target:
                condition_target_arr = condition.target.split(".")
                target_type = condition_target_arr[0]
                name = condition_target_arr[-1]
                match target_type:
                    case "fixValueContainer":
                        target_value = self.fix_value_container.get_value(parent_key= condition_target_arr[1], field_name = condition_target_arr[2])
                    case "variable":
                        component_name = condition_target_arr[-2]
                        variable_name = condition_target_arr[-1]
                        target_value = self.context.get_variable_value(component_name, variable_name)
                    case "context":
                        target_value = None
                        match name:
                            case "eventType":
                                target_value = self.context.event_type
                            case "triggerReason":
                                target_value = self.context.get_trigger_reason(condition.values)
                            case "hasSentPublicKeyBefore":
                                target_value = self.context.has_sent_public_key_before()
                            case "triggeredBy":
                                if "TriggerMessageRequest" in condition.values:
                                    if self.context.is_trigger_by_trigger_message_request():
                                        target_value = "TriggerMessageRequest"
                            case "stoppedBy":
                                 target_value = self.context.get_stopped_by_message()
                            case "firmwareUpdateOngoing":
                                if self.context.firmware_update_ongoing():
                                    target_value = "true"
                                else:
                                    target_value = "false"
                            case "isFirstTransaction":
                                if self.context.is_first_transaction():
                                    target_value = "true"
                                else:
                                    target_value = "false"
                            case "isFirstTransactionEventAfterAuthorization":
                                if self.context.is_first_transaction_event_after_authorization():
                                    target_value = "true"
                                else:
                                    target_value = "false"
                    case _:
                        if name == "eventType" and self.message_name == "TransactionEventResponse":
                            target_value = self.context.last_transaction_event_type()
                            target_type = "context"
                        else:
                            target_value = property_value_generate_config.result.get(name)
                            if self.is_not_in_parent_field(name, property_value_generate_config):
                                if not is_active:
                                    raise UncreatableValueException(f"condition field {name} is not in parent object")
                                result = False
                                continue
                            if name not in property_value_generate_config.used_property_key_set:
                                raise WaitForAnotherPropertyUsedException(f"{name} need to used")

            match ConditionDefinitions.get_condition_enum(condition):
                case ConditionEnum.CERTIFICATE_TYPE_PROVIDED_IN_SIGN_REQUEST:
                    provided_in_sign_request = self.context.certificate_type_provided_in_sign_request()
                    if (condition.values[0] == "true" and not provided_in_sign_request) or (condition.values[0] == "false" and provided_in_sign_request):
                        result = False
                        if not is_active:
                            raise UncreatableValueException(f"[CERTIFICATE_TYPE_PROVIDED_IN_SIGN_REQUEST] can't force")

                case ConditionEnum.STOPPED_BY_REQUEST_STOP_TRANSACTION_REQUEST:
                    if not self.context.is_stopped_by_request_stop_transaction_request():
                        result = False
                        if not is_active:
                            raise UncreatableValueException(f"[STOPPED_BY_REQUEST_STOP_TRANSACTION_REQUEST] can't force")
                case ConditionEnum.IS_FIRST_TRANSACTION_EVENT_AFTER_AUTHORIZATION_EQUAL_FALSE:
                    if not self.context:
                        result = False
                    if self.context.is_first_transaction_event_after_authorization():
                        if not is_active:
                            raise UncreatableValueException("can't force IS_FIRST_TRANSACTION_EVENT_AFTER_AUTHORIZATION_EQUAL_FALSE")
                        result = False
                case ConditionEnum.IS_FIRST_TRANSACTION_EVENT_AFTER_EV_CONNECTION_EQUAL_FALSE:
                    # This condition refers to TransactionEvent.evse, never to a required evseId.
                    if self.message_name != "TransactionEventRequest":
                        if not is_active:
                            raise UncreatableValueException("EV connection condition outside TransactionEvent")
                        return False
                    trigger_reason = property_value_generate_config.result.get("triggerReason")
                    if self.context and self.context.is_first_transaction_event_after_ev_connection_equal_true(trigger_reason):
                        if not is_active:
                            if trigger_reason not in self.context.ev_connection_trigger_reason_list:
                                self.context.set_force_trigger_reason(random.choice(self.context.ev_connection_trigger_reason_list))
                        else:
                            result = False
                case ConditionEnum.EXIST_EQUAL_FALSE:
                    if target_value:
                        if not is_active:
                            if target_type == "fixValueContainer":
                                raise UncreatableValueException(f"[EXIST_EQUAL_FALSE] can't force value")
                        result = False
                case ConditionEnum.TRIGGERED_BY_TRIGGER_MESSAGE_REQUEST:
                    if not self.context.is_trigger_by_trigger_message_request():
                        result = False
                        if not is_active:

                            raise UncreatableValueException(f"can't force TRIGGERED_BY_TRIGGER_MESSAGE_REQUEST")
                case ConditionEnum.NOT_TRIGGERED_BY_TRIGGER_MESSAGE_REQUEST:
                    if self.context.is_trigger_by_trigger_message_request():
                        result = False
                        if not is_active:
                            raise UncreatableValueException(f"can't force NOT_TRIGGERED_BY_TRIGGER_MESSAGE_REQUEST")
                case ConditionEnum.VALUE_IN:
                    if target_value not in condition.values:
                        if not is_active:
                            if target_type == "variable":
                                raise UncreatableValueException(f"VALUE_IN: variable:{name} /value:{target_value}")
                            elif target_type == "context":
                                raise UncreatableValueException(f"VALUE_IN: context:{name} /value:{target_value}")
                            else:
                                force_condition_list.append(condition)
                        result = False
                case ConditionEnum.VALUE_EQUAL:
                    if target_value is None or str(condition.values[0]) != str(target_value):
                        if not is_active:
                            print(f"check_condition_hit is not active {condition.values[0]} {target_value}")
                            if target_type == "variable":
                                raise UncreatableValueException(f"VALUE_EQUAL: variable:{name} /value:{target_value} : {condition.values[0]}")
                            elif target_type == "context":
                                if name == "eventType":
                                    self.context.set_force_event_type(condition.values[0])
                                elif name == "triggerReason":
                                    self.context.set_force_trigger_reason(condition.values[0])
                                else:
                                    raise UncreatableValueException(f"VALUE_EQUAL: context:{name} /value:{target_value} : {condition.values[0]}")
                            else:
                                result = False
                                print("check_condition_hit is not active")
                                force_condition_list.append(condition)
                        else :
                            result = False
                case ConditionEnum.VALUE_NOT_EQUAL:
                    if str(condition.values[0]) == str(target_value):
                        if not is_active:
                            if target_type == "variable":
                                raise UncreatableValueException(f"VALUE_NOT_EQUAL: variable:{name} /value:{target_value}")
                            if name != "eventType" or not self.fix_value_container.get_value("TransactionEventRequest","eventType"):
                                force_condition_list.append(condition)
                        result = False
                case ConditionEnum.MESSAGE_TYPE_NOT_EQUAL:
                    if self.message_name == condition.values[0]:
                        if not is_active:
                            raise UncreatableValueException(f"MESSAGE_TYPE_NOT_EQUAL: Can't modify message to  {condition.values[0]}")
                        result = False
                case ConditionEnum.PROVIDED_EQUAL_FALSE:
                    if target_value is not None:
                        if not is_active:
                            if target_type == "variable":
                                raise UncreatableValueException(f"PROVIDED_EQUAL_FALSE: variable:{name} /value:{target_value}")
                            force_condition_list.append(condition)
                        result = False
                case ConditionEnum.MESSAGE_TYPE_EQUAL:
                    if self.message_name != condition.values[0]:
                        if not is_active:
                            raise UncreatableValueException(f"MESSAGE_TYPE_EQUAL: Can't modify message to  {condition.values[0]}")
                        result = False
                case _:
                    print("unknown condition match")
                    print(rule)
                    continue
        if force_condition_list:
            raise ForceConditionException(
                message="force condition list is not empty",
                force_condition_list = force_condition_list
            )
        return result

    def is_not_in_parent_field(self, field_name, property_value_generate_config):
        return field_name not in property_value_generate_config.parent_value and field_name not in property_value_generate_config.used_property_key_set

    def expand_charset(self, charset):
        result = []
        for item in charset:
            if item == 'a-z':
                result.extend(string.ascii_lowercase)
            elif item == 'A-Z':
                result.extend(string.ascii_uppercase)
            elif item == '0-9':
                result.extend(string.digits)
            else:
                result.append(item)
        return result

    def generate_limit_charset_random_string(self, charset, all_chars=None):
        expanded_chars = self.expand_charset(charset)

        if all_chars is not None:
            expanded_chars = [c for c in all_chars if c not in expanded_chars]
        return expanded_chars

    def generate_string_value(self, property_value_generate_config:PropertyValueConfig):
        config = StringValueConfig(COMMON_UNICODE_PRINTABLES)
        config.required = property_value_generate_config.is_array_item

        if property_value_generate_config.property_key == "measurand":
            if property_value_generate_config.force_measurand:
                config.equal_value = property_value_generate_config.force_measurand
                config.required = True
            if property_value_generate_config.force_not_in_measurand_set:
                config.except_string_list.extend(property_value_generate_config.force_not_in_measurand_set)
                config.required = True

        for rule in property_value_generate_config.property_value["rules"]:
            is_active:bool = self.is_active_rule(rule, property_value_generate_config)
            if not is_active:
                config.is_determine_property = True
            if rule.conditions is not None:
                if self.check_condition_hit(rule, is_active, property_value_generate_config) == False:
                    continue


            match ConstraintDefinitions.get_constraint_enum(rule.constraint):
                case ConstraintEnum.MAX_LENGTH | ConstraintEnum.MAXIMUM_EQUAL:
                    value = None
                    try:
                        value = int(rule.constraint.values[0])
                    except ValueError:
                        value_split_list = rule.constraint.values[0].split(".")
                        if value_split_list[0] == "variable":
                            value = self.context.get_variable_value(value_split_list[-2], value_split_list[-1])
                            if value is None:
                                if not is_active:
                                    raise UncreatableValueException(f"ConstraintEnum.MAX_LENGTH: variable:{value_split_list[-1]}")
                            else:
                                value = int(value)
                        if value is None:
                            continue
                    except Exception as e:
                        print("e1")

                    if is_active:
                        config.max_length_constraint = MaxLengthConstraint.update(
                            config.max_length_constraint, value, False
                        )
                    else:
                        config.min_length_constraint = MinLengthConstraint.update(
                            config.min_length_constraint, value + 1, False
                        )
                case ConstraintEnum.VALUE_GE if rule.constraint.attribute == "minLength":
                    minimum = int(rule.constraint.values[0])
                    if is_active:
                        config.min_length_constraint = MinLengthConstraint.update(
                            config.min_length_constraint, minimum, False
                        )
                    elif minimum > 0:
                        config.max_length_constraint = MaxLengthConstraint.update(
                            config.max_length_constraint, minimum - 1, False
                        )
                    else:
                        raise UncreatableValueException("String length cannot be negative")
                case ConstraintEnum.BYTES_FIX:
                    byte_lengths = set(map(int, rule.constraint.values))
                    if not is_active:
                        config.excluded_byte_lengths.update(byte_lengths)
                    elif config.allowed_byte_lengths is None:
                        config.allowed_byte_lengths = byte_lengths
                    else:
                        config.allowed_byte_lengths.intersection_update(byte_lengths)

                case ConstraintEnum.ENUM:
                    if is_active:
                        config.restrict_enum(rule.constraint.values)
                    else:
                        config.except_string_list.extend(rule.constraint.values)
                case ConstraintEnum.TYPE_EQUAL:
                    type = rule.constraint.values[0]
                    if not is_active:
                        config.active_enum = False
                    match type:
                        case "string":
                            if is_active == False:
                                return self.create_simple_value_with_except_type(["string"])
                        case _:
                            print("unknown type match in generate_string_value type equal")
                            print(rule)
                            continue
                case ConstraintEnum.REQUIRED_EQUAL_TRUE:
                    if not is_active:
                        return PayloadGenerator.EMPTY_VALUE
                    else:
                        config.required = True
                case ConstraintEnum.FORMAT_EQUAL_HEX:
                    # A format violation changes the character set but keeps the encoded length.
                    config.characters_per_byte = 2
                    config.restrict_characters(string.hexdigits, is_active)
                case ConstraintEnum.JAVA_TYPE_EQUAL:
                    if is_active == False:
                        config.set_format_constraint(Format.NUMBER, True)
                        if rule.constraint.values[0].endswith("EnumType") or rule.constraint.values[0].endswith("Enum"):
                            config.active_enum = False
                case ConstraintEnum.FORMAT_EQUAL:
                    format_value = rule.constraint.values[0].lower().replace(" ", "")
                    match format_value:
                        case "url" | "uri":
                            if is_active != False:
                                config.set_format_constraint(Format.URL)
                                config.min_length_constraint = MinLengthConstraint.update(
                                    config.min_length_constraint, len("file:///"), False
                                )
                        case "rfc3339" | "date-time":
                            if is_active:
                                config.set_format_constraint(Format.DATE_TIME)
                        case "rfc5646":
                            if is_active != False:
                                config.set_format_constraint(Format.RFC5646)
                        case "html":
                            if is_active != False:
                                config.set_format_constraint(Format.HTML)
                                config.min_length_constraint = MinLengthConstraint.update(
                                    constraint=config.min_length_constraint,
                                    length=HTML.MIN_LENGTH_LIMIT,
                                    force=False
                                )
                        case "mac":
                            if is_active != False:
                                config.set_format_constraint(Format.MAC)
                        case "ascii":
                            config.restrict_characters(string.digits + string.ascii_letters + string.punctuation + " ", is_active)
                        case "rfc2986":
                            if is_active:
                                config.set_format_constraint(Format.RFC2986)
                        case "der":
                            if is_active:
                                config.set_format_constraint(Format.DER)
                        case _:
                            if is_active == False:
                                raise UncreatableValueException(f"unknown format equal. need to define {format_value}")
                case ConstraintEnum.VALUE_EQUAL_EMPTY_STRING:
                    if is_active:
                        config.empty_string = True
                    else :
                        config.except_string_list.append(rule.constraint.values[0])
                case ConstraintEnum.ENCODING_EQUAL:
                    for value in rule.constraint.values:
                        match value.lower():
                            case "pem":
                                if is_active:
                                    config.set_format_constraint(Format.PEM)
                                else:
                                    config.exclude_pem = True
                            case "base64":
                                if is_active:
                                    config.base64_encoding = True
                                else:
                                    config.exclude_base64 = True
                case ConstraintEnum.PREFIX_NOT_EQUAL:
                    for value in rule.constraint.values:
                        if is_active:
                            config.not_allow_prefix_set.add(value)
                        else:
                            config.allow_prefix_set.add(value)
                case ConstraintEnum.NOT_LEADING_ZEROS:
                    if is_active:
                        config.not_allow_prefix_set.add("0")
                        config.min_length_constraint = MinLengthConstraint.update(
                            config.min_length_constraint, 1, False
                        )
                    else:
                        config.allow_prefix_set.add("0")
                case ConstraintEnum.VALUE_EQUAL:
                    if is_active:
                        config.require_value(rule.constraint.values[0])
                    else :
                        config.except_string_list.append(rule.constraint.values[0])
                case ConstraintEnum.VALUE_NOT_EQUAL:
                    if is_active:
                        config.except_string_list.append(rule.constraint.values[0])
                    else:
                        config.require_value(rule.constraint.values[0])
                case ConstraintEnum.SPEC_IN_ISO15118:
                    if is_active:
                        config.enum_list = ISO_version_list
                    else:
                        for value in ISO_version_list:
                            config.except_string_list.append(value)
                case ConstraintEnum.DECIMAL_PLACES_MAX:
                    places = int(rule.constraint.values[0])
                    if is_active:
                        if config.max_decimal_places is None or places < config.max_decimal_places:
                            config.max_decimal_places = places
                    else:
                        config.max_decimal_places = places + random.randint(1, 20)
                case ConstraintEnum.VALUE_FROM_MEASUREMENTS_APPENDICES:
                    values = self.parser.standardized_units_of_measure_parser.get_name_list()
                    if is_active:
                        config.restrict_enum(values)
                    else:
                        config.except_string_list.extend(values)
                case ConstraintEnum.CHARACTER_SET_IN:
                    config.restrict_characters(self.expand_charset(rule.constraint.values), is_active)
                case ConstraintEnum.REPRESENTATION_EQUAL:
                    value = rule.constraint.values[0].lower()
                    match value:
                        case "camel case":
                            if is_active == True:
                                config.not_allowed_characters.append("-")
                                config.not_allowed_characters.append("_")
                            else:
                                config.required_characters.append("-")
                                config.required_characters.append("_")
                        case _:
                            print("unknown constraint representation value in generate_string_value function:")
                            print(rule)
                            continue
                case ConstraintEnum.VALUE_FROM_STANDARDIZED_COMPONENT_NAMES:
                    values = self.parser.standardized_components_parser.get_name_list()
                    if is_active:
                        config.restrict_enum(values)
                    else:
                        config.except_string_list.extend(values)
                case ConstraintEnum.VALUE_FROM_STANDARDIZED_VARIABLE_NAMES:
                    values = self.parser.standardized_variables_parser.get_name_list()
                    if is_active:
                        config.restrict_enum(values)
                    else:
                        config.except_string_list.extend(values)
                case ConstraintEnum.REMOVE_FIELD_EQUAL_TRUE:
                    if is_active == True:
                        config.remove = True
                    else:
                        config.required = True
                case ConstraintEnum.VALUE_FROM_SECURITY_EVENTS_LIST:
                    values = self.parser.security_events_parser.get_name_list()
                    if is_active:
                        config.restrict_enum(values)
                    else:
                        config.except_string_list.extend(values)
                case ConstraintEnum.SENDING_DEPENDS_ON_EQUAL:
                    value_split_list = rule.constraint.values[0].split(".")
                    if value_split_list[0] == "variable":
                        value = self.context.get_variable_value(value_split_list[-2], value_split_list[-1])
                        if value:
                            match value:
                                case "Never":
                                    if is_active:
                                        config.empty_string = True
                                    else:
                                        config.required = True
                                case "OncePerTransaction":
                                    sent_public_key = self.context.sent_public_key()
                                    if is_active:
                                        if sent_public_key:
                                            config.empty_string = True
                                    else:
                                        if sent_public_key:
                                            config.required = True
                                case "EveryMeterValue":
                                    if is_active:
                                        config.required = True
                                    else:
                                        return ""
                        elif not is_active:
                            raise UncreatableValueException(f"ConstraintEnum.SENDING_DEPENDS_ON_EQUAL {rule.constraint.values[0]} is empty")
                case ConstraintEnum.CAN_VERIFICATION_EQUAL:
                    if not "signedMeterData" in property_value_generate_config.result:
                        if "signedMeterData" in property_value_generate_config.used_property_key_set:
                            continue
                        raise ForceConditionException(
                            message="force condition list is not empty",
                            force_condition_list=[
                                Condition(
                                    target="field.signedMeterData",
                                    attribute="notEmpty",
                                    operator="equal",
                                    values=["true"]
                                )
                            ]
                        )
                    signed_meter_data = property_value_generate_config.result["signedMeterData"]
                    if signed_meter_data and not isinstance(signed_meter_data, list) and not isinstance(signed_meter_data, dict):
                        signature = self.signature_dict.get(signed_meter_data)
                        if signature and isinstance(signature, Signature):
                            if is_active:
                                config.signature = signature
                            else:
                                config.except_string_list.append(signature.get_public_key())
                case ConstraintEnum.SIGNED_WITH_AND:
                    if not "signingMethod" in property_value_generate_config.result:
                        if "signingMethod" in property_value_generate_config.used_property_key_set:
                            continue
                        raise ForceConditionException(
                            message="force condition list is not empty",
                            force_condition_list=[
                                Condition(
                                    target="field.signingMethod",
                                    attribute="notEmpty",
                                    operator="equal",
                                    values=["true"]
                                )
                            ]
                        )
                    if not "encodingMethod" in property_value_generate_config.result:
                        if "encodingMethod" in property_value_generate_config.used_property_key_set:
                            continue
                        raise ForceConditionException(
                            message="force condition list is not empty",
                            force_condition_list=[
                                Condition(
                                    target="field.encodingMethod",
                                    attribute="notEmpty",
                                    operator="equal",
                                    values=["true"]
                                )
                            ]
                        )
                    signing_method = property_value_generate_config.result["signingMethod"]
                    encoding_method = property_value_generate_config.result["encodingMethod"]

                    if is_active:
                        if signing_method in CITRINE_SIGNED_METHOD and encoding_method in CITRINE_ENCODING_METHOD:
                            signature = Signature(signing_method=signing_method, encoding_method=encoding_method)
                            config.enum_list = [signature.get_signed_meter_data()]
                            self.signature_dict[signature.get_signed_meter_data()] = signature
                    else:
                        pass
                case _:
                    if is_active == False:
                        raise UncreatableValueException("unknown constraint in generate_string_value")

        if config.empty_string:
            config.require_value("")
        if config.exclude_base64 and (config.base64_encoding or config.empty_string):
            raise UncreatableValueException("Incompatible Base64 constraints")
        if config.allow_prefix_set:
            config.min_length_constraint = MinLengthConstraint.update(
                config.min_length_constraint, min(map(len, config.allow_prefix_set)), False
            )
        MAX_TRY_COUNT = 200
        while_cnt = 0
        generate_value_result = None
        if property_value_generate_config.property_key == "triggerReason" and self.context.ev_connection_trigger:
            return random.choice(self.context.ev_connection_trigger_reason_list)

        while while_cnt < MAX_TRY_COUNT:
            while_cnt += 1
            generate_value_result = self.generate_random_string_value(config)

            if generate_value_result == PayloadGenerator.EMPTY_VALUE:
                return generate_value_result
            if config.except_string_list and generate_value_result in config.except_string_list:
                continue
            if config.exclude_base64 and self.is_definitely_base64(generate_value_result):
                continue
            if config.base64_encoding and not self.is_definitely_base64(generate_value_result):
                raise UncreatableValueException("Fixed string is not valid Base64")
            if isinstance(generate_value_result, str) and not config.accepts(generate_value_result):
                if config.format_constraint or config.empty_string or config.signature:
                    raise UncreatableValueException("Formatted value conflicts with string constraints")
                continue
            break
        else:
            raise UncreatableValueException("No string satisfies the combined constraints")

        if generate_value_result != "" and property_value_generate_config.property_key == "idToken":
            type_value = property_value_generate_config.result.get("type")
            self.test_controller_manager.insert_id_token(generate_value_result, type_value)
        return generate_value_result

    def insert_at_random_position(self, original: str, to_insert: str) -> str:
        position = random.randint(0, len(original))
        return original[:position] + to_insert + original[position:]

    def is_active_rule(self, rule, property_value_generate_config:PropertyValueConfig):
        result = self.is_determine_rule(rule) == False
        if result == False:
            print(f"determine_rule affect {property_value_generate_config.property_key}")
            self.determine_hit = True
        return result

    def has_determine_value(self, data):
        if isinstance(data, (list, set, tuple)):
            for item in data:
                if self.has_determine_value(item):
                    return True
        elif isinstance(data, dict):
            for key, value in data.items():
                if key == "rules":
                    if isinstance(value, (set, list, tuple)):
                        for rule in value:
                            if self.is_determine_rule(rule):
                                return True
                    elif isinstance(value, dict):
                        for rule in value.values():
                            if self.is_determine_rule(rule):
                                return True
                    else:
                        if self.is_determine_rule(value):
                            return True
                if self.has_determine_value(value):
                    return True
        else:
            if hasattr(data, "__iter__") and not isinstance(data, (str, bytes)):
                for item in data:
                    if self.has_determine_value(item):
                        return True
        return False

    def is_definitely_base64(self, s: str) -> bool:
        try:
            # base64 decode (strict mode)
            decoded = base64.b64decode(s, validate=True)

            # re-encode and compare (with and without padding)
            re_encoded = base64.b64encode(decoded).decode()

            # remove padding for comparison if original string lacks it
            return s == re_encoded or s.rstrip('=') == re_encoded.rstrip('=')
        except (binascii.Error, ValueError):
            return False

    def generate_array_value(self, property_value_generate_config: PropertyValueConfig):
        prop = property_value_generate_config
        item = prop.property_value.get("item")
        if not item:
            raise UncreatableValueException("Missing array item schema")
        minimum, maximum = 0, None
        configured = prop.force_measurand
        excluded = prop.force_not_in_measurand_set
        for rule in prop.property_value["rules"]:
            active = self.is_active_rule(rule, prop)
            if rule.conditions and not self.check_condition_hit(rule, active, prop):
                continue
            kind = ConstraintDefinitions.get_constraint_enum(rule.constraint)
            if kind in (ConstraintEnum.MIN_ITEMS_EQUAL, ConstraintEnum.MAX_ITEMS_EQUAL):
                bound = rule.constraint.values[0]
                if str(bound).startswith("variable."):
                    bound = self.context.get_variable_value(*bound.split(".")[-2:])
                    if bound is None:
                        if active:
                            continue
                        raise UncreatableValueException(f"Missing array limit {rule.constraint.values[0]}")
                bound = int(bound)
                lower_bound = kind == ConstraintEnum.MIN_ITEMS_EQUAL
                if lower_bound == active:
                    minimum = max(minimum, bound if active else bound + 1)
                else:
                    upper = bound if active else bound - 1
                    maximum = upper if maximum is None else min(maximum, upper)
            elif kind == ConstraintEnum.CONTENT_CONFIGURED_BY:
                names = self.get_measurand_config_value_set(rule.constraint.values)
                if active:
                    configured = tuple(sorted(names))
                elif names:
                    excluded = names
                else:
                    raise UncreatableValueException("No configured measurands to exclude")
            elif not active:
                if kind == ConstraintEnum.TYPE_EQUAL:
                    return self.create_simple_value_with_except_type(["array"])
                if kind == ConstraintEnum.REQUIRED_EQUAL_TRUE:
                    return PayloadGenerator.EMPTY_VALUE
                raise UncreatableValueException("Unknown array constraint")

        # Each configured measurand needs a separate entry inside sampledValue.
        samples = configured if prop.property_key == "sampledValue" and isinstance(configured, tuple) else ()
        size = max(minimum, len(samples))
        if maximum is not None and size > maximum:
            raise UncreatableValueException(f"Conflicting array limits {size}..{maximum}")
        if size > 1000:
            raise UncreatableValueException("1000 over array is not Supported")

        result = []
        for index in range(size):
            measurand = samples[index % len(samples)] if samples else configured
            config = PropertyValueConfig(
                parent_key=prop.parent_key, property_key=prop.property_key, property_value=item,
                parent_value=prop.parent_value, result=prop.result, used_property_key_set=prop.used_property_key_set,
                force_measurand=measurand, force_not_in_measurand_set=excluded,
                is_array_item=True,
            )
            value = self.property_value_generate(config)
            if value == PayloadGenerator.EMPTY_VALUE:
                raise UncreatableValueException(f"No item can be generated for {prop.property_key}")
            result.append(value)
        return result

    def get_measurand_config_value_set(self, values):
        result = set()
        for name in values:
            if name.startswith("variable."):
                value = self.context.get_variable_value(*name.split(".")[-2:])
                if value is None:
                    value = get_default_measurand(name)
                if value:
                    result.update(part.strip() for part in value.split(",") if part.strip())
        return result

    def generate_object_value(self, property_value_generate_config:PropertyValueConfig):
        # Array cardinality already determined whether this item is needed.
        required = property_value_generate_config.is_array_item
        remove = False
        fixed_fields = {}
        for rule in property_value_generate_config.property_value["rules"]:
            is_active = self.is_active_rule(rule, property_value_generate_config)
            if rule.conditions is not None:
                if self.check_condition_hit(rule, is_active, property_value_generate_config) == False:
                    continue

            constraint_enum = ConstraintDefinitions.get_constraint_enum(rule.constraint)
            match constraint_enum:
                case ConstraintEnum.JAVA_TYPE_EQUAL:
                    if is_active == False:
                        return self.create_simple_value_with_except_type(["object"])
                case ConstraintEnum.TYPE_EQUAL:
                    if is_active == False:
                        return self.create_simple_value_with_except_type(["object"])
                case ConstraintEnum.REQUIRED_EQUAL_TRUE | ConstraintEnum.IMPLEMENTED_EQUAL_TRUE:
                    if is_active == False:
                        return PayloadGenerator.EMPTY_VALUE
                    else:
                        required = True
                case ConstraintEnum.REMOVE_FIELD_EQUAL_TRUE:
                    if is_active == True:
                        remove = True
                    else:
                        required = True
                case ConstraintEnum.CHARGING_PROFILE_PURPOSE_EQUAL:
                    value = rule.constraint.values[0]
                    purpose = property_value_generate_config.property_value["properties"]["chargingProfilePurpose"]
                    choices = [p for p in purpose["info"].enum if (p == value) == is_active]
                    if not choices or self.has_determine_value(purpose):
                        raise UncreatableValueException("No compatible charging profile purpose")
                    fixed_fields["chargingProfilePurpose"] = random.choice(choices)
                case ConstraintEnum.ONCE_PER_TRANSACTION_EQUAL_TRUE:
                    if property_value_generate_config.property_key == "idToken":
                        if is_active:
                            remove |= self.context.token_sent_since_authorization()
                        else:
                            started_id_token = self.context.get_started_id_token()
                            if not started_id_token:
                                raise UncreatableValueException(f"ONCE_PER_TRANSACTION_EQUAL_TRUE not exist start idtoken")
                            self.context.set_force_event_type("Updated")
                            return started_id_token

                    else:
                        raise UncreatableValueException(f"ONCE_PER_TRANSACTION_EQUAL_TRUE unknown constraint {property_value_generate_config.property_key}")
                case _:
                    if is_active == False:
                        raise UncreatableValueException("unknown constraint in property_value_generate Object")
        if property_value_generate_config.property_key == "evse" and self.context.ev_connection_trigger:
            required = True

        if self.context.required_id_token_constraint and property_value_generate_config.property_key == "idToken" and property_value_generate_config.parent_key == "TransactionEventRequest":
            required = True

        if remove:
            if required:
                raise UncreatableValueException("Object is both required and forbidden")
            return PayloadGenerator.EMPTY_VALUE
        prop = property_value_generate_config
        has_fixed_child = self.fix_value_container and self.fix_value_container.has_fixed_child(
            prop.property_key, prop.property_value["properties"]
        )
        if not required and not has_fixed_child and not self.has_determine_value(prop.property_value):
            if random.choice([True, False]):
                return PayloadGenerator.EMPTY_VALUE
        return self.make_seed(
            property_value_generate_config.property_key, property_value_generate_config.property_value,
            force_property_set=fixed_fields, force_measurand=property_value_generate_config.force_measurand,
            force_not_in_measurand_list=property_value_generate_config.force_not_in_measurand_set,
        )

    def property_value_generate(self, property_value_generate_config:PropertyValueConfig):
        if property_value_generate_config and "info" in property_value_generate_config.property_value:
            fix_value = None
            if self.fix_value_container:
                fix_value =  self.fix_value_container.get_value(
                    parent_key=property_value_generate_config.parent_key,
                    field_name=property_value_generate_config.property_key
                )
            if (fix_value is None and self.message_name == "TransactionEventRequest"
                    and property_value_generate_config.parent_key == "transactionInfo"
                    and property_value_generate_config.property_key == "transactionId"):
                previous = self._previous_transaction_event()
                fix_value = (previous.get("transactionInfo") or {}).get("transactionId")
            if fix_value is not None and not self.has_determine_value(property_value_generate_config.property_value):
                return fix_value
            match property_value_generate_config.property_value["info"].type:
                case "object":
                    return self.generate_object_value(property_value_generate_config)
                case "array":
                    return self.generate_array_value(property_value_generate_config)
                case "string":
                    return self.generate_string_value(property_value_generate_config)
                case "integer":
                    return self.generate_integer_value(property_value_generate_config)
                case "number":
                    return self.generate_number_value(property_value_generate_config)
                case "boolean":
                    return self.generate_boolean_value(property_value_generate_config)
                case None:
                    return self.create_simple_value_with_except_type()
                case _:
                    print(f"unmatch type: {property_value_generate_config.property_value['info'].type}")

    def make_properties_seed(self, object_name, properties, result=None, used_property_key_set=None, force_measurand = None, force_not_in_measurand_list = None, pending=None) -> MakePropertiesSeedResult:
        if used_property_key_set is None:
            used_property_key_set = set()
        if result is None:
            result = {}
        used_property_key_set.update(result)
        wait_for_another_property_used_key_list = []

        first = {}
        if object_name == "TransactionEventRequest":
            # Nested rules read these fields from the context even when the schema
            # or the scenario supplied them in a different order.
            first = {key: properties[key] for key in ("eventType", "triggerReason") if key in properties}
            properties = first | properties
            self.context.update_transaction_fields(result)
        for property_key, property_value in properties.items():
            if pending is not None and property_key not in pending:
                continue
            if (object_name == "AuthorizeRequest" and property_key in ("certificate", "iso15118CertificateHashData")
                    and self.has_determine_value(property_value)):
                raise UncreatableValueException("OCSP rule inversion is outside the supported range")

            if property_key in result:
                continue
            used_property_key_set.add(property_key)
            property_value_generate_config = PropertyValueConfig(
                parent_key=object_name,
                parent_value=properties,
                property_key=property_key,
                property_value=property_value,
                result=result,
                used_property_key_set=used_property_key_set,
                force_measurand= force_measurand,
                force_not_in_measurand_set= force_not_in_measurand_list
            )
            try:
                gen_property_value = self.property_value_generate(property_value_generate_config)
                if gen_property_value is not PayloadGenerator.EMPTY_VALUE:
                    result[property_key] = gen_property_value
                    if property_key in first:
                        self.context.update_transaction_fields(result)
            except WaitForAnotherPropertyUsedException as e:
                wait_for_another_property_used_key_list.append(property_key)
            except ForceConditionException as e:
                wait_for_another_property_used_key_list.append(property_key)
                for condition in e.force_condition_list:
                    condition_enum = ConditionDefinitions.get_condition_enum(condition)
                    field_name = condition.get_target_name()

                    match condition_enum:
                        case ConditionEnum.VALUE_IN:
                            result[field_name] = random.choice(condition.values)
                        case ConditionEnum.VALUE_EQUAL:
                            result[field_name] = random.choice(condition.values)
                        case ConditionEnum.VALUE_NOT_EQUAL:
                            result_value = None
                            while result_value is None or result_value in condition.values:
                                config = PropertyValueConfig(
                                    parent_key=object_name,
                                    parent_value=properties,
                                    property_key=field_name,
                                    property_value=properties.get(field_name),
                                    result=result,
                                    used_property_key_set=used_property_key_set,
                                    force_measurand = force_measurand,
                                    force_not_in_measurand_set= force_not_in_measurand_list
                                )
                                print(f"field_name: {field_name}")
                                print(condition.values)
                                result_value = self.property_value_generate(config)
                            result[field_name] = result_value
                        case ConditionEnum.PROVIDED_EQUAL_FALSE:
                            result.pop(field_name, None)
                        case ConditionEnum.NOT_EMPTY_EQUAL_TRUE:
                            pass
                        case _:
                            print("unknown force condition in make seed")
                            print(e.force_condition_list)
                            continue
            except UncreatableValueException as e:
                print("raise uncreatable value exception")
                raise e

        return MakePropertiesSeedResult(
            result=result,
            wait_for_another_property_used_key_list = wait_for_another_property_used_key_list,
            used_property_key_set = used_property_key_set
        )

    def make_seed(self, object_name, data, force_property_set = None, force_measurand = None, force_not_in_measurand_list = None):
        if isinstance(data, dict) and "properties" in data:
            properties = data["properties"]

            make_properties_seed_result:MakePropertiesSeedResult = self.make_properties_seed(object_name, properties, force_property_set, force_measurand = force_measurand, force_not_in_measurand_list = force_not_in_measurand_list)
            loop_cnt = 0
            while make_properties_seed_result.wait_for_another_property_used_key_list:
                loop_cnt += 1
                make_properties_seed_result = self.make_properties_seed(
                    object_name, properties, make_properties_seed_result.result,
                    make_properties_seed_result.used_property_key_set, force_measurand=force_measurand,
                    force_not_in_measurand_list=force_not_in_measurand_list,
                    pending=make_properties_seed_result.wait_for_another_property_used_key_list,
                )

                if loop_cnt > 20:
                    raise UncreatableValueException(f"[wait_for_another_property_used_key_list]loop count exceeded {make_properties_seed_result.wait_for_another_property_used_key_list}", )
            return make_properties_seed_result.result
        return None

