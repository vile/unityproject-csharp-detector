import os
import tarfile
import zipfile
from argparse import ArgumentParser
from enum import Enum
from io import BytesIO
from pathlib import Path
from typing import Final, Optional

import magic

ARG_STORE_TRUE: Final[str] = "store_true"
GZIP_MIME_PARTIAL: Final[str] = 'gzip compressed data, was "archtemp.tar"'
ZIP_ARCHIVE_MIME_PARTIAL: Final[str] = "Zip archive data"
ASSET_FILE_NAME: Final[str] = "asset"
YAML_HEADER: Final[str] = "%YAML 1.1"
INIT_ON_LOAD: Final[str] = "[InitializeOnLoad]"


class FileMimeType(Enum):
    UNITY_PACKAGE_TAR = 1
    ZIPPED_UNITY_PACKAGE = 2
    NOT_A_UNITY_PACKAGE = 3


class TextColors:
    OKGREEN = "\033[92m"
    WARNING = "\033[93m"
    FAIL = "\033[91m"
    ENDC = "\033[0m"


def main() -> None:
    parser: ArgumentParser = init_parser()
    args = parser.parse_args()

    package_path = validate_package_path(args.package)
    if not package_path:
        print(
            f"{TextColors.WARNING}Package {args.package} does not exist or is not a valid path{TextColors.ENDC}"
        )
        return

    mime_flag = find_file_mime_type(package_path)
    print(f"{mime_flag=}")

    if mime_flag is FileMimeType.NOT_A_UNITY_PACKAGE:
        print(
            f"{TextColors.WARNING}Package {package_path} is not a valid .unitypackage or a zipped .unitypackage{TextColors.ENDC}"
        )
        return

    if mime_flag is FileMimeType.ZIPPED_UNITY_PACKAGE:
        unity_package_bytes = BytesIO(_get_inner_bytes(package_path))
    else:
        with open(package_path, "rb") as file:
            unity_package_bytes = BytesIO(file.read())

    num_detections = parse_unity_package_for_csharp(unity_package_bytes, **vars(args))
    if num_detections == 0:
        print(TextColors.OKGREEN)
        print(">>>>>>>>>>>>>")
        print(">>>>>>>>>>>>> This package does not contain any C# files.")
        print(">>>>>>>>>>>>>")
        print(TextColors.ENDC)


def init_parser() -> ArgumentParser:
    parser = ArgumentParser(
        description="Basic CLI to check whether or not a .unitypackage or zipped .unitypackage contains any C# files."
    )

    parser.add_argument(
        "package",
        type=str,
        help="A required string path to a .unitypackage or a zipped .unitypackage.",
    )

    parser.add_argument(
        "--show-all",
        action=ARG_STORE_TRUE,
        help="Show all files and directories.",
    )

    parser.add_argument(
        "--show-dirs", action=ARG_STORE_TRUE, help="Show all directories."
    )

    return parser


def validate_package_path(path_str: str) -> Optional[Path]:
    if not Path.exists(path := Path(path_str)):
        return

    return path


def _get_inner_bytes(path: Path) -> bytes:
    """Get .unitypackage bytes from within an existing .zip file."""
    with open(path, "rb") as file:
        zip_bytes = file.read()

    file_like = BytesIO(zip_bytes)
    with zipfile.ZipFile(file_like, "r") as zip:
        for name in zip.namelist():
            with zip.open(name) as file:
                inner_bytes = file.read()

    return inner_bytes


def find_file_mime_type(path: Path) -> FileMimeType:
    mime_flag: FileMimeType

    file_mime_type = magic.from_file(path)

    if GZIP_MIME_PARTIAL in file_mime_type:
        mime_flag = FileMimeType.UNITY_PACKAGE_TAR

    elif ZIP_ARCHIVE_MIME_PARTIAL in file_mime_type:
        inner_bytes = _get_inner_bytes(path)
        inner_mime = magic.from_buffer(inner_bytes)

        print(f"{inner_mime=}")
        if GZIP_MIME_PARTIAL in inner_mime:
            mime_flag = FileMimeType.ZIPPED_UNITY_PACKAGE
        else:
            mime_flag = FileMimeType.NOT_A_UNITY_PACKAGE

    else:
        mime_flag = FileMimeType.NOT_A_UNITY_PACKAGE

    return mime_flag


def parse_unity_package_for_csharp(package_bytes: BytesIO, **kwargs) -> int:
    num_detections = 0

    show_all = kwargs.get("show_all", False)
    show_dirs = kwargs.get("show_dirs", False)

    with tarfile.open(fileobj=package_bytes, mode="r:gz") as tar:
        members = tar.getmembers()
        directories = [member for member in members if member.isdir()]

        for dir in directories:
            dir_name = f"{dir.name.rstrip('/')}/"
            files_in_dir = [
                member
                for member in members
                if member.name.startswith(dir_name) and member.isfile()
            ]

            if show_all or show_dirs:
                print(f"{dir_name=}")

            found_asset = False
            for member in files_in_dir:
                base_name = os.path.basename(member.name)

                if show_all:
                    print(f"\t - {base_name}")

                if base_name == ASSET_FILE_NAME and not found_asset:
                    found_asset = True
                    file_obj = tar.extractfile(member)
                    if file_obj is None:
                        print("!! Failed to extract the above file's contents !!")

                    file_bytes = file_obj.read()
                    try:
                        text = file_bytes.decode("utf-8")
                        content = (
                            stripped.splitlines()
                            if (stripped := text.strip())
                            else "!! No File Content !!"
                        )
                        preview = (
                            content[:10]
                            if type(content) is list and content[0] != YAML_HEADER
                            else None
                        )
                    except UnicodeDecodeError:
                        content = "!! Binary or non-text content !!"
                        preview = None

                    if preview is not None:
                        if INIT_ON_LOAD in content:
                            num_detections += 1

                            # fmt: off
                            print(TextColors.FAIL)
                            print(">>>>>>>>>>>>>")
                            print(">>>>>>>>>>>>> This file contains an auto-executing editor function. Please use caution with this package")
                            print(">>>>>>>>>>>>>")
                            print(TextColors.ENDC)
                            # fmt: on

                        if not show_all:
                            print(f"{dir_name=}")
                            print(f"\t - {base_name}")
                        print(f"\n>>>>> Preview:\n{'\n'.join(preview)}\n...")

            if not found_asset and (show_all or show_dirs):
                print("\t └── Directory only object.")

    return num_detections


if __name__ == "__main__":
    main()
