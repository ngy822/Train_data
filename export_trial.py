"""Read a completed, frozen TwinCAT trial over ADS. No PLC command writes."""
import argparse
import csv
import ctypes as C
import math
import os
import tempfile
from pathlib import Path


RATED_TORQUE_NM = {"AC": 11.5, "AF": 2.39, "BD": 2.39}
ROTARY_GEAR_RATIO = 800
BD_TRAVEL_M_PER_MOTOR_REV = 0.010 / 4


class Address(C.Structure):
    _pack_ = 1
    _fields_ = [("net", C.c_ubyte * 6), ("port", C.c_uint16)]


class Reader:
    def __init__(self, net_id):
        net = bytes(map(int, net_id.split(".")))
        if len(net) != 6:
            raise ValueError("Expected a six-part AMS Net ID")
        self.addr = Address((C.c_ubyte * 6)(*net), 851)
        folder = Path("C:/TwinCAT/AdsApi/TcAdsDll")
        if C.sizeof(C.c_void_p) == 8:
            folder /= "x64"
        self.dll = C.WinDLL(str(folder / "TcAdsDll.dll"))
        u, ptr = C.c_uint32, C.c_void_p
        common = [C.c_long, C.POINTER(Address), u, u]
        self.dll.AdsSyncReadWriteReqEx2.argtypes = common + [u, ptr, u, ptr, C.POINTER(u)]
        self.dll.AdsSyncReadReqEx2.argtypes = common + [u, ptr, C.POINTER(u)]
        self.dll.AdsSyncWriteReqEx.argtypes = common + [u, ptr]
        self.port = self.dll.AdsPortOpenEx()
        if not self.port:
            raise RuntimeError("ADS client port could not be opened")

    def close(self):
        self.dll.AdsPortCloseEx(self.port)

    def read(self, symbol, typ):
        name = ("MAIN.Train." + symbol).encode("ascii") + b"\0"
        h, size = C.c_uint32(), C.c_uint32()
        args = (self.port, C.byref(self.addr))
        err = self.dll.AdsSyncReadWriteReqEx2(*args, 0xF003, 0, 4, C.byref(h), len(name),
                                              name, C.byref(size))
        if err or size.value != 4:
            raise IOError(f"ADS symbol {symbol}, error {err:#x}")
        try:
            data = typ()
            err = self.dll.AdsSyncReadReqEx2(*args, 0xF005, h.value, C.sizeof(data),
                                             C.byref(data), C.byref(size))
            if err or size.value != C.sizeof(data):
                raise IOError(f"ADS read {symbol}, error {err:#x}, bytes {size.value}")
            return data[:] if isinstance(data, C.Array) else data.value
        finally:
            self.dll.AdsSyncWriteReqEx(*args, 0xF006, 0, 4, C.byref(h))


def export_trial(read, directory):
    def token():
        return (read("state", C.c_int16), read("started", C.c_uint64),
                read("savedTrial", C.c_int32), read("count", C.c_int32),
                read("savedIq", C.c_bool))
    initial = token()
    state, started, trial, n, iq = initial
    if state != 2 or n != 10000 or not 1 <= trial <= 12:
        raise ValueError("A completed 10000-sample trial is required.")
    stamps = read("stamp", C.c_uint64*n)
    if any(b-a != 10000 for a, b in zip(stamps, stamps[1:])):
        raise ValueError("Discontinuous task timestamps")
    columns = {}
    for prefix, typ in [("pos", C.c_double), ("current", C.c_int16), ("torque", C.c_double)]:
        if prefix == "current" and not iq:
            continue
        for axis in ("AC","AF","BD"):
            col = read(prefix+axis, typ*n)
            if not all(map(math.isfinite, col)):
                raise ValueError(f"Non-finite values in {prefix}{axis}")
            columns[prefix+"_"+axis] = col
    if token() != initial:
        raise RuntimeError("Trial changed during transfer; retry when the buffer is frozen.")
    # NC ActTorque is already in percent of rated motor torque.
    for axis, rated_nm in RATED_TORQUE_NM.items():
        columns[f"motor_torque_{axis}_Nm"] = [
            pct / 100 * rated_nm for pct in columns[f"torque_{axis}"]
        ]
    # Ideal transmission, with the sign of motor feedback.
    columns["equiv_force_BD_N"] = [
        torque_nm * math.tau / BD_TRAVEL_M_PER_MOTOR_REV
        for torque_nm in columns["motor_torque_BD_Nm"]
    ]
    for axis in ("AC", "AF"):
        columns[f"equiv_torque_{axis}_Nm"] = [
            torque_nm * ROTARY_GEAR_RATIO
            for torque_nm in columns[f"motor_torque_{axis}_Nm"]
        ]
    folder = directory / ("current_raw" if iq else "torque_raw")
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"trial_{trial:02d}_{started}.csv"
    # Publish a complete file only, preserving prior exports.
    with tempfile.NamedTemporaryFile("w", dir=folder, newline="", encoding="utf-8",
                                     suffix=".part", delete=False) as f:
        tmp = Path(f.name)
        try:
            writer = csv.writer(f)
            writer.writerow(["time_s", *columns])
            writer.writerows(zip(((t-stamps[0])/1e7 for t in stamps), *columns.values()))
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        # On Windows a same-volume rename publishes atomically and fails if dest exists.
        os.rename(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--net-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    reader = Reader(args.net_id)
    try:
        print(export_trial(reader.read, args.out))
    finally:
        reader.close()

