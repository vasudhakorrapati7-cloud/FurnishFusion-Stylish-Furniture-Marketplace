"""Media & private upload storage abstraction (Local filesystem & AWS S3)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from flask import current_app, has_request_context, url_for


class MediaStorageService(ABC):
    """Contract for resolving public furniture assets and private user uploads."""

    @abstractmethod
    def get_image_url(self, asset_key: str) -> str:
        """Return a publicly usable URL for a catalog furniture image key."""

    @abstractmethod
    def save_private_bytes(self, stored_filename: str, data: bytes, content_type: str) -> dict:
        """Persist private user upload or generated preview."""

    @abstractmethod
    def get_private_url(self, file_id: str, s3_key: str = "") -> str:
        """Return an authorized URL for private user content."""

    @abstractmethod
    def generate_presigned_upload_url(self, asset_key: str, content_type: str) -> dict:
        """Prepare presigned upload URL for direct S3 uploads."""


class LocalMediaStorage(MediaStorageService):
    """Local filesystem catalog & private upload resolver."""

    def get_image_url(self, asset_key: str) -> str:
        clean_key = asset_key.lstrip("/")
        if clean_key.startswith("static/"):
            clean_key = clean_key[len("static/"):]
        if has_request_context():
            return url_for("static", filename=clean_key)
        return f"/static/{clean_key}"

    def save_private_bytes(self, stored_filename: str, data: bytes, content_type: str) -> dict:
        upload_dir = Path(current_app.config["PRIVATE_UPLOAD_DIR"])
        upload_dir.mkdir(parents=True, exist_ok=True)
        dest = upload_dir / stored_filename
        dest.write_bytes(data)
        return {"backend": "local", "path": str(dest), "s3_key": ""}

    def get_private_url(self, file_id: str, s3_key: str = "") -> str:
        return url_for("main.serve_private_upload", file_id=file_id)

    def generate_presigned_upload_url(self, asset_key: str, content_type: str) -> dict:
        return {
            "backend": "local",
            "asset_key": asset_key,
            "content_type": content_type,
            "upload_url": None,
            "note": "Local storage active; private uploads saved to PRIVATE_UPLOAD_DIR.",
        }


class S3MediaStorage(MediaStorageService):
    """AWS S3 catalog & private upload adapter with presigned authorized URLs."""

    def __init__(
        self,
        bucket_name: str,
        private_bucket_name: str,
        region: str,
        cdn_domain: str = "",
    ) -> None:
        self.bucket_name = bucket_name
        self.private_bucket_name = private_bucket_name
        self.region = region
        self.cdn_domain = cdn_domain.rstrip("/")

    def _get_s3_client(self):
        try:
            import boto3  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "boto3 is required when MEDIA_BACKEND=s3. Install boto3 first."
            ) from exc
        return boto3.client("s3", region_name=self.region)

    def get_image_url(self, asset_key: str) -> str:
        clean_key = asset_key.lstrip("/")
        if self.cdn_domain:
            return f"https://{self.cdn_domain}/{clean_key}"
        return f"https://{self.bucket_name}.s3.{self.region}.amazonaws.com/{clean_key}"

    def save_private_bytes(self, stored_filename: str, data: bytes, content_type: str) -> dict:
        key = f"private-uploads/{stored_filename}"
        client = self._get_s3_client()
        client.put_object(
            Bucket=self.private_bucket_name,
            Key=key,
            Body=data,
            ContentType=content_type,
            ServerSideEncryption="AES256",
        )
        return {"backend": "s3", "s3_key": key}

    def get_private_url(self, file_id: str, s3_key: str = "") -> str:
        if s3_key:
            client = self._get_s3_client()
            return client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.private_bucket_name, "Key": s3_key},
                ExpiresIn=900,
            )
        return url_for("main.serve_private_upload", file_id=file_id)

    def generate_presigned_upload_url(self, asset_key: str, content_type: str) -> dict:
        client = self._get_s3_client()
        presigned_url = client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self.private_bucket_name,
                "Key": f"private-uploads/{asset_key.lstrip('/')}",
                "ContentType": content_type,
            },
            ExpiresIn=900,
        )
        return {
            "backend": "s3",
            "bucket": self.private_bucket_name,
            "asset_key": asset_key,
            "upload_url": presigned_url,
        }


def get_media_storage() -> MediaStorageService:
    """Factory returning the configured media storage backend."""
    backend = current_app.config.get("MEDIA_BACKEND", "local").lower()
    if backend == "s3":
        return S3MediaStorage(
            bucket_name=current_app.config["S3_BUCKET_NAME"],
            private_bucket_name=current_app.config.get(
                "S3_PRIVATE_BUCKET_NAME", current_app.config["S3_BUCKET_NAME"]
            ),
            region=current_app.config["AWS_REGION"],
            cdn_domain=current_app.config.get("S3_CDN_DOMAIN", ""),
        )
    return LocalMediaStorage()
