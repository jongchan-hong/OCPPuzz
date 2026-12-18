from dataclasses import dataclass, field


@dataclass
class S3UploadConfigDTO:
    access_key: str = field(repr=False)
    secret_key: str = field(repr=False)
    bucket_name: str
    s3_prefix: str = "uploads"
    region: str = "us-east-2"
    public: bool = True