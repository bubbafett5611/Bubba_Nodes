from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable


def _folder_paths():
    import folder_paths

    return folder_paths


def get_filename_list(folder_name: str) -> list[str]:
    return list(_folder_paths().get_filename_list(folder_name))


def get_input_directory() -> Path:
    return Path(_folder_paths().get_input_directory())


def get_output_directory() -> Path:
    return Path(_folder_paths().get_output_directory())


def get_temp_directory() -> Path:
    return Path(_folder_paths().get_temp_directory())


def get_user_directory() -> Path:
    return Path(_folder_paths().get_user_directory())


def filter_files_content_types(files: Iterable[str], content_types: Iterable[str]) -> list[str]:
    return list(_folder_paths().filter_files_content_types(list(files), list(content_types)))


def input_image_files() -> list[str]:
    input_dir = get_input_directory()
    try:
        files = [name for name in os.listdir(input_dir) if os.path.isfile(input_dir / name)]
    except FileNotFoundError:
        return []
    return sorted(filter_files_content_types(files, ["image"]))


def get_annotated_filepath(path: str) -> str:
    return str(_folder_paths().get_annotated_filepath(path))


def exists_annotated_filepath(path: str) -> bool:
    return bool(_folder_paths().exists_annotated_filepath(path))


def get_full_path_or_raise(folder_name: str, filename: str) -> str:
    return str(_folder_paths().get_full_path_or_raise(folder_name, filename))


def get_full_path(folder_name: str, filename: str) -> Path | None:
    resolved = _folder_paths().get_full_path(folder_name, filename)
    return Path(resolved) if resolved else None


def get_models_directory() -> Path:
    return Path(_folder_paths().models_dir)


def get_folder_paths(folder_name: str) -> list[Path]:
    try:
        return [Path(path) for path in _folder_paths().get_folder_paths(folder_name)]
    except KeyError:
        # Optional categories, such as Ultralytics, need not be registered.
        return []
