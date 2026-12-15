#!/usr/bin/env python3
"""Stage the exact qualified supplemental package; never convert or run a model."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import pureline_native_assets as assets

REPOSITORY = "davidpovarsky/htrail"
RELEASE_ASSET_ID = "812873337"
MODEL_NAME = "PurelineYOLOXNanoDecoded416"
ARCHIVE_NAME = "pureline-yolox-nano-decoded416-source-v2.zip"
ARCHIVE_BYTES = 3843206
ARCHIVE_SHA256 = "8f467df5c62fa64633d4d11cc6b731c5bc7555a4879c798bc63968c1dcda58a0"
MAX_ARCHIVE_BYTES = 5 * 1024 * 1024
ASSET_HOSTS = frozenset({"api.github.com", "release-assets.githubusercontent.com",
                         "objects.githubusercontent.com"})
READ_TIMEOUT_SECONDS = 15
DOWNLOAD_DEADLINE_SECONDS = 60


class PreparationError(ValueError):
    pass


def asset_endpoint(asset_id: str, repository: str) -> str:
    if repository != REPOSITORY:
        raise PreparationError("Release asset must belong to the pinned source repository")
    if not re.fullmatch(r"[1-9][0-9]{0,19}", asset_id):
        raise PreparationError("Release asset ID must be a positive numeric asset ID")
    return f"https://api.github.com/repos/{REPOSITORY}/releases/assets/{asset_id}"


def checked_location(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    if (parts.scheme != "https" or parts.hostname not in ASSET_HOSTS
            or parts.username is not None or parts.password is not None
            or parts.port not in (None, 443) or parts.fragment):
        raise PreparationError("Release asset redirect is outside the permitted HTTPS hosts")


class AssetRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections = 3
    max_repeats = 1

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        checked_location(newurl)
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None:
            for mapping in (redirected.headers, redirected.unredirected_hdrs):
                for key in list(mapping):
                    if key.lower() == "authorization":
                        del mapping[key]
        return redirected


def download_archive(asset_id: str, destination: Path, *, expected_bytes: int | None = None,
                     deadline_seconds: int | None = None) -> None:
    expected_bytes = ARCHIVE_BYTES if expected_bytes is None else expected_bytes
    deadline_seconds = DOWNLOAD_DEADLINE_SECONDS if deadline_seconds is None else deadline_seconds
    if (type(expected_bytes) is not int or not 0 < expected_bytes <= assets.MAX_TOTAL
            or type(deadline_seconds) is not int or not 0 < deadline_seconds <= 120):
        raise PreparationError("Invalid bounded release transfer limits")
    url = asset_endpoint(asset_id, os.environ.get("GITHUB_REPOSITORY", REPOSITORY))
    token = os.environ.get("GH_TOKEN", "")
    if token and (len(token) > 8192 or any(ord(c) < 33 or ord(c) > 126 for c in token)):
        raise PreparationError("Existing GH_TOKEN contains unsupported header characters")
    request = urllib.request.Request(url, headers={
        "Accept": "application/octet-stream",
        "User-Agent": "pureline-qualified-native-assets",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    # The token is sent only to the fixed API endpoint, never to its CDN redirect.
    if token:
        request.add_unredirected_header("Authorization", "Bearer " + token)
    deadline = time.monotonic() + deadline_seconds
    opener = urllib.request.build_opener(AssetRedirect())
    with opener.open(request, timeout=READ_TIMEOUT_SECONDS) as response:
        checked_location(response.geturl())
        if response.status != 200:
            raise PreparationError("Release asset did not return binary success")
        size = response.headers.get("Content-Length")
        if size is not None and (not size.isascii() or not size.isdigit()
                                 or int(size) != expected_bytes):
            raise PreparationError("Release asset length differs from the qualified archive")
        total = 0
        with destination.open("xb") as stream:
            while True:
                if time.monotonic() > deadline:
                    raise PreparationError("Release asset download deadline exceeded")
                chunk = response.read(min(64 * 1024, expected_bytes + 1 - total))
                if not chunk:
                    break
                total += len(chunk)
                if total > expected_bytes:
                    raise PreparationError("Release asset exceeded the qualified archive size")
                stream.write(chunk)
        if total != expected_bytes or time.monotonic() > deadline:
            raise PreparationError("Release asset transfer was incomplete or expired")


def read_exact_archive(path: Path, expected_bytes: int, expected_sha256: str, *,
                       maximum: int | None = None) -> bytes:
    maximum = MAX_ARCHIVE_BYTES if maximum is None else maximum
    if (path.is_symlink() or not path.is_file()
            or not 0 < expected_bytes <= maximum <= assets.MAX_TOTAL
            or path.stat().st_size != expected_bytes):
        raise PreparationError("Archive is missing, indirect or has the wrong bounded size")
    data = path.read_bytes()
    if len(data) != expected_bytes or hashlib.sha256(data).hexdigest() != expected_sha256:
        raise PreparationError("Archive differs from the qualified compressed-byte hash")
    return data


def unpack_package(data: bytes, destination: Path, expected: list[dict]) -> None:
    prefix = MODEL_NAME + ".mlpackage/"
    wanted = {prefix + row["path"]: row for row in expected}
    if len(wanted) != 3 or len(expected) != 3:
        raise PreparationError("Expected supplemental inventory must contain exactly three files")
    payloads = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = archive.infolist()
        names = [member.filename for member in members]
        if len(names) != 3 or len(set(names)) != 3 or set(names) != set(wanted):
            raise PreparationError("Archive inventory differs from the exact three qualified paths")
        for member in members:
            row = wanted[member.filename]
            if (member.is_dir() or stat.S_IFMT(member.external_attr >> 16)
                    not in (0, stat.S_IFREG) or member.flag_bits & 1
                    or member.compress_type != zipfile.ZIP_STORED
                    or member.file_size != row["bytes"]
                    or member.compress_size != row["bytes"]):
                raise PreparationError("Archive member has unsupported type, encoding or size")
            with archive.open(member) as stream:
                payload = stream.read(row["bytes"] + 1)
            if len(payload) != row["bytes"] or hashlib.sha256(payload).hexdigest() != row["sha256"]:
                raise PreparationError("Archive member differs from the qualified source bytes")
            payloads[row["path"]] = payload
    # No archive member is materialized until the whole inventory and all hashes pass.
    destination.mkdir()
    for relative, payload in payloads.items():
        path = destination / assets.relative_path(relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    assets.verify_tree(destination, expected)


def prepare(repo: Path, *, package: Path | None = None, archive: Path | None = None,
            asset_id: str | None = None) -> dict:
    if sum(value is not None for value in (package, archive, asset_id)) > 1:
        raise PreparationError("Select one explicit local package, local archive or release asset ID")
    source = assets.source_at(repo / assets.RESOURCE_RELATIVE)
    models = [row for row in source["models"] if row["resource"] == MODEL_NAME]
    if len(models) != 1:
        raise PreparationError("Qualified supplemental model identity is missing")
    model = models[0]
    installed = repo / assets.relative_path(model["sourcePath"])
    if asset_id is not None:
        asset_endpoint(asset_id, os.environ.get("GITHUB_REPOSITORY", REPOSITORY))
    if package is not None:
        result = assets.stage(repo, package)
        result["inputKind"] = "explicit-qualified-package"
    elif archive is None and (installed.exists() or installed.is_symlink()):
        # Revalidate an existing package; never overwrite an unrecognized destination.
        result = assets.stage(repo, installed)
        result["inputKind"] = "existing-qualified-package"
    else:
        if archive is None and asset_id is None:
            raise PreparationError(
                "Qualified YOLOX package is missing; configure PURELINE_NATIVE_YOLOX_ASSET_ID "
                "or provide --yolox-package /absolute/path/to/the/qualified/package")
        with tempfile.TemporaryDirectory(prefix="pureline-qualified-native-assets-") as temporary:
            root = Path(temporary)
            if archive is None:
                archive = root / ARCHIVE_NAME
                download_archive(asset_id, archive)
            data = read_exact_archive(archive, ARCHIVE_BYTES, ARCHIVE_SHA256)
            unpacked = root / (MODEL_NAME + ".mlpackage")
            unpack_package(data, unpacked, model["files"])
            result = assets.stage(repo, unpacked)
        result["inputKind"] = "qualified-release-archive" if asset_id is not None else "qualified-local-archive"
        result["archiveSHA256"] = ARCHIVE_SHA256
        result["archiveBytes"] = ARCHIVE_BYTES
        if asset_id is not None:
            result["releaseAssetID"] = asset_id
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--yolox-package", type=Path)
    group.add_argument("--archive", type=Path)
    group.add_argument("--asset-id")
    args = parser.parse_args()
    asset_id = args.asset_id
    package = args.yolox_package
    if package is None and args.archive is None and asset_id is None:
        package_value = os.environ.get("PURELINE_YOLOX_PACKAGE")
        asset_value = os.environ.get("PURELINE_NATIVE_YOLOX_ASSET_ID")
        if package_value and asset_value:
            parser.error("Set only one supplemental package source")
        package = Path(package_value) if package_value else None
        asset_id = (asset_value or RELEASE_ASSET_ID) if package is None else None
    try:
        result = prepare(args.repo_root, package=package, archive=args.archive, asset_id=asset_id)
    except (PreparationError, assets.AssetError) as error:
        parser.exit(1, "Qualified native asset staging failed: " + str(error) + "\n")
    except (OSError, ValueError, zipfile.BadZipFile, urllib.error.URLError):
        # Do not expose authenticated URLs, HTTP bodies, local credentials or tokens.
        parser.exit(1, "Qualified native asset staging failed during bounded file or HTTPS processing\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
