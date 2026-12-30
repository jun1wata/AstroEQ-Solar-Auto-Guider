#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
AstroEQ 太陽GoTo
OpenAstro不使用 / USB直接通信

初期姿勢:
  望遠鏡 NCP方向
  ウエイト軸 鉛直下方向

既存のastroeq_sun_position.pyを再利用する。
"""

import argparse
from dataclasses import dataclass
from pathlib import Path
import json
import re
import subprocess
import sys
import time
import serial
from astroeq_guide_socket import (GuideSocket, MountSafetyFault, MotorCommandUncertain,
                                 ReadRetriesExhausted, READ_ATTEMPTS, READ_RETRY_DELAY,
                                 SERIAL_IO_TIMEOUT, relative_goto_setup_commands)
from serial.tools import list_ports

from astroeq_sun_position import (
    get_gps, julian_date, sun_coordinates,
    local_sidereal_time, horizontal_coordinates,
    wrap180
)

BAUD = 9600
TIMEOUT = 1800

# VID/PID selects adapters only, never the attached mount.
MOUNT_USB_IDS = {(0x2341, 0x0042), (0x1A86, 0x7523), (0x0403, 0x6001)}
# AstroEQ encodes firmware as a little-endian number, unlike Sky-Watcher.
ASTROEQ_FIRMWARE = {"340300": "AstroEQ V8.20", "3D0300": "AstroEQ V8.29"}
VALIDATED_SKYWATCHER_PAIR = ("0324A5", "0324A5")
# Display labels only (INDI SkywatcherAPI::MountType). Never gate motion by name.
SKYWATCHER_MODEL_NAMES = {
    0x00: "EQ6", 0x01: "HEQ5", 0x02: "EQ5", 0x03: "EQ3", 0x04: "EQ8",
    0x05: "AZ-EQ6", 0x06: "AZ-EQ5", 0x20: "EQ8-R Pro", 0x22: "AZ-EQ6 Pro",
    0x31: "EQ5 Pro", 0x44: "Wave 100i", 0x45: "Wave 150i", 0xA5: "AZ-GTi",
}


def skywatcher_display_info(mount):
    major_ra, minor_ra, code = bytes.fromhex(mount.firmware)
    major_dec, minor_dec, _ = bytes.fromhex(mount.firmware_dec)
    return {
        'kind': 'skywatcher',
        'name': SKYWATCHER_MODEL_NAMES.get(code, 'Unknown'),
        'code': f'{code:02X}',
        'ra': f'V{major_ra}.{minor_ra:02d}',
        'dec': f'V{major_dec}.{minor_dec:02d}',
    }


def mount_display_info(mount):
    if mount.kind == 'skywatcher':
        return skywatcher_display_info(mount)
    ver = int.from_bytes(bytes.fromhex(mount.firmware), 'little')
    return {
        'kind': 'astroeq',
        'fw': f'V{ver // 100}.{ver % 100:02d}',
        'ra_steps': mount.cpr[0] / (360 * 3600),
        'dec_steps': mount.cpr[1] / (360 * 3600),
    }


def classify_mount_protocol(ra, dec):
    if ra == dec and ra in ASTROEQ_FIRMWARE:
        return ("astroeq", ASTROEQ_FIRMWARE[ra])
    if not all(re.fullmatch(r"[0-9A-F]{6}", v) for v in (ra, dec)):
        raise RuntimeError(f"Invalid motor board response: RA={ra} DEC={dec}")
    maj1, ver1, code1 = bytes.fromhex(ra)
    maj2, ver2, code2 = bytes.fromhex(dec)
    # Same type code, not necessarily the same firmware revision on both axes.
    if (code1 != code2 or code1 == 0xFF
            or not all(1 <= m <= 0x1F for m in (maj1, maj2))
            or not all(v <= 99 for v in (ver1, ver2))):
        raise RuntimeError(f"Unrecognized motor protocol: RA={ra} DEC={dec}")
    # AZ-only pointings are not interchangeable with RA/DEC. Mixed-mode units
    # outside those families still require physical EQ/Home confirmation.
    if 0x80 <= code1 <= 0xA0:
        raise MountReadOnly(f"Sky-Watcher {code1:02X}: Alt-Az not supported")
    return ("skywatcher", f"Sky-Watcher motor protocol {code1:02X} (RA {maj1}.{ver1:02d}, DEC {maj2}.{ver2:02d})")


@dataclass(frozen=True)
class MountInfo:
    firmware: str
    label: str
    cpr: tuple[int, int]
    timer_hz: tuple[int, int]

    firmware_dec: str
    kind: str
    azgti_dual_mode: bool | None = None

    @property
    def motion_supported(self):
        return self.kind == "skywatcher" or self.firmware == "340300"

    @property
    def needs_extra_read_checks(self):
        return self.kind == "skywatcher" and (
            self.firmware, self.firmware_dec) != VALIDATED_SKYWATCHER_PAIR

    def with_mount_directions(self, args):
        """Keep AstroEQ and Sky-Watcher mappings separate."""
        values = vars(args).copy()
        if self.kind == "skywatcher":
            if self.firmware.endswith("A5"):
                if self.azgti_dual_mode is None:
                    raise MountReadOnly("AZ-GTi: AZ/EQ capability not confirmed")
                # AZ-GTi Right Arm Dual Mode flips the physical DEC mapping.
                values.update(ra_west_dir=0, dec_south_dir=int(self.azgti_dual_mode))
            else:
                values.update(ra_west_dir=0, dec_south_dir=0)
        return argparse.Namespace(**values)


class MountReadOnly(RuntimeError):
    """Identified controller, but movement is not enabled in this preview."""


def find_astroeq_port(override=None):
    """USB順序に依存せず、赤道儀候補を1台だけ選ぶ。"""
    devices = list(list_ports.comports())
    if override:
        # 明示指定は接続中のシリアルポートに一致する場合だけ許可。
        from pathlib import Path
        import os
        path = os.path.realpath(override)
        matches = [p for p in devices if os.path.realpath(p.device) == path]
        if len(matches) != 1:
            raise RuntimeError(f"指定されたUSBシリアルポートが見つかりません: {override}")
        p = matches[0]
        if (p.vid, p.pid) == (0x1546, 0x01A7):
            raise RuntimeError("GPS受信機をAstroEQとして指定できません")
    else:
        matches = [p for p in devices if (p.vid, p.pid) in MOUNT_USB_IDS]
        if len(matches) != 1:
            raise RuntimeError(
                f"赤道儀候補が{len(matches)}台です（1台必要）。"
                " USB識別子が異なる個体は --astroeq-port で指定してください"
            )
        p = matches[0]
    print(f"赤道儀候補: {p.device} VID:PID={p.vid:04X}:{p.pid:04X} "
          f"SER={p.serial_number or 'なし'}", flush=True)
    # 現在の実デバイス名を使う。毎回検出するためttyACM番号の変化にも対応。
    return p.device


def read_azgti_dual_mode(ser):
    """Read the AZ/EQ support bit on both axes, without changing motor settings."""
    # Extended Inquire, Status EX (ID 0x000001, transmitted little endian).
    ra = read24(ser, "q1010000")
    dec = read24(ser, "q2010000")
    if 0xFFFFFF in (ra, dec):
        raise MountReadOnly("AZ-GTi: invalid AZ/EQ capability response")
    ra_dual, dec_dual = bool(ra & 0x08), bool(dec & 0x08)
    if ra_dual != dec_dual:
        raise MountReadOnly("AZ-GTi: RA/DEC AZ/EQ capability mismatch")
    label = "AZ/EQ RIGHT ARM" if ra_dual else "STANDARD"
    print(f"AZ-GTi firmware mode: {label} (q1={hex24(ra)}, q2={hex24(dec)})", flush=True)
    return ra_dual


def read_mount_info(ser):
    """Probe both axes before any movement; parameters come only from the mount."""
    fw_ra, fw_dec = send(ser, "e1").upper(), send(ser, "e2").upper()
    kind, label = classify_mount_protocol(fw_ra, fw_dec)
    cpr = read24(ser, "a1"), read24(ser, "a2")
    timer_hz = read24(ser, "b1"), read24(ser, "b2")
    if not all(1000 <= v <= 0xFFFFFF for v in cpr):
        raise RuntimeError(f"CPRが不正: RA={cpr[0]} DEC={cpr[1]}")
    if not all(1 <= v <= 0xFFFFFF for v in timer_hz):
        raise RuntimeError(f"タイマー情報が不正: RA={timer_hz[0]} DEC={timer_hz[1]}")
    print(f"Mount: {label} (e1={fw_ra}, e2={fw_dec})", flush=True)
    print(f"RA CPR={cpr[0]} DEC CPR={cpr[1]} "
          f"RA timer={timer_hz[0]} DEC timer={timer_hz[1]}", flush=True)
    azgti_dual_mode = None
    if kind == "skywatcher" and fw_ra.endswith("A5"):
        azgti_dual_mode = read_azgti_dual_mode(ser)
    result = MountInfo(fw_ra, label, cpr, timer_hz, fw_dec, kind, azgti_dual_mode)
    if result.needs_extra_read_checks:
        for axis in (1, 2):
            send(ser, f"f{axis}")       # Verify a three-digit status response.
            read24(ser, f"j{axis}")    # Also require a readable position on both axes.
    return result


def open_startup_controller(port, *, require_motion=True):
    """Open in the sole serial owner; close on any probe failure."""
    ser = serial.Serial(port, BAUD, timeout=SERIAL_IO_TIMEOUT, write_timeout=SERIAL_IO_TIMEOUT)
    try:
        time.sleep(2)  # USBオープン後のコントローラー初期化待ち。
        info = read_mount_info(ser)
        if require_motion and not info.motion_supported:
            raise MountReadOnly(f"{info.label}: 読み取り専用（駆動は未対応）")
        return ser, info
    except BaseException:
        ser.close()
        raise


def check_startup_controller(override):
    try:
        port = find_astroeq_port(override)
    except (OSError, RuntimeError) as exc:
        print(f'赤道儀起動確認: {exc}', flush=True)
        return None, 'ASTRO_MISSING', None
    try:
        controller, info = open_startup_controller(port)
        controller.close()
    except MountReadOnly as exc:
        print(f'赤道儀起動確認: {exc}', flush=True)
        return None, 'ASTRO_READ_ONLY', None
    except (OSError, RuntimeError) as exc:
        print(f'赤道儀起動確認: {exc}', flush=True)
        return None, 'ASTRO_NO_RESPONSE', None
    return port, 'READY', info


def startup_ready_mode(astro_mode, camera_present):
    """GPS・高度が有効な場合の表示。未確認の機器より先にAstroEQの原因を出す。"""
    if astro_mode != 'READY':
        return astro_mode
    return 'READY' if camera_present else 'CAMERA_MISSING'


def startup_camera_present():
    # 起動UIと同じV4L2ノードを確認するだけで、デバイスは開かない。
    return Path('/dev/video0').exists()



def hex24(value):
    """整数をAstroEQの24bit形式に変換。"""
    if not 0 <= value <= 0xFFFFFF:
        raise ValueError("移動カウント範囲外")
    return value.to_bytes(3, "little").hex().upper()


READ_FORMATS = {f'{prefix}{axis}': re.compile(r'[0-9A-Fa-f]{3}' if prefix == 'f' else r'[0-9A-Fa-f]{6}')
                for prefix in 'fjeabs'
                for axis in (1, 2)}
# Only defined, read-only Extended Inquire Status EX commands may be retried.
READ_FORMATS.update({f'q{axis}010000': re.compile(r'[0-9A-Fa-f]{6}')
                     for axis in (1, 2)})


def _send_once(ser, cmd):
    # 応答にはコマンドIDがない。所有者が1要求ずつ処理し、送信直前に残留受信を破棄する。
    ser.reset_input_buffer()
    packet = f":{cmd}\r".encode("ascii")
    if ser.write(packet) != len(packet):
        raise TimeoutError('送信データが途中で途切れました')
    # 完全なwriteの後は応答を待つ。OSの無期限な送信ドレインは挟まない。

    response = ser.read_until(b"\r")
    if not cmd.startswith(("f", "j")):
        print(f"TX={cmd} RX={response!r}", flush=True)
    if not response:
        raise TimeoutError('応答なし（受信タイムアウト）')
    if not response.startswith(b"=") or not response.endswith(b"\r"):
        raise ValueError(f"不正応答 {response!r}")
    return response[1:-1].decode("ascii")


def send(ser, cmd):
    """許可リストの読み取りだけを再試行し、駆動指令は1度だけ送る。"""
    pattern = READ_FORMATS.get(cmd)
    if pattern is None:
        try:
            if _send_once(ser, cmd) != "":
                raise ValueError("unexpected acknowledgement payload")
            return ""
        except (OSError, ValueError) as exc:
            # 応答が失われても命令は到達している可能性がある。送信側で再実行しない。
            raise MotorCommandUncertain(cmd, exc) from exc

    # 回数はこの読み取り要求に限る。成功後の別の読み取りは常に1回目から始まる。
    for attempt in range(1, READ_ATTEMPTS + 1):
        if attempt > 1:
            time.sleep(READ_RETRY_DELAY)
            print(f'AstroEQ通信再試行: {cmd} ({attempt}/{READ_ATTEMPTS})', flush=True)
        try:
            value = _send_once(ser, cmd)
            if not pattern.fullmatch(value):
                raise ValueError(f'応答の桁数または文字が不正: {value!r}')
        except (OSError, ValueError) as exc:
            print(f'AstroEQ通信警告: {cmd} {exc} ({attempt}/{READ_ATTEMPTS})', flush=True)
            if attempt == READ_ATTEMPTS:
                print(f'AstroEQ通信エラー: {cmd} 連続{READ_ATTEMPTS}回失敗', flush=True)
                raise ReadRetriesExhausted(f'{cmd}: 連続{READ_ATTEMPTS}回失敗') from exc
        else:
            if attempt > 1:
                # 遅延した同じ読み取りの応答が残る可能性がある。次コマンドまで
                # 回線を空け、その送信直前のバッファ破棄で残留応答を取り除く。
                time.sleep(READ_RETRY_DELAY)
                print(f'AstroEQ通信復帰: {cmd} 正常応答={value}。処理を継続', flush=True)
            return value


def read24(ser, cmd):
    value = send(ser, cmd)
    if len(value) != 6:
        raise RuntimeError(f"24bit応答異常: {cmd}")
    return int.from_bytes(bytes.fromhex(value), "little")


def status_stopped(value):
    """初期化済み・停止状態か確認。"""
    return (
        len(value) == 3
        and value[1] == "0"
        and value[2] == "1"
    )


def prepare_axis(ser, axis, *, mount_kind="astroeq"):
    """必要に応じて軸を初期化する。"""
    status = send(ser, f"f{axis}")

    if status == "100" or (mount_kind in ("skywatcher", "az_gti") and status == "000"):
        send(ser, f"F{axis}")
        status = send(ser, f"f{axis}")

    if not status_stopped(status):
        raise RuntimeError(
            f"軸{axis}が停止状態ではありません: {status}"
        )


def stop_both(ser, *, uncertain_stop=None):
    """各軸へ停止を一度だけ要求し、応答の有無と停止の確認を区別する。"""
    for axis in (1, 2):
        cmd = f'K{axis}'
        if cmd == uncertain_stop:
            # 直前の停止要求の応答が欠落した軸は再送せず、状態の読み取りで確認する。
            continue
        try:
            send(ser, cmd)
            print(f"軸{axis} 停止指令送信", flush=True)
        except Exception as e:
            print(f"軸{axis} 停止指令失敗: {e}", flush=True)
    try:
        wait_axes_stopped(ser, timeout=2)
    except Exception as exc:
        print(f'!!! 両軸の停止確認不能: {exc}。停止指令の実行・物理停止は保証できません', flush=True)
        return False
    print('両軸の停止状態を確認', flush=True)
    return True



def fine_goto_axis(ser, axis, before, target_delta, ra_cpr, dec_cpr, *, mount_kind="astroeq"):
    """
    高速GoTo後の残量を低速GoToで補正する。

    target_delta:
      開始カウンターを基準とした符号付き目標移動量。
      方向0 = 正、方向1 = 負。

    最大2回補正し、残差10カウント以内で成功とする。
    """
    cpr = ra_cpr if axis == 1 else dec_cpr

    for attempt in range(2):
        current = read24(ser, f"j{axis}")

        moved = (
            (current - before + 0x800000)
            % 0x1000000
        ) - 0x800000

        remaining = target_delta - moved

        print(
            f"軸{axis} 補正{attempt + 1}: "
            f"残り={remaining} counts, "
            f"{remaining * 360 / cpr:+.6f}度",
            flush=True
        )

        if abs(remaining) <= 10:
            return

        if abs(remaining) > 0x7FFFFF:
            raise RuntimeError("補正移動量が大きすぎます")

        status = send(ser, f"f{axis}")
        if not status_stopped(status):
            raise RuntimeError(
                f"軸{axis}が停止していません: {status}"
            )

        direction = 0 if remaining > 0 else 1

        # 低速GoToモードへ切り替える。
        for command in relative_goto_setup_commands(mount_kind, axis, 2, direction, abs(remaining)):
            send(ser, command)
        send(ser, f"J{axis}")

        start = time.monotonic()

        while True:
            time.sleep(0.2)
            status = send(ser, f"f{axis}")

            if status_stopped(status):
                break

            if time.monotonic() - start > 180:
                raise TimeoutError(
                    f"軸{axis}の低速補正タイムアウト"
                )

    # 最大補正回数に到達した場合も残差を再確認。
    current = read24(ser, f"j{axis}")

    moved = (
        (current - before + 0x800000)
        % 0x1000000
    ) - 0x800000

    if abs(target_delta - moved) > 10:
        raise RuntimeError(
            f"軸{axis}の低速補正が未完了"
        )


def signed24_delta(current, origin):
    """24bit位置カウンター差を符号付きで取得する。"""
    return ((current - origin + 0x800000) % 0x1000000) - 0x800000


def wait_axes_stopped(ser, timeout=15):
    """K停止指令後、両軸が本当に停止したことを確認する。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        s1 = send(ser, "f1")
        s2 = send(ser, "f2")
        if status_stopped(s1) and status_stopped(s2):
            return
        time.sleep(0.2)
    raise TimeoutError(f"両軸の停止確認失敗: RA={s1} DEC={s2}")


