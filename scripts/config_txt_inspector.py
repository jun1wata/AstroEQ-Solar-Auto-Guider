#!/usr/bin/env python3
"""Inspect model-specific Raspberry Pi config.txt settings.

This parser is deliberately limited to the three settings managed by the
installer. Known model filters are evaluated, includes are expanded in place,
and an applicable conflict or an indeterminate conditional stops installation.
It never writes the configuration.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path
import re
import sys


COMMON_REQUIRED_SETTINGS = (
    "dtparam=i2c_arm=on",
    "dtoverlay=rotary-encoder,pin_a=5,pin_b=6,relative_axis=1,steps-per-period=2",
)

ZERO_2_W_USB_HOST_SETTING = "dtoverlay=dwc2,dr_mode=host"
ALL_MANAGED_SETTINGS = (
    COMMON_REQUIRED_SETTINGS[0],
    ZERO_2_W_USB_HOST_SETTING,
    COMMON_REQUIRED_SETTINGS[1],
)
MODEL_REQUIRED_SETTINGS = {
    "pi02": ALL_MANAGED_SETTINGS,
    # These boards have dedicated USB host ports.
    "pi2": COMMON_REQUIRED_SETTINGS,
    "pi3": COMMON_REQUIRED_SETTINGS,
    "pi4": COMMON_REQUIRED_SETTINGS,
    "pi5": COMMON_REQUIRED_SETTINGS,
}
MODEL_FILTERS = {
    "pi02": {"pi0", "pi0w", "pi02"},
    "pi2": {"pi2"},
    "pi3": {"pi3"},
    "pi4": {"pi4"},
    "pi5": {"pi5"},
}
MODEL_NAMES = {
    "pi02": r"Raspberry Pi Zero 2 W",
    "pi2": r"Raspberry Pi 2 Model B",
    "pi3": r"Raspberry Pi 3 Model B(?: Plus)?",
    "pi4": r"Raspberry Pi 4 Model B",
    "pi5": r"Raspberry Pi 5(?: Model B)?",
}
KNOWN_MODEL_FILTERS = {
    "pi1", "pi2", "pi3", "pi3+", "pi4", "pi5", "pi400", "pi500",
    "cm0", "cm1", "cm3", "cm3+", "cm4", "cm4s", "cm5",
    "pi0", "pi0w", "pi02",
}
MAX_INCLUDE_DEPTH = 10


class InspectionError(RuntimeError):
    """A configuration cannot be classified safely."""


def identify_model(name: str) -> str:
    for model, pattern in MODEL_NAMES.items():
        if re.fullmatch(pattern + r"(?: Rev [0-9]+(?:\.[0-9]+)*)?", name.strip()):
            return model
    raise InspectionError(f"unsupported Raspberry Pi model: {name}")


def check_architecture(model: str, debian_arch: str, kernel_arch: str) -> str:
    if model not in MODEL_NAMES:
        raise InspectionError(f"unsupported model key: {model}")
    if model == "pi2":
        if debian_arch != "armhf" or kernel_arch != "armv7l":
            raise InspectionError(f"Pi 2 requires armhf/armv7l; found {debian_arch}/{kernel_arch}")
    elif debian_arch != "arm64" or kernel_arch not in {"aarch64", "arm64"}:
        raise InspectionError(f"{model} requires arm64/aarch64; found {debian_arch}/{kernel_arch}")
    return f"{model}: Debian {debian_arch}, kernel {kernel_arch}"


def model_filters(model: str, device_tree_model: str | None = None) -> set[str]:
    filters = set(MODEL_FILTERS[model])
    if device_tree_model is not None:
        identified = identify_model(device_tree_model)
        if identified != model:
            raise InspectionError(
                f"model key {model} does not match device-tree model: {device_tree_model}"
            )
        # [pi3] applies to both Pi 3 boards; [pi3+] is specific to Model B Plus.
        if model == "pi3" and re.fullmatch(
            r"Raspberry Pi 3 Model B Plus(?: Rev [0-9]+(?:\.[0-9]+)*)?",
            device_tree_model.strip(),
        ):
            filters.add("pi3+")
    return filters


@dataclass
class FilterState:
    applicable_model_filters: set[str]
    model_filter: str = "all"
    model_applies: bool = True
    unknown_filters: list[str] = field(default_factory=list)

    @property
    def applicability(self) -> str:
        if not self.model_applies:
            return "skip"
        if self.unknown_filters:
            return "unknown"
        return "apply"

    @property
    def label(self) -> str:
        parts = [f"[{self.model_filter}]" if self.model_filter != "all" else "[all]"]
        parts.extend(f"[{item}]" for item in self.unknown_filters)
        return "+".join(parts)

    def set_section(self, section: str) -> None:
        lowered = section.casefold()
        if lowered == "all":
            self.model_filter = "all"
            self.model_applies = True
            self.unknown_filters.clear()
        elif lowered == "none":
            self.model_filter = "none"
            self.model_applies = False
            self.unknown_filters.clear()
        elif lowered in KNOWN_MODEL_FILTERS:
            # Model filters replace one another but retain filters of other types.
            self.model_filter = lowered
            self.model_applies = lowered in self.applicable_model_filters
        elif lowered not in self.unknown_filters:
            # EDID, GPIO, serial, board-type, expression, tryboot, and future
            # filter forms cannot be proven true for this installer invocation.
            self.unknown_filters.append(lowered)


@dataclass(frozen=True)
class Finding:
    setting: str
    path: Path
    line_number: int
    filters: str

    @property
    def location(self) -> str:
        return f"{self.path}:{self.line_number} ({self.filters})"


@dataclass
class InspectionResult:
    required_settings: tuple[str, ...]
    present: dict[str, list[Finding]] = field(
        init=False
    )
    ignored: list[Finding] = field(default_factory=list)
    included_files: list[Path] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.present = {setting: [] for setting in self.required_settings}

    @property
    def missing(self) -> list[str]:
        return [setting for setting, findings in self.present.items() if not findings]


def normalise_setting(text: str) -> str:
    return "".join(text.split())


def managed_setting(line: str) -> str | None:
    if line.startswith("dtparam=i2c_arm="):
        return COMMON_REQUIRED_SETTINGS[0]
    if line == "dtoverlay=dwc2" or line.startswith(("dtoverlay=dwc2,", "dtoverlay=dwc2=")):
        return ZERO_2_W_USB_HOST_SETTING
    if line == "dtoverlay=rotary-encoder" or line.startswith(
        ("dtoverlay=rotary-encoder,", "dtoverlay=rotary-encoder=")
    ):
        return COMMON_REQUIRED_SETTINGS[1]
    return None


class ConfigInspector:
    def __init__(
        self,
        main_config: Path,
        model: str = "pi02",
        device_tree_model: str | None = None,
    ) -> None:
        if model not in MODEL_REQUIRED_SETTINGS:
            raise ValueError(f"unsupported model key: {model}")
        self.main_config = main_config.resolve(strict=True)
        self.boot_root = self.main_config.parent
        self.model = model
        self.required_settings = MODEL_REQUIRED_SETTINGS[model]
        self.state = FilterState(model_filters(model, device_tree_model))
        self.result = InspectionResult(self.required_settings)
        self._include_stack: list[Path] = []

    def inspect(self) -> InspectionResult:
        self._parse_file(self.main_config, depth=0)
        for setting, findings in self.result.present.items():
            if len(findings) > 1:
                locations = ", ".join(item.location for item in findings)
                raise InspectionError(
                    f"duplicate applicable setting {setting}: {locations}"
                )
        return self.result

    def _resolve_include(self, value: str, source: Path, line_number: int) -> Path:
        if not value or any(char.isspace() for char in value):
            raise InspectionError(
                f"unsupported include syntax at {source}:{line_number}: include {value}"
            )
        candidate = Path(value)
        if candidate.is_absolute():
            raise InspectionError(
                f"absolute include is not allowed at {source}:{line_number}: {value}"
            )
        resolved = (self.boot_root / candidate).resolve(strict=False)
        try:
            resolved.relative_to(self.boot_root)
        except ValueError as exc:
            raise InspectionError(
                f"include escapes the boot configuration directory at "
                f"{source}:{line_number}: {value}"
            ) from exc
        if not resolved.is_file():
            raise InspectionError(
                f"included file is missing at {source}:{line_number}: {resolved}"
            )
        return resolved

    def _parse_file(self, path: Path, depth: int) -> None:
        if depth > MAX_INCLUDE_DEPTH:
            raise InspectionError(f"include depth exceeds {MAX_INCLUDE_DEPTH}: {path}")
        if path in self._include_stack:
            chain = " -> ".join(str(item) for item in (*self._include_stack, path))
            raise InspectionError(f"recursive include detected: {chain}")
        self._include_stack.append(path)
        try:
            lines = path.read_text(encoding="utf-8-sig").splitlines()
            for line_number, raw_line in enumerate(lines, start=1):
                text = raw_line.split("#", 1)[0].strip()
                if not text:
                    continue
                if text.startswith("[") and text.endswith("]"):
                    section = text[1:-1].strip()
                    if not section:
                        raise InspectionError(f"empty conditional section at {path}:{line_number}")
                    self.state.set_section(section)
                    continue

                lowered = text.casefold()
                if lowered.startswith("include"):
                    parts = text.split(maxsplit=1)
                    if parts[0].casefold() != "include":
                        # A normal setting beginning with the same letters.
                        pass
                    else:
                        value = parts[1].strip() if len(parts) == 2 else ""
                        included = self._resolve_include(value, path, line_number)
                        self.result.included_files.append(included)
                        # Firmware inserts included content at this exact point.
                        # Parse it even in a currently false section: the file
                        # may contain [all] and change the following state.
                        self._parse_file(included, depth + 1)
                        continue

                setting_line = normalise_setting(text)
                for setting in split_settings(setting_line):
                    self._record_setting(setting, path, line_number)
        finally:
            self._include_stack.pop()

    def _record_setting(self, setting_line: str, path: Path, line_number: int) -> None:
        target = managed_setting(setting_line)
        # dwc2 is managed only on Zero 2 W.
        if target not in self.result.present:
            return
        finding = Finding(target, path, line_number, self.state.label)
        applicability = self.state.applicability
        if applicability == "skip":
            self.result.ignored.append(finding)
            return
        if applicability == "unknown":
            raise InspectionError(
                f"cannot determine whether {setting_line} applies at {finding.location}"
            )
        if sorted(setting_line.split(",")) != sorted(target.split(",")):
            raise InspectionError(
                f"conflicting applicable setting {setting_line} at {finding.location}; "
                f"required value is {target}"
            )
        self.result.present[target].append(finding)


def split_settings(line: str) -> list[str]:
    if not line.startswith("dtparam="):
        return [line]
    # Firmware accepts a list of dtparams and a bare parameter means "on".
    settings = []
    for param in line.removeprefix("dtparam=").split(","):
        name, equals, value = param.partition("=")
        if name in {"i2c", "i2c_arm"}:
            settings.append("dtparam=i2c_arm=" + (value if equals else "on"))
    return settings


def emit_tsv(result: InspectionResult) -> None:
    for path in result.included_files:
        print(f"INCLUDE\t{path}")
    for finding in result.ignored:
        print(f"IGNORED\t{finding.setting}\t{finding.location}")
    for setting in result.required_settings:
        findings = result.present[setting]
        if findings:
            print(f"PRESENT\t{setting}\t{findings[0].location}")
        else:
            print(f"MISSING\t{setting}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--config", type=Path)
    mode.add_argument("--identify-model", metavar="DEVICE_TREE_MODEL")
    mode.add_argument("--check-architecture", nargs=3, metavar=("MODEL", "DEBIAN_ARCH", "KERNEL_ARCH"))
    parser.add_argument(
        "--model",
        choices=tuple(MODEL_REQUIRED_SETTINGS),
        default="pi02",
        help="hardware model key for config.txt inspection",
    )
    parser.add_argument(
        "--device-tree-model",
        help="exact /proc/device-tree/model value used for variant-specific filters",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.identify_model is not None:
            print(identify_model(args.identify_model))
            return 0
        if args.check_architecture is not None:
            print(check_architecture(*args.check_architecture))
            return 0
        result = ConfigInspector(
            args.config,
            model=args.model,
            device_tree_model=args.device_tree_model,
        ).inspect()
    except (InspectionError, OSError, UnicodeError) as exc:
        print(f"ERROR\t{exc}", file=sys.stderr)
        return 2
    emit_tsv(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
