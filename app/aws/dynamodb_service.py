"""AWS DynamoDB table schemas and runtime repository implementation.

Local development uses SQLite (`STORAGE_BACKEND=sqlite`).
When `STORAGE_BACKEND=dynamodb` is set with `boto3` installed and AWS IAM role
permissions configured, DynamoDBRepository handles users, products, carts,
wishlists, and orders against Amazon DynamoDB.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from flask import current_app
from werkzeug.security import check_password_hash, generate_password_hash


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _to_dynamo_value(val: Any) -> Any:
    if isinstance(val, float):
        return Decimal(str(val))
    if isinstance(val, list):
        return [_to_dynamo_value(v) for v in val]
    if isinstance(val, dict):
        return {k: _to_dynamo_value(v) for k, v in val.items() if v is not None}
    return val


def _from_dynamo_item(item: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in item.items():
        if isinstance(v, Decimal):
            out[k] = int(v) if v % 1 == 0 else float(v)
        elif isinstance(v, list):
            out[k] = [_from_dynamo_item(x) if isinstance(x, dict) else x for x in v]
        else:
            out[k] = v
    return out


@dataclass(frozen=True)
class DynamoDBConfig:
    """Configuration bundle for all FurnishFusion DynamoDB tables."""

    region: str
    users_table: str
    products_table: str
    orders_table: str
    cart_table: str
    memberships_table: str = "furnishfusion_memberships"
    designs_table: str = "furnishfusion_designs"
    previews_table: str = "furnishfusion_previews"

    @classmethod
    def from_app_config(cls, cfg: dict[str, Any]) -> "DynamoDBConfig":
        return cls(
            region=cfg.get("AWS_REGION", "us-east-1"),
            users_table=cfg.get("DYNAMODB_USERS_TABLE", "furnishfusion_users"),
            products_table=cfg.get("DYNAMODB_PRODUCTS_TABLE", "furnishfusion_products"),
            orders_table=cfg.get("DYNAMODB_ORDERS_TABLE", "furnishfusion_orders"),
            cart_table=cfg.get("DYNAMODB_CART_TABLE", "furnishfusion_cart_wishlist"),
            memberships_table=cfg.get("DYNAMODB_MEMBERSHIPS_TABLE", "furnishfusion_memberships"),
            designs_table=cfg.get("DYNAMODB_DESIGNS_TABLE", "furnishfusion_designs"),
            previews_table=cfg.get("DYNAMODB_PREVIEWS_TABLE", "furnishfusion_previews"),
        )


def get_dynamodb_table_schemas(config: DynamoDBConfig) -> dict[str, dict[str, Any]]:
    """Return canonical AWS DynamoDB key schemas aligned with the SQLite schema."""
    return {
        config.users_table: {
            "TableName": config.users_table,
            "BillingMode": "PAY_PER_REQUEST",
            "KeySchema": [{"AttributeName": "user_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "user_id", "AttributeType": "S"},
                {"AttributeName": "email", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "email-index",
                    "KeySchema": [{"AttributeName": "email", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
        },
        config.products_table: {
            "TableName": config.products_table,
            "BillingMode": "PAY_PER_REQUEST",
            "KeySchema": [{"AttributeName": "product_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "product_id", "AttributeType": "S"},
                {"AttributeName": "category", "AttributeType": "S"},
                {"AttributeName": "slug", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "category-index",
                    "KeySchema": [{"AttributeName": "category", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                },
                {
                    "IndexName": "slug-index",
                    "KeySchema": [{"AttributeName": "slug", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                },
            ],
        },
        config.cart_table: {
            "TableName": config.cart_table,
            "BillingMode": "PAY_PER_REQUEST",
            "KeySchema": [
                {"AttributeName": "owner_key", "KeyType": "HASH"},
                {"AttributeName": "item_key", "KeyType": "RANGE"},
            ],
            "AttributeDefinitions": [
                {"AttributeName": "owner_key", "AttributeType": "S"},
                {"AttributeName": "item_key", "AttributeType": "S"},
            ],
        },
        config.orders_table: {
            "TableName": config.orders_table,
            "BillingMode": "PAY_PER_REQUEST",
            "KeySchema": [
                {"AttributeName": "owner_key", "KeyType": "HASH"},
                {"AttributeName": "order_number", "KeyType": "RANGE"},
            ],
            "AttributeDefinitions": [
                {"AttributeName": "owner_key", "AttributeType": "S"},
                {"AttributeName": "order_number", "AttributeType": "S"},
            ],
        },
        config.memberships_table: {
            "TableName": config.memberships_table,
            "BillingMode": "PAY_PER_REQUEST",
            "KeySchema": [
                {"AttributeName": "user_id", "KeyType": "HASH"},
                {"AttributeName": "subscription_id", "KeyType": "RANGE"},
            ],
            "AttributeDefinitions": [
                {"AttributeName": "user_id", "AttributeType": "S"},
                {"AttributeName": "subscription_id", "AttributeType": "S"},
            ],
        },
        config.designs_table: {
            "TableName": config.designs_table,
            "BillingMode": "PAY_PER_REQUEST",
            "KeySchema": [
                {"AttributeName": "owner_key", "KeyType": "HASH"},
                {"AttributeName": "design_id", "KeyType": "RANGE"},
            ],
            "AttributeDefinitions": [
                {"AttributeName": "owner_key", "AttributeType": "S"},
                {"AttributeName": "design_id", "AttributeType": "S"},
            ],
        },
        config.previews_table: {
            "TableName": config.previews_table,
            "BillingMode": "PAY_PER_REQUEST",
            "KeySchema": [
                {"AttributeName": "owner_key", "KeyType": "HASH"},
                {"AttributeName": "preview_id", "KeyType": "RANGE"},
            ],
            "AttributeDefinitions": [
                {"AttributeName": "owner_key", "AttributeType": "S"},
                {"AttributeName": "preview_id", "AttributeType": "S"},
            ],
        },
    }


class DynamoDBRepositoryProvider:
    """Boto3-backed DynamoDB client and repository operations."""

    def __init__(self, config: DynamoDBConfig, resource: Any = None) -> None:
        self.config = config
        self._resource = resource

    def get_resource(self):
        if self._resource is not None:
            return self._resource
        try:
            import boto3  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "boto3 is required when STORAGE_BACKEND=dynamodb."
            ) from exc
        self._resource = boto3.resource("dynamodb", region_name=self.config.region)
        return self._resource

    def _table(self, name: str):
        return self.get_resource().Table(name)

    def ensure_tables_exist(self) -> list[str]:
        """Idempotently create missing DynamoDB tables when deploying to AWS."""
        dynamo = self.get_resource()
        existing = {t.name for t in dynamo.tables.all()}
        created: list[str] = []
        for table_name, schema in get_dynamodb_table_schemas(self.config).items():
            if table_name not in existing:
                dynamo.create_table(**schema)
                created.append(table_name)
        return created

    # --- Products ---
    def list_products(self) -> list[dict[str, Any]]:
        table = self._table(self.config.products_table)
        resp = table.scan()
        return [_from_dynamo_item(i) for i in resp.get("Items", [])]

    def get_product_by_id(self, product_id: str) -> dict[str, Any] | None:
        resp = self._table(self.config.products_table).get_item(
            Key={"product_id": product_id}
        )
        item = resp.get("Item")
        return _from_dynamo_item(item) if item else None

    def put_product(self, product: dict[str, Any]) -> dict[str, Any]:
        self._table(self.config.products_table).put_item(Item=_to_dynamo_value(product))
        return product

    # --- Users ---
    def create_user(self, full_name: str, email: str, password: str, role: str = "customer") -> dict[str, Any]:
        user = {
            "user_id": str(uuid.uuid4()),
            "full_name": full_name.strip(),
            "email": email.strip().lower(),
            "password_hash": generate_password_hash(password),
            "role": role if role in ("customer", "admin") else "customer",
            "membership_tier": "free",
            "phone": "",
            "address": "",
            "city": "",
            "postal_code": "",
            "created_at": _now_iso(),
            "updated_at": _now_iso(),
        }
        self._table(self.config.users_table).put_item(Item=_to_dynamo_value(user))
        return user

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        resp = self._table(self.config.users_table).get_item(Key={"user_id": user_id})
        item = resp.get("Item")
        return _from_dynamo_item(item) if item else None

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        from boto3.dynamodb.conditions import Key  # type: ignore

        resp = self._table(self.config.users_table).query(
            IndexName="email-index",
            KeyConditionExpression=Key("email").eq(email.strip().lower()),
        )
        items = resp.get("Items", [])
        return _from_dynamo_item(items[0]) if items else None

    def verify_credentials(self, email: str, password: str) -> dict[str, Any] | None:
        user = self.get_user_by_email(email)
        if user and check_password_hash(user["password_hash"], password):
            return user
        return None

    # --- Cart & Wishlist (Single-table composite key: owner_key + item_key) ---
    def add_cart_item(self, owner_key: str, product_id: str, quantity: int, finish: str) -> None:
        item_key = f"CART#{product_id}#{finish}"
        self._table(self.config.cart_table).put_item(
            Item=_to_dynamo_value(
                {
                    "owner_key": owner_key,
                    "item_key": item_key,
                    "product_id": product_id,
                    "quantity": int(quantity),
                    "selected_finish": finish,
                    "updated_at": _now_iso(),
                }
            )
        )

    def create_order(self, order: dict[str, Any]) -> dict[str, Any]:
        self._table(self.config.orders_table).put_item(Item=_to_dynamo_value(order))
        return order


def get_dynamodb_provider() -> DynamoDBRepositoryProvider:
    """Instantiate a DynamoDBRepositoryProvider from current Flask config."""
    cfg = DynamoDBConfig.from_app_config(current_app.config)
    return DynamoDBRepositoryProvider(cfg)
