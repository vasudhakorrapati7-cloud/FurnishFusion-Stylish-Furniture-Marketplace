"""AWS integration package for Stage 2 DynamoDB and S3 services."""

from app.aws.dynamodb_service import DynamoDBConfig, get_dynamodb_table_schemas
from app.aws.s3_service import MediaStorageService, get_media_storage

__all__ = [
    "DynamoDBConfig",
    "get_dynamodb_table_schemas",
    "MediaStorageService",
    "get_media_storage",
]
