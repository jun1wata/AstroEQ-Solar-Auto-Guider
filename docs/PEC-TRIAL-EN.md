# RA PEC Trial Feature

The service installed by the installer starts with `--pec-mode active`. The default for manual startup is `off`.
With `--pec-mode shadow`, predictions are logged only; predictive correction and RA return-to-target control are not applied.
Before moving the motors, check the solar observation filters, equipment clearance throughout the range of motion, and cable slack.

- AstroEQ: The worm period is calculated from RA-axis `a1` (steps per axis revolution) and `s1` (steps per worm revolution). At the solar tracking rate, the period is 86400 × s1 / a1 seconds.
- For a 180-tooth equivalent, the period is 480 seconds. Add 25% of the predicted component to the normal RA correction in the first cycle, 35% in the second, and 50% in the third. If validation fails, disable prediction and relearn while continuing normal corrections.
- If the measured RA error remains at or above 15 arcseconds, prioritize return-to-target corrections. Clear this condition when the error drops below 8 arcseconds. If there is no improvement for three consecutive corrections, display a warning in the upper-right corner of the OLED and record it in the log. Guiding corrections continue.
- Automatic worm-period retrieval for Sky-Watcher mounts has not been implemented.

## Hardware Verification
1. Record conventional guiding before the change and guiding with the trial version, using the same mount, equipment, sensitivity, and correction interval.
2. Verify the guiding start time, a1 and s1, calculated period, transitions between PEC stages 1/2/3, and restoration of the previous settings.
3. After learning is complete, record at least three cycles each with conventional guiding and the PEC version. Compare the worm-period component measured through the main telescope, overall RMS error, maximum residual error, and short-period fluctuations.

Log events: PEC_MODEL, PEC_APPLY_PLAN, RA_GUARD_ENTER, RA_GUARD_WARN, RA_GUARD_EXIT, RA_GUARD_PULSE.

## Next-Version Specification: Sky-Watcher RA Periodic Error Correction (PE Correction / PEC)

The following table lists the mounts targeted for PE correction in the next version. The target is the RA axis in equatorial mode. This is not a compatibility table for the current trial version; PE correction must be verified separately on actual hardware for each model.

| Target Model / Series | Model Code in Motor Controller Response | RA Worm Wheel | Nominal Period at Solar Tracking Rate |
|---|---|---:|---:|
| EQ3 GOTO / GOTO-W | 0x03 | 130 teeth | 664.6 s |
| AZ-EQ5 GT | 0x06 | 135 teeth | 640 s |
| AZ-GTi (equatorial mode) | 0xA5 | 144-tooth equivalent (calculated from EQMOD settings) | 600 s |
| EQ5 GOTO / GOTO-W | 0x02, 0x31 | 144 teeth | 600 s |
| Star Adventurer GTi | 0x0C | 180 teeth | 480 s |
| EQ6 Pro SynScan / NEQ6 Pro SynScan (older models) | 0x00, 0x24 (EQ6 series) | 180 teeth | 480 s |
| EQ6-R | 0x23 | 180 teeth | 480 s |
| AZ-EQ6 Pro | 0x05, 0x22 | 180 teeth | 480 s |
| CQ350 Pro | 0x25 | 308 teeth | 280.5 s |

- On initial connection, query the motor controller board using `:e1`. Do not identify the mount by the firmware version number alone. Use the model code to identify the model series; it does not establish accessory differences or the mounting mode.
- Continue to read the RA and DEC counts per axis revolution (CPR) from the connected mount. Do not substitute fixed CPR values. Use the model-specific nominal worm period as the initial value only when the model code and actual CPR match a verified combination.
- Nominal periods are calculated at the solar tracking rate, assuming 86,400 seconds per axis revolution. They are not measured periods. The phase is learned from guiding data.
- For unsupported or unknown models, unverified or mismatched CPR, or failed learning validation, disable only predictive correction and continue conventional autoguiding. HEQ5-R Pro, EQM-35 Pro, and the EQ8 series (EQ8 GOTO, EQ8-R Pro, EQ8-RH Pro) are excluded from the next version's PE correction targets. The AstroEQ period retrieval method, RA 15/8-arcsecond control, and RA WARN remain unchanged.
- Connection, GoTo, and conventional autoguiding were verified on an actual AZ-GTi on December 22, 2026. This is distinct from hardware verification of predictive PE correction.

References: [INDI EQMod motor controller model code table](https://github.com/indilib/indi-3rdparty/blob/master/indi-eqmod/skywatcher.cpp#L484-L575), [EQMOD tooth counts and gear settings](https://eq-mod.sourceforge.net/prerequisites.html), [Star Adventurer GTi](https://www.skywatcher.jp/product/equatorial_pedestal/staradventure.html), [CQ350 Pro](https://www.skywatcher.com/product/cq350/).