def start_relative_goto(ser, moves, *, mount_kind):
    """Stage all requested axes before issuing any J, without replay."""
    # Build sequences first so an invalid second axis cannot leave the first staged.
    plan = [(axis, relative_goto_setup_commands(mount_kind, axis, 0, direction, count))
            for axis, count, direction in moves if count]
    for _, setup in plan:
        for command in setup:
            send(ser, command)
    for axis, _ in plan:
        send(ser, f"J{axis}")


def goto_home(ser, home_ra, home_dec, ra_cpr, dec_cpr, *, mount_kind="astroeq"):
    """現在のカウンター位置から、起動時に記録したホームへ復帰する。"""
    # 停止が確認できない限り次のGoToは発行しない。
    wait_axes_stopped(ser)
    now_ra = read24(ser, "j1")
    now_dec = read24(ser, "j2")
    target_ra = signed24_delta(home_ra, now_ra)
    target_dec = signed24_delta(home_dec, now_dec)

    print("\n===== GoTo Home =====", flush=True)
    print(f"ホーム RA={home_ra} DEC={home_dec}", flush=True)
    print(f"現在値 RA={now_ra} DEC={now_dec}", flush=True)
    print(f"復帰量 RA={target_ra:+d} DEC={target_dec:+d}", flush=True)

    if any(abs(move) >= 0x800000 for move in (target_ra, target_dec)):
        raise RuntimeError("ホーム復帰量が24bit安全範囲外")
    moves = [(axis, abs(move), 0 if move > 0 else 1)
             for axis, move in ((1, target_ra), (2, target_dec)) if abs(move) > 10]
    start_relative_goto(ser, moves, mount_kind=mount_kind)

    start = time.monotonic()
    last_report = -5.0
    while True:
        s1, s2 = send(ser, "f1"), send(ser, "f2")
        if status_stopped(s1) and status_stopped(s2):
            break
        elapsed = time.monotonic() - start
        if elapsed - last_report >= 5:
            print(f"Home {elapsed:.0f}s RA={s1} DEC={s2}", flush=True)
            last_report = elapsed
        if elapsed > 180:
            raise TimeoutError("GoTo Home高速移動タイムアウト")
        time.sleep(0.2)

    # 高速GoTo終了の位置残差を、検証済みの低速GoToで補正する。
    if abs(target_ra) > 10:
        fine_goto_axis(ser, 1, now_ra, target_ra, ra_cpr, dec_cpr, mount_kind=mount_kind)
    if abs(target_dec) > 10:
        fine_goto_axis(ser, 2, now_dec, target_dec, ra_cpr, dec_cpr, mount_kind=mount_kind)

    # 追尾が止まっていても、カウンターを最終確認する。
    wait_axes_stopped(ser)
    err_ra = signed24_delta(read24(ser, "j1"), home_ra)
    err_dec = signed24_delta(read24(ser, "j2"), home_dec)
    print(f"ホーム残差 RA={err_ra:+d} DEC={err_dec:+d}", flush=True)
    if abs(err_ra) > 10 or abs(err_dec) > 10:
        raise RuntimeError("GoTo Home: ホーム残差が10カウントを超えました")
    print("GoTo Home完了・両軸停止・LED2消灯", flush=True)


