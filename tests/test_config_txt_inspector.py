#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "scripts"))

from config_txt_inspector import (  # noqa: E402
    ALL_MANAGED_SETTINGS,
    COMMON_REQUIRED_SETTINGS,
    ConfigInspector,
    InspectionError,
)


class ConfigInspectorTests(unittest.TestCase):
    def inspect(
        self,
        text: str,
        includes: dict[str, str] | None = None,
        model: str = "pi02",
        device_tree_model: str | None = None,
    ):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        config = root / "config.txt"
        config.write_text(text, encoding="utf-8")
        for name, content in (includes or {}).items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return ConfigInspector(
            config,
            model=model,
            device_tree_model=device_tree_model,
        ).inspect(), config

    def test_cm5_dwc2_is_ignored_and_zero2_setting_is_missing(self):
        result, _ = self.inspect("[cm5]\ndtoverlay=dwc2,dr_mode=host\n")
        self.assertIn(ALL_MANAGED_SETTINGS[1], result.missing)
        self.assertEqual(
            [item.setting for item in result.ignored], [ALL_MANAGED_SETTINGS[1]]
        )

    def test_all_section_with_all_settings(self):
        result, _ = self.inspect(
            "[all]\n" + "\n".join(ALL_MANAGED_SETTINGS) + "\n"
        )
        self.assertEqual(result.missing, [])

    def test_pi0_section_applies_to_zero2w(self):
        result, _ = self.inspect(
            "[pi0]\n" + "\n".join(ALL_MANAGED_SETTINGS) + "\n"
        )
        self.assertEqual(result.missing, [])

    def test_pi0w_and_pi02_sections_apply_to_zero2w(self):
        text = (
            f"[pi0w]\n{ALL_MANAGED_SETTINGS[0]}\n{ALL_MANAGED_SETTINGS[1]}\n"
            f"[pi02]\n{ALL_MANAGED_SETTINGS[2]}\n"
        )
        result, _ = self.inspect(text)
        self.assertEqual(result.missing, [])

    def test_applicable_peripheral_mode_is_a_conflict(self):
        with self.assertRaisesRegex(InspectionError, "conflicting applicable setting"):
            self.inspect("[all]\ndtoverlay=dwc2,dr_mode=peripheral\n")

    def test_second_run_does_not_append_duplicates(self):
        result, config = self.inspect("[cm5]\ndtoverlay=dwc2,dr_mode=host\n[all]\n")
        block = (
            "# BEGIN ASTROEQ SOLAR AUTO GUIDER INSTALLER\n"
            "[all]\n"
            + "\n".join(result.missing)
            + "\n# END ASTROEQ SOLAR AUTO GUIDER INSTALLER\n"
        )
        config.write_text(config.read_text(encoding="utf-8") + block, encoding="utf-8")
        second = ConfigInspector(config).inspect()
        self.assertEqual(second.missing, [])
        final_text = config.read_text(encoding="utf-8")
        for setting in ALL_MANAGED_SETTINGS:
            # The ignored CM5 dwc2 plus the applicable installer dwc2 is expected.
            expected = 2 if setting == ALL_MANAGED_SETTINGS[1] else 1
            self.assertEqual(final_text.count(setting), expected)

    def test_active_include_is_expanded_in_place(self):
        result, _ = self.inspect(
            "[all]\ninclude extra.txt\n",
            {"extra.txt": "\n".join(ALL_MANAGED_SETTINGS) + "\n"},
        )
        self.assertEqual(result.missing, [])
        self.assertEqual(len(result.included_files), 1)

    def test_include_in_cm5_inherits_nonmatching_filter(self):
        result, _ = self.inspect(
            "[cm5]\ninclude cm5.txt\n[all]\n",
            {"cm5.txt": "\n".join(ALL_MANAGED_SETTINGS) + "\n"},
        )
        self.assertEqual(result.missing, list(ALL_MANAGED_SETTINGS))
        self.assertEqual(len(result.included_files), 1)
        self.assertEqual(len(result.ignored), len(ALL_MANAGED_SETTINGS))

    def test_include_can_reset_cm5_filter_to_all(self):
        result, _ = self.inspect(
            "[cm5]\ninclude common.txt\n",
            {"common.txt": "[all]\n" + "\n".join(ALL_MANAGED_SETTINGS) + "\n"},
        )
        self.assertEqual(result.missing, [])

    def test_unknown_combined_filter_stops_for_managed_setting(self):
        with self.assertRaisesRegex(InspectionError, "cannot determine whether"):
            self.inspect("[EDID=ABC-Display]\n[pi0]\ndtparam=i2c_arm=on\n")

    def test_known_nonmatching_model_overrides_unknown_to_skip(self):
        result, _ = self.inspect(
            "[EDID=ABC-Display]\n[cm5]\ndtoverlay=dwc2,dr_mode=host\n[all]\n"
        )
        self.assertIn(ALL_MANAGED_SETTINGS[1], result.missing)

    def test_recursive_include_stops(self):
        with self.assertRaisesRegex(InspectionError, "recursive include"):
            self.inspect("include loop.txt\n", {"loop.txt": "include config.txt\n"})

    def test_pi4_requires_i2c_and_rotary_but_not_zero_otg(self):
        result, _ = self.inspect(
            "[pi4]\n" + "\n".join(COMMON_REQUIRED_SETTINGS) + "\n",
            model="pi4",
        )
        self.assertEqual(result.missing, [])
        self.assertEqual(tuple(result.present), COMMON_REQUIRED_SETTINGS)

    def test_pi4_ignores_zero_only_sections_and_adds_common_settings(self):
        result, _ = self.inspect(
            "[pi02]\n" + "\n".join(ALL_MANAGED_SETTINGS) + "\n[all]\n",
            model="pi4",
        )
        self.assertEqual(result.missing, list(COMMON_REQUIRED_SETTINGS))
        self.assertEqual(
            [item.setting for item in result.ignored],
            list(COMMON_REQUIRED_SETTINGS),
        )

    def test_pi4_leaves_existing_dwc2_setting_unmanaged(self):
        result, _ = self.inspect(
            "[all]\ndtoverlay=dwc2,dr_mode=peripheral\n"
            + "\n".join(COMMON_REQUIRED_SETTINGS)
            + "\n",
            model="pi4",
        )
        self.assertEqual(result.missing, [])

    def test_pi4_filter_does_not_apply_to_zero2w(self):
        result, _ = self.inspect(
            "[pi4]\n" + "\n".join(COMMON_REQUIRED_SETTINGS) + "\n[all]\n"
        )
        self.assertEqual(result.missing, list(ALL_MANAGED_SETTINGS))

    def test_supported_model_detection_cli(self):
        inspector = REPOSITORY_ROOT / "scripts" / "config_txt_inspector.py"
        for model, expected in (
            ("Raspberry Pi 5", "pi5"),
            ("Raspberry Pi 5 Model B Rev 1.0", "pi5"),
            ("Raspberry Pi 5 Rev 1.1", "pi5"),
            ("Raspberry Pi 5 Model B Rev 2.10", "pi5"),
            ("Raspberry Pi 3 Model B Rev 1.2", "pi3"),
            ("Raspberry Pi 3 Model B Plus Rev 1.3", "pi3"),
            ("Raspberry Pi 4 Model B Rev 1.5", "pi4"),
            ("Raspberry Pi Zero 2 W Rev 1.0", "pi02"),
        ):
            with self.subTest(model=model):
                result = subprocess.run(
                    [sys.executable, str(inspector), "--identify-model", model],
                    capture_output=True, text=True, check=True,
                )
                self.assertEqual(result.stdout.strip(), expected)

    def test_pi2_model_and_boot_filter(self):
        from config_txt_inspector import identify_model
        self.assertEqual(identify_model("Raspberry Pi 2 Model B Rev 1.1"), "pi2")
        result, _ = self.inspect(
            "[pi2]\n" + "\n".join(COMMON_REQUIRED_SETTINGS) + "\n[pi02]\ndtoverlay=dwc2,dr_mode=host\n",
            model="pi2", device_tree_model="Raspberry Pi 2 Model B Rev 1.1",
        )
        self.assertEqual(result.missing, [])
        self.assertEqual(tuple(result.present), COMMON_REQUIRED_SETTINGS)

    def test_architecture_matrix_cli(self):
        inspector = REPOSITORY_ROOT / "scripts" / "config_txt_inspector.py"
        cases = [
            ("pi2", "armhf", "armv7l", True),
            ("pi2", "arm64", "aarch64", False),
            ("pi2", "armhf", "armv6l", False),
            ("pi2", "amd64", "x86_64", False),
        ]
        for model in ("pi02", "pi3", "pi4", "pi5"):
            cases.extend([(model, "arm64", "aarch64", True),
                          (model, "armhf", "armv7l", False)])
        for model, arch, kernel, accepted in cases:
            with self.subTest(model=model, arch=arch, kernel=kernel):
                result = subprocess.run(
                    [sys.executable, str(inspector), "--check-architecture", model, arch, kernel],
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode == 0, accepted, result.stderr)

    def test_unsupported_models_are_rejected_by_cli(self):
        inspector = REPOSITORY_ROOT / "scripts" / "config_txt_inspector.py"
        for model in (
            "Raspberry Pi 500 Rev 1.0", "Raspberry Pi 500 Plus",
            "Raspberry Pi Compute Module 5 Rev 1.0", "Raspberry Pi 400",
            "Raspberry Pi Zero W Rev 1.1", "Raspberry Pi 3 Model A Plus",
        ):
            with self.subTest(model=model):
                result = subprocess.run(
                    [sys.executable, str(inspector), "--identify-model", model],
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")

    def test_pi5_filter_and_all_apply_but_other_board_sections_do_not(self):
        result, _ = self.inspect(
            "[pi02]\ndtparam=i2c_arm=off\n[pi4]\ndtparam=i2c_arm=off\n"
            "[cm5]\ndtparam=i2c_arm=off\n[pi500]\ndtparam=i2c_arm=off\n"
            "[pi5]\ndtparam=i2c_arm=on\n[all]\n" + COMMON_REQUIRED_SETTINGS[1],
            model="pi5",
        )
        self.assertEqual(result.missing, [])
        self.assertEqual(len(result.ignored), 4)

    def test_pi5_reinstall_adds_no_duplicate_settings_or_dwc2(self):
        first, config = self.inspect(
            "[pi5]\ninclude existing.txt\n[all]\ndtoverlay=dwc2,dr_mode=peripheral\n",
            {"existing.txt": "dtparam=spi=on,i2c_arm\n"},
            model="pi5",
        )
        self.assertEqual(first.missing, [COMMON_REQUIRED_SETTINGS[1]])
        with config.open("a", encoding="utf-8") as output:
            output.write("\n[all]\n" + "\n".join(first.missing) + "\n")
        self.assertEqual(ConfigInspector(config, model="pi5").inspect().missing, [])
        self.assertEqual(config.read_text(encoding="utf-8").count("dtoverlay=dwc2"), 1)

    def test_pi5_cli_reports_only_common_settings_for_fresh_install(self):
        _, config = self.inspect("[all]\n", model="pi5")
        inspector = REPOSITORY_ROOT / "scripts" / "config_txt_inspector.py"
        result = subprocess.run(
            [sys.executable, str(inspector), "--model", "pi5", "--config", str(config)],
            capture_output=True, text=True, check=True,
        )
        self.assertEqual(
            result.stdout.splitlines(), [f"MISSING\t{line}" for line in COMMON_REQUIRED_SETTINGS]
        )

    def test_pi5_existing_rotary_parameter_order_is_recognized(self):
        result, _ = self.inspect(
            "[pi5]\ndtparam=i2c=on\n"
            "dtoverlay=rotary-encoder,pin_b=6,pin_a=5,steps-per-period=2,relative_axis=1\n",
            model="pi5",
        )
        self.assertEqual(result.missing, [])

    def test_pi5_conflicting_or_duplicate_overlay_is_rejected(self):
        overlay = COMMON_REQUIRED_SETTINGS[1]
        with self.assertRaisesRegex(InspectionError, "conflicting applicable setting"):
            self.inspect("[pi5]\n" + overlay.replace("pin_a=5", "pin_a=7"), model="pi5")
        with self.assertRaisesRegex(InspectionError, "duplicate applicable setting"):
            self.inspect(f"[all]\n{overlay}\n[pi5]\n{overlay}\n", model="pi5")

    def test_pi3_requires_common_settings_but_never_dwc2(self):
        result, _ = self.inspect(
            "[pi3]\n" + "\n".join(COMMON_REQUIRED_SETTINGS)
            + "\n[all]\ndtoverlay=dwc2,dr_mode=peripheral\n",
            model="pi3",
            device_tree_model="Raspberry Pi 3 Model B Rev 1.2",
        )
        self.assertEqual(result.missing, [])
        self.assertEqual(tuple(result.present), COMMON_REQUIRED_SETTINGS)

    def test_pi3_model_b_ignores_pi3_plus_section_and_preserves_sections(self):
        original = (
            "[cm4]\ndtparam=i2c_arm=off\n"
            "[cm5]\ndtparam=i2c_arm=off\n"
            "[pi5]\ndtoverlay=rotary-encoder,pin_a=7,pin_b=8\n"
            "[pi3+]\ndtparam=i2c_arm=on\n"
            "[all]\n"
        )
        result, config = self.inspect(
            original,
            model="pi3",
            device_tree_model="Raspberry Pi 3 Model B Rev 1.2",
        )
        self.assertEqual(result.missing, list(COMMON_REQUIRED_SETTINGS))
        self.assertEqual(config.read_text(encoding="utf-8"), original)

    def test_pi3_model_b_plus_accepts_pi3_plus_section(self):
        result, _ = self.inspect(
            "[pi3+]\n" + "\n".join(COMMON_REQUIRED_SETTINGS) + "\n",
            model="pi3",
            device_tree_model="Raspberry Pi 3 Model B Plus Rev 1.3",
        )
        self.assertEqual(result.missing, [])

    def test_pi3_reinstall_has_no_duplicates_and_keeps_other_sections(self):
        original = "[cm4]\nfoo=1\n[cm5]\nfoo=2\n[pi5]\nfoo=3\n[all]\n"
        first, config = self.inspect(
            original,
            model="pi3",
            device_tree_model="Raspberry Pi 3 Model B Rev 1.2",
        )
        with config.open("a", encoding="utf-8") as output:
            output.write("\n[all]\n" + "\n".join(first.missing) + "\n")
        second = ConfigInspector(
            config,
            model="pi3",
            device_tree_model="Raspberry Pi 3 Model B Rev 1.2",
        ).inspect()
        self.assertEqual(second.missing, [])
        final_text = config.read_text(encoding="utf-8")
        self.assertTrue(final_text.startswith(original))
        for setting in COMMON_REQUIRED_SETTINGS:
            self.assertEqual(final_text.count(setting), 1)
        self.assertNotIn("dtoverlay=dwc2,dr_mode=host", final_text)

    def test_device_tree_model_must_match_selected_model(self):
        with self.assertRaisesRegex(InspectionError, "does not match"):
            self.inspect(
                "[all]\n",
                model="pi3",
                device_tree_model="Raspberry Pi 4 Model B Rev 1.5",
            )


if __name__ == "__main__":
    unittest.main()
