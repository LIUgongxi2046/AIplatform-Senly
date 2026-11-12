from __future__ import annotations

from typing import TYPE_CHECKING

import boto3
from botocore.config import Config
from sqlalchemy import create_engine, text

from senly.configuration import StorageSettings

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


def main() -> None:
    settings = StorageSettings.model_validate({})
    # 网络检查不执行写入，企业环境与凭据必须由运行环境提供。
    engine = create_engine(settings.database_url.get_secret_value(), hide_parameters=True)
    with engine.connect() as connection:
        version = int(connection.scalar(text("SHOW server_version_num")))
        if not 180000 <= version < 190000:
            raise RuntimeError("PostgreSQL需要18系列版本")
        if connection.scalar(text("SELECT 1")) != 1:
            raise RuntimeError("PostgreSQL连接检查失败")
    engine.dispose()
    storage: S3Client = boto3.client(
        "s3",
        endpoint_url=str(settings.object_endpoint),
        region_name=settings.object_region,
        config=Config(retries={"total_max_attempts": 1}, connect_timeout=5, read_timeout=10),
    )
    storage.head_bucket(Bucket=settings.object_bucket)
    print("PostgreSQL与对象存储读取检查通过")


if __name__ == "__main__":
    main()