class SunBelowHorizon(RuntimeError):
    pass


def calculate_target(args, ra_cpr, dec_cpr, *, gps_fix=None, mount_kind="astroeq"):
    """SW1押下時のGPS測位値を使用し、従来のGoTo計算を実行する。"""
    # GPSから現在の時刻と観測地を取得する。
    utc, lat, lon = get_gps() if gps_fix is None else gps_fix
    jd = julian_date(utc)

    ra, dec = sun_coordinates(jd)
    lst = local_sidereal_time(jd, lon)
    ha = wrap180(lst - ra)

    altitude, azimuth = horizontal_coordinates(lat, dec, ha)

    # NCP・ウエイト鉛直下ホームからの移動角度。
    # NCPホーム・ウエイト鉛直下をRA時角-90度とする
    # DEC方向1で東側を向く実機配置に対応
    # 太陽の時角により、子午線の東西を判定する。
    # HA < 0 : 子午線の東側
    # HA >= 0: 子午線上または西側
    #
    # ホーム姿勢:
    # 望遠鏡はNCP方向、ウエイト軸は鉛直下。
    #
    # 子午線通過後はRA/DECの両方を反対側に回す。

    if ha < 0.0:
        ra_angle = ha + 90.0
        dec_angle = 90.0 - dec
        pier_mode = "MERIDIAN_EAST"
    else:
        ra_angle = ha - 90.0
        dec_angle = -(90.0 - dec)
        pier_mode = "MERIDIAN_WEST"

    ra_steps = round(abs(ra_angle) * ra_cpr / 360.0)
    dec_steps = round(abs(dec_angle) * dec_cpr / 360.0)

    # 既存の符号付き24bit差・低速位置補正で一意に扱える範囲に限定。
    # これを越える構成は無理に動かさず、実機別の座標管理を要する。
    if ra_steps >= 0x800000 or dec_steps >= 0x800000:
        raise RuntimeError(
            f"GoTo移動量が24bit安全範囲外: RA={ra_steps} DEC={dec_steps}"
        )

    print("\n===== 太陽座標 =====")
    print("UTC:", utc.isoformat())
    print(f"緯度: {lat:.8f}°")
    print(f"経度: {lon:.8f}°")
    print(f"太陽RA : {ra / 15:.8f} h ({ra:.8f}°)")
    print(f"太陽DEC: {dec:+.8f}°")
    print(f"太陽時角: {ha:+.8f}°")
    print(f"高度: {altitude:+.6f}°")
    print(f"方位角: {azimuth:.6f}°")

    print("\n===== NCPホームからの移動 =====")
    print(f"RA移動角 : {ra_angle:+.8f}°")
    print(f"DEC移動角: {dec_angle:+.8f}°")
    print(f"RAカウント : {ra_steps}")
    print(f"DECカウント: {dec_steps}")

    if args.ra_west_dir is None or args.dec_south_dir is None:
        print("\n方向対応未設定：計算のみで終了")
        print("AstroEQへの駆動指令は送りません。")
        return

    # 正の時角は西、負の時角は東。
    ra_dir = (
        args.ra_west_dir if ra_angle >= 0
        else 1 - args.ra_west_dir
    )

    # DECはNCPから赤緯を減少させる方向。
    dec_dir = (
        args.dec_south_dir if dec_angle >= 0
        else 1 - args.dec_south_dir
    )

    print("導入経路:", pier_mode)
    print("\n===== 赤道儀GoToコマンド =====")
    for axis, label, count, direction in ((1, "RA", ra_steps, ra_dir), (2, "DEC", dec_steps, dec_dir)):
        commands = (*relative_goto_setup_commands(mount_kind, axis, 0, direction, count), f"J{axis}") if count else ()
        print(f"{label}: {' '.join(commands) if commands else '移動なし'}")

    if not args.execute:
        print("\n計算・コマンド生成のみ。駆動なし。")
        return

    if altitude <= 0.0 and not args.allow_below_horizon:
        raise SunBelowHorizon("太陽が水平線以下のためGoToを禁止します")
    return ra_steps, dec_steps, ra_dir, dec_dir


