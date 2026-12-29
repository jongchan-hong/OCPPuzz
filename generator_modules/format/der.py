"""Build the DER-encoded OCSP value used by GetCertificateStatusResponse."""

from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509 import ocsp


class DER:
    @staticmethod
    def generate_ocsp_response() -> bytes:
        # Use an ephemeral issuer and certificate for this local test value.
        now = datetime.now(timezone.utc)
        issuer_key = ec.generate_private_key(ec.SECP256R1())
        issuer_name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Test issuer")])
        builder = (x509.CertificateBuilder().issuer_name(issuer_name)
                   .not_valid_before(now).not_valid_after(now + timedelta(days=1)))
        issuer = (builder.subject_name(issuer_name).public_key(issuer_key.public_key())
                  .serial_number(1).add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
                  .sign(issuer_key, hashes.SHA256()))
        subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Test subject")])
        cert = (builder.subject_name(subject).serial_number(2)
                .public_key(ec.generate_private_key(ec.SECP256R1()).public_key())
                .sign(issuer_key, hashes.SHA256()))
        response = (ocsp.OCSPResponseBuilder()
                    .add_response(cert, issuer, hashes.SHA256(), ocsp.OCSPCertStatus.GOOD,
                                  now, now + timedelta(hours=1), None, None)
                    .responder_id(ocsp.OCSPResponderEncoding.NAME, issuer)
                    .sign(issuer_key, hashes.SHA256()))
        return response.public_bytes(serialization.Encoding.DER)
