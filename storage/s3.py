from parser_modules.s3_upload_config_dto import S3UploadConfigDTO
from util.collector_config import required_setting


def get_s3_config() -> S3UploadConfigDTO:
    return S3UploadConfigDTO(
        access_key=required_setting("AWS_ACCESS_KEY_ID", secret=True),
        secret_key=required_setting("AWS_SECRET_ACCESS_KEY", secret=True),
        bucket_name=required_setting("S3_BUCKET"),
        region=required_setting("AWS_REGION"),
    )