def sun_above_horizon(utc, lat, lon):
    """GPS由来の時刻・位置で太陽の幾何学的高度を求める。"""
    jd = julian_date(utc)
    ra, dec = sun_coordinates(jd)
    ha = wrap180(local_sidereal_time(jd, lon) - ra)
    altitude, _ = horizontal_coordinates(lat, dec, ha)
    return altitude


def wait_for_rotary_confirmation(show_fix):
    """A separate process owns GPIO13; closing it cannot reset our LEDs."""
    worker_path = Path(__file__).with_name('asag_gps_rotary.py')
    with subprocess.Popen([sys.executable, '-u', str(worker_path)],
                          stdout=subprocess.PIPE, text=True) as worker:
        try:
            if worker.stdout.readline().strip() != 'ROTARY_READY':
                raise RuntimeError('GPS rotary worker failed to acquire GPIO13')
            show_fix()
            if worker.stdout.readline().strip() != 'ROTARY_CONFIRMED' or worker.wait() != 0:
                raise RuntimeError('GPS rotary worker did not confirm')
        finally:
            if worker.poll() is None:
                worker.terminate()
                try:
                    worker.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    worker.kill()
                    worker.wait()


def read_pe_metadata(ser, info):
    from asag_pe_shadow import worm_parameters
    if info.kind != "astroeq":
        return None
    try:
        data = worm_parameters(info.cpr[0], read24(ser, "s1"))
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"PEC unavailable: {exc}", flush=True)
        return None
    print(f"PEC mount data: {data}", flush=True)
    return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--pec-read', action='store_true')
    parser.add_argument("--execute", action="store_true")
    parser.add_argument(
        "--allow-below-horizon", action="store_true",
        help="試験用: GPS測位が有効なら太陽高度0度以下でもGoToを許可",
    )
    parser.add_argument(
        "--astroeq-port", default=None,
        help="USB識別子が異なるAstroEQのポートを明示指定（例: /dev/serial/by-id/...）",
    )
    parser.add_argument("--inspect-controller", action="store_true",
                        help="AstroEQ情報を取得して終了。モーター駆動なし")
    parser.add_argument("--ra-west-dir", type=int, choices=(0, 1))
    parser.add_argument("--dec-south-dir", type=int, choices=(0, 1))
    parser.add_argument("--guide-bridge", action="store_true", help="追尾時のみローカルガイド要求を受信")
    parser.add_argument("--confirm-gps", action="store_true", help="Show GPS data and wait for rotary SW at startup")
    parser.add_argument("--guide-fraction", type=float, default=0.95)
    args = parser.parse_args()
    if not 0.25 <= args.guide_fraction <= 0.95:
        parser.error("guide-fraction 0.25～0.95")

    if args.execute and (args.ra_west_dir is None or args.dec_south_dir is None):
        parser.error("--executeには両軸の方向指定が必要です")

    if args.inspect_controller or not args.execute:
        # 計算モードもUSB実機のCPRを使う。読み取りのみ（USBオープンで
        # Arduinoはリセットされ得る）。実行中の赤道儀には接続しない。
        port = find_astroeq_port(args.astroeq_port)
        controller, info = open_startup_controller(port, require_motion=not args.inspect_controller)
        with controller:
            if args.pec_read:
                read_pe_metadata(controller, info)
            if not args.inspect_controller:
                calculate_target(info.with_mount_directions(args), *info.cpr, mount_kind=info.kind)
        return

    from gpiozero import LED, Button

    with LED(21) as led1, Button(22, pull_up=True, bounce_time=0.05) as sw1:
        led1.off()
        print("GPS・太陽高度・AstroEQ・カメラ確認中。全条件成立時にLED1を点灯します", flush=True)
        print("望遠鏡NCP方向・ウエイト軸鉛直下にセットしてください", flush=True)
        startup_mode = None
        gps_confirmed = not args.confirm_gps
        confirmed_mount = None  # Keep across successful HOME cycles; re-probe before READY.

        def startup_status(mode):
            nonlocal startup_mode
            if mode != startup_mode:
                # GPIOとOLEDに別々の判定を持たせない。非READY時は通知の前に消灯し、
                # 通知の未受信や描画遅延をLED点灯条件へ逆流させない。
                if mode == 'READY':
                    led1.on()
                else:
                    led1.off()
                startup_mode = mode
                # 状態通知は標準出力へ送るだけ。OLEDのI2C通信は別プロセスに任せる。
                print(f'STARTUP_STATE={mode}', flush=True)

        def gps_startup_status(mode):
            # 既知のUSB GPSが見えるがgpsdに未登録の場合は、未接続と区別する。
            if mode == 'GPS_MISSING' and any((p.vid, p.pid) == (0x1546, 0x01A7)
                                             for p in list_ports.comports()):
                mode = 'GPS_WAIT'
            startup_status(mode)

        # ホーム復帰成功時はここに戻り、新しいGPS測位結果でLED1を更新する。
        # SW1は一度離されてから押された場合のみ受け付ける。
        while True:
            # SW1押しっぱなし起動は無効にする。必ず一度離してから押す。
            sw1_armed = not sw1.is_pressed
            next_check = 0.0
            permitted = False
            last_gps_fix = None
            last_altitude = None
            verified_port = None
            astro_mode = 'PLEASE_WAIT'
            next_astro_check = 0.0
            startup_status('GPS_WAIT')
            while True:
                was_ready = startup_mode == 'READY'
                now = time.monotonic()
                if now >= next_check:
                    # GPSフィックスの有無を更新し、太陽の地平線上/下を判定。
                    # get_gps() が測位待ちになる間はSW1は処理されない。
                    try:
                        fix = get_gps(timeout=4.0, report_status=gps_startup_status,
                                      include_altitude=not gps_confirmed)
                        utc, lat, lon = fix[:3]
                        if not gps_confirmed:
                            def show_fix():
                                print('GPS_STARTUP_FIX=' + json.dumps({
                                    'lat': lat, 'lon': lon, 'alt_m': fix[3],
                                    'utc': utc.isoformat(),
                                    'local': utc.astimezone().isoformat(),
                                }, allow_nan=False), flush=True)
                                startup_status('GPS_CONFIRM')

                            wait_for_rotary_confirmation(show_fix)
                            gps_confirmed = True
                            sw1_armed = False
                            startup_status('PLEASE_WAIT')
                            print('GPS confirmed by rotary; refreshing GPS before GoTo standby', flush=True)
                            continue
                        if last_gps_fix is None:
                            print(f'GPS測位完了: UTC={utc.isoformat()} lat={lat:.6f} lon={lon:.6f}', flush=True)
                        last_gps_fix = (utc, lat, lon, time.monotonic())
                        last_altitude = sun_above_horizon(utc, lat, lon)
                        permitted = (
                            -90.0 <= lat <= 90.0
                            and -180.0 <= lon <= 180.0
                            and (last_altitude > 0.0 or args.allow_below_horizon)
                        )
                        if not permitted:
                            startup_status('SUN_LOW')
                    except Exception as exc:
                        permitted = False
                        last_gps_fix = None
                        last_altitude = None
                        if not startup_mode.startswith('GPS_'):
                            startup_status('GPS_WAIT')
                        print(f"GPS/高度更新失敗: {exc}", flush=True)

                    if last_gps_fix is None:
                        next_astro_check = 0.0
                    next_check = time.monotonic() + (15.0 if last_gps_fix is not None else 2.0)

                if last_gps_fix is not None:
                    if time.monotonic() >= next_astro_check:
                        if not startup_camera_present() and startup_mode == 'READY':
                            startup_status('CAMERA_MISSING')
                        verified_port, astro_mode, probed_info = check_startup_controller(args.astroeq_port)
                        if probed_info is None:
                            confirmed_mount = None
                        elif confirmed_mount != (verified_port, probed_info):
                            try:
                                def show_mount():
                                    print('STARTUP_MOUNT_INFO=' + json.dumps(mount_display_info(probed_info)),
                                          flush=True)
                                    startup_status('MOUNT_CONFIRM')

                                wait_for_rotary_confirmation(show_mount)
                            except (OSError, RuntimeError) as exc:
                                print(f'EQ confirmation unavailable: {exc}', flush=True)
                                verified_port, astro_mode = None, 'ASTRO_NO_RESPONSE'
                                confirmed_mount = None
                            else:
                                confirmed_mount = (verified_port, probed_info)
                                sw1_armed = False
                                next_check = next_astro_check = 0.0
                                startup_status('PLEASE_WAIT')
                                continue  # Recheck GPS, the port and the controller before READY.
                        next_astro_check = time.monotonic() + (15.0 if verified_port else 2.0)
                    # 同じ反復で再確認する場合は古いAstroEQ結果からREADYを出さない。
                    startup_status(startup_ready_mode(astro_mode, startup_camera_present())
                                   if permitted else "SUN_LOW")

                if not was_ready and sw1.is_pressed:
                    sw1_armed = False  # 確認中に押されたままのSW1を復旧時に受け付けない。
                if not sw1_armed and not sw1.is_pressed:
                    sw1_armed = True
                if sw1_armed and sw1.is_pressed:
                    if startup_mode != 'READY':
                        print(f'SW1無効: {startup_mode}', flush=True)
                        sw1_armed = False
                    else:
                        # 準備中の押下を予約しない。SW1時に接続を開き直せなければ、復旧後も再押下が必要。
                        startup_status('PLEASE_WAIT')
                        try:
                            controller, mount_info = open_startup_controller(verified_port)
                            if confirmed_mount != (verified_port, mount_info):
                                controller.close()
                                raise RuntimeError("Mount connection changed; confirm the mount again")
                            ra_cpr, dec_cpr = mount_info.cpr
                        except MountReadOnly as exc:
                            print(f'SW1無効: {exc}', flush=True)
                            startup_status('ASTRO_READ_ONLY')
                            astro_mode = 'ASTRO_READ_ONLY'
                            verified_port = None
                            next_astro_check = time.monotonic() + 2.0
                            sw1_armed = False
                        except (OSError, RuntimeError) as exc:
                            print(f'SW1起動時のAstroEQ接続失敗: {exc}', flush=True)
                            startup_status('ASTRO_NO_RESPONSE')
                            astro_mode = 'ASTRO_NO_RESPONSE'
                            verified_port = None
                            next_astro_check = time.monotonic() + 2.0
                            sw1_armed = False
                        else:
                            if not startup_camera_present():
                                controller.close()
                                startup_status('CAMERA_MISSING')
                                sw1_armed = False
                                continue
                            print("SW1押下: 太陽GoToを開始します", flush=True)
                            break
                time.sleep(0.1)

            # SW1時に確保・検証した同じポートを運転へ引き継ぐ。
            with controller as ser:
                # 移動指令前にファームウェア応答・CPR等を確認する。
                # 停止を確認してからGPSを再取得し、実機CPRで目標計算。
                mount_kind = mount_info.kind
                pe_meta = read_pe_metadata(ser, mount_info) if args.pec_read else None
                mount_args = mount_info.with_mount_directions(args)
                print(f'軸方向: RA西={mount_args.ra_west_dir} DEC南={mount_args.dec_south_dir}', flush=True)
                prepare_axis(ser, 1, mount_kind=mount_kind)
                prepare_axis(ser, 2, mount_kind=mount_kind)
                try:
                    fix = get_gps(timeout=4.0, report_status=gps_startup_status)
                except (OSError, RuntimeError, LookupError) as exc:
                    led1.off()
                    if not startup_mode.startswith('GPS_'):
                        startup_status('GPS_WAIT')
                    print(f'SW1後のGPS再確認失敗。待機へ戻ります: {exc}', flush=True)
                    continue  # 駆動指令前に接続を閉じ、復旧後も新しいSW1押下を待つ。
                try:
                    ra_steps, dec_steps, ra_dir, dec_dir = calculate_target(
                        mount_args, ra_cpr, dec_cpr, gps_fix=fix, mount_kind=mount_kind
                    )
                except SunBelowHorizon as exc:
                    led1.off()
                    startup_status('SUN_LOW')
                    print(exc, flush=True)
                    continue
                except BaseException:
                    led1.off()
                    raise

                before1 = read24(ser, "j1")
                before2 = read24(ser, "j2")

                print("RA開始位置:", before1)
                print("DEC開始位置:", before2)

                # 駆動中の例外では両軸の停止を試みる。
                motion_requested = False
                uncertain_stop = None

                try:
                    motion_requested = True  # 駆動設定指令から先は異常時に停止を確認する。
                    start_relative_goto(ser, ((1, ra_steps, ra_dir), (2, dec_steps, dec_dir)),
                                        mount_kind=mount_kind)

                    print("太陽GoTo開始", flush=True)
                    start = time.monotonic()
                    last_report = -5

                    while True:
                        time.sleep(1)

                        s1 = send(ser, "f1")
                        s2 = send(ser, "f2")

                        elapsed = time.monotonic() - start

                        if elapsed - last_report >= 5:
                            pos1 = read24(ser, "j1")
                            pos2 = read24(ser, "j2")
                            print(
                                f"{elapsed:.0f}s "
                                f"RA={s1} pos={pos1} "
                                f"DEC={s2} pos={pos2}",
                                flush=True
                            )
                            last_report = elapsed

                            if elapsed >= 20:
                                if ((ra_steps and pos1 == before1) or
                                        (dec_steps and pos2 == before2)):
                                    raise RuntimeError(
                                        "位置カウンター変化なし: 停止します"
                                    )

                        done1 = status_stopped(s1)
                        done2 = status_stopped(s2)

                        if done1 and done2:
                            break

                        if time.monotonic() - start > TIMEOUT:
                            raise TimeoutError("GoToタイムアウト")

                    # 高速GoTo後、残りを低速GoToで補正する。
                    expected1 = ra_steps * (1 if ra_dir == 0 else -1)
                    expected2 = dec_steps * (1 if dec_dir == 0 else -1)

                    if ra_steps:
                        fine_goto_axis(ser, 1, before1, expected1, ra_cpr, dec_cpr, mount_kind=mount_kind)

                    if dec_steps:
                        fine_goto_axis(ser, 2, before2, expected2, ra_cpr, dec_cpr, mount_kind=mount_kind)

                    after1 = read24(ser, "j1")
                    after2 = read24(ser, "j2")

                    def delta(after, before):
                        return (
                            (after - before + 0x800000)
                            % 0x1000000
                        ) - 0x800000

                    d1 = delta(after1, before1)
                    d2 = delta(after2, before2)

                    expected1 = ra_steps * (1 if ra_dir == 0 else -1)
                    expected2 = dec_steps * (1 if dec_dir == 0 else -1)

                    print("\n===== GoTo結果 =====")
                    print("RA移動カウント:", d1)
                    print("DEC移動カウント:", d2)
                    print("RA移動角:", d1 * 360 / ra_cpr)
                    print("DEC移動角:", d2 * 360 / dec_cpr)

                    # カウンター上の目標到達を確認する。
                    if (abs(d1 - expected1) > 10 or
                            abs(d2 - expected2) > 10):
                        raise RuntimeError(
                            "目標カウントとの差が大きすぎます"
                        )

                    print("太陽GoTo完了・両軸停止")

                    # ----------------------------------------
                    # 太陽時追尾（RA軸のみ）
                    # ----------------------------------------
                    from gpiozero import LED, Button

                    led2 = LED(20)
                    led2.off()
                    # SW2: GPIO26、GNDへ接続したプルアップ入力。
                    sw2 = Button(26, pull_up=True, bounce_time=0.05)
                    home_requested = False
                    guide_bridge = None
                    sw2_armed = not sw2.is_pressed
                    if not sw2_armed:
                        print("SW2を離すまでホーム指令を受け付けません", flush=True)

                    try:
                        # AstroEQからRA軸の設定値を取得する。
                        cpr = read24(ser, "a1")
                        freq = read24(ser, "b1")

                        # 平均太陽時追尾のステップ周期。
                        period = round(freq * 86400.0 / cpr)

                        if not 1 <= period <= 0xFFFFFF:
                            raise RuntimeError("追尾周期が不正です")

                        actual_day = cpr * period / freq

                        print("===== 太陽時追尾 =====", flush=True)
                        print("RA CPR:", cpr, flush=True)
                        print("Timer:", freq, flush=True)
                        print("周期:", period, flush=True)
                        print(
                            f"設定上のRA一周時間: "
                            f"{actual_day:.3f}秒",
                            flush=True
                        )

                        # GoTo完了後の停止状態を確認する。
                        status = send(ser, "f1")
                        if not status_stopped(status):
                            raise RuntimeError(
                                f"RA停止状態異常: {status}"
                            )

                        # RA方向0で太陽時追尾を開始する。
                        send(ser, "G110")
                        send(ser, "I1" + hex24(period))
                        send(ser, "J1")

                        # 実際に駆動中状態へ移行したことを確認。
                        tracking_ok = False
                        for _ in range(10):
                            time.sleep(0.2)
                            status = send(ser, "f1")

                            if (
                                len(status) == 3
                                and (int(status[0], 16) & 1)
                                and (int(status[1], 16) & 1)
                                and (int(status[2], 16) & 1)
                            ):
                                tracking_ok = True
                                break

                        if not tracking_ok:
                            raise RuntimeError(
                                f"RA追尾開始を確認できません: {status}"
                            )

                        # 追尾開始を確認したのでLED2点灯。
                        led2.on()
                        print(
                            "太陽時追尾開始・LED2点灯",
                            flush=True
                        )

                        # 追尾状態を継続監視する。
                        if args.guide_bridge:
                            guide_bridge = GuideSocket(fraction=args.guide_fraction,
                                                      dec_positive_dir=mount_args.dec_south_dir,
                                                      ra_positive_dir=mount_args.ra_west_dir,
                                                      manual_arcsec=4.0,
                                                      gps_fix=last_gps_fix, mount_kind=mount_kind, pe_meta=pe_meta)
                            print('GUIDE BRIDGE READY: solar GoTo owns the serial port', flush=True)
                        start_track = time.monotonic()

                        next_report = time.monotonic() + 5
                        while True:
                            time.sleep(0.1)

                            # SW2は一度離されてから押されたときのみ有効。
                            if not sw2_armed and not sw2.is_pressed:
                                sw2_armed = True
                            if sw2_armed and sw2.is_pressed:
                                home_requested = True
                                print("SW2押下：太陽追尾を停止しGoTo Homeへ", flush=True)
                                break

                            if guide_bridge is not None:
                                guide_bridge.poll(ser, send, read24, hex24, status_stopped, period)
                                if guide_bridge.fault:
                                    raise MountSafetyFault("手動微動異常: HOME位置を確認してください")

                            # 既存どおり約5秒ごとに追尾の正常状態を確認。
                            if time.monotonic() < next_report:
                                continue
                            next_report = time.monotonic() + 5
                            status = send(ser, "f1")

                            if not (
                                len(status) == 3
                                and (int(status[0], 16) & 1)
                                and (int(status[1], 16) & 1)
                                and (int(status[2], 16) & 1)
                            ):
                                raise RuntimeError(
                                    f"RA追尾状態異常: {status}"
                                )

                            elapsed = time.monotonic() - start_track
                            print(
                                f"追尾中: {elapsed:.0f}秒 "
                                f"RA状態={status}",
                                flush=True
                            )

                    except KeyboardInterrupt:
                        print(
                            "追尾終了要求を受信",
                            flush=True
                        )

                    finally:
                        if guide_bridge is not None:
                            guide_bridge.close()  # HOME中はGUIDE要求を受け付けない
                        # LEDを消灯する。
                        led2.off()
                        led2.close()
                        sw2.close()
                        print("LED2消灯", flush=True)

                    if home_requested:
                        # ホーム復帰を始める前にLED1を消灯する。
                        # GPSの有効性と太陽高度は、ホーム復帰後に再判定する。
                        led1.off()
                        print("LED1消灯：GoTo Home実行中", flush=True)
                        # 停止要求が通らない場合は危険なのでホーム移動を行わない。
                        if not stop_both(ser):
                            motion_requested = False  # 確認不能な停止をfinallyから重ねて送らない。
                            raise MountSafetyFault('停止を確認できないためHOMEを中止')
                        goto_home(ser, before1, before2, ra_cpr, dec_cpr, mount_kind=mount_kind)

                    # 既存の外側finallyでも両軸の停止指令を送信する。


                except MountSafetyFault as exc:
                    if isinstance(exc, MotorCommandUncertain):
                        uncertain_stop = exc.command
                    print(f'AstroEQ通信・駆動異常: {exc}。安全停止処理へ移行', flush=True)
                    raise
                finally:
                    if motion_requested:
                        stop_both(ser, uncertain_stop=uncertain_stop)

            # シリアルポートを閉じてから次の待機サイクルへ。
            # ホーム未実行（Ctrl+C等）の場合は元どおりプログラム終了。
            if not home_requested:
                break
            # GPSの有効性を新たに確認するまでLED1を消灯したままにする。
            led1.off()
            print("ホーム復帰完了。GPS再測位後、SW1入力待ちに戻ります", flush=True)


if __name__ == "__main__":
    main()
