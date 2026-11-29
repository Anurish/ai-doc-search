from functools import lru_cache
from typing import BinaryIO

import boto3
from botocore.client import BaseClient
from botocore.exceptions import ClientError

from app.core.config import get_settings


@lru_cache
def get_s3_client() -> BaseClient:
    settings = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=settings.rustfs_endpoint,
        aws_access_key_id=settings.rustfs_access_key,
        aws_secret_access_key=settings.rustfs_secret_key,
        region_name=settings.rustfs_region,
    )


def ensure_bucket() -> None:
    settings = get_settings()
    client = get_s3_client()
    try:
        client.head_bucket(Bucket=settings.rustfs_bucket)
    except ClientError:
        client.create_bucket(Bucket=settings.rustfs_bucket)


def upload_object(key: str, body: BinaryIO, content_type: str) -> None:
    ensure_bucket()
    get_s3_client().upload_fileobj(
        body,
        get_settings().rustfs_bucket,
        key,
        ExtraArgs={"ContentType": content_type},
    )


def download_object(key: str) -> bytes:
    response = get_s3_client().get_object(
        Bucket=get_settings().rustfs_bucket,
        Key=key,
    )
    return response["Body"].read()


def delete_object(key: str) -> None:
    get_s3_client().delete_object(
        Bucket=get_settings().rustfs_bucket,
        Key=key,
    )
