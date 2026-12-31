"""Extract the SDK import library, headers and license locally without installing the MSI."""

import ctypes as c
import hashlib
import subprocess
import tempfile
import urllib.request
from pathlib import Path

SDK = Path(".tools/msfs")
MSI = Path(".tools/MSFS.msi")
URL = "https://sdk.flightsimulator.com/files/installers/0.24.5/MSFS_SDK_Core_Installer_0.24.5.msi"
DIGEST = "16a8a1aa2a2a0f0b7763476fcbf521fe55b64efefabef5d733ee79202fc596ba"
FILES = {
    "fil6715A04713B7407C2707B2F9D050CB1A": "EULA.pdf",
    "filB2567870360E355CC2D144DD239BC144": "SimConnect.h",
    "fil88C50E290DE605A168A5AF796CB6B2C8": "SimConnect.lib",
}


def check(result):
    if result:
        raise OSError(f"Windows Installer error {result}")


def extract():
    SDK.mkdir(parents=True, exist_ok=True)
    if not MSI.exists():
        urllib.request.urlretrieve(URL, MSI)
    if hashlib.sha256(MSI.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Unexpected MSFS SDK checksum")
    api = c.WinDLL("msi")
    db = c.c_uint()
    check(api.MsiOpenDatabaseW(str(MSI.resolve()), None, c.byref(db)))
    with tempfile.TemporaryDirectory() as tmp:
        for stream in ("cab1.cab", "cab2.cab"):
            cab = Path(tmp) / stream
            view, record = c.c_uint(), c.c_uint()
            check(
                api.MsiDatabaseOpenViewW(
                    db, f"SELECT `Data` FROM `_Streams` WHERE `Name`='{stream}'", c.byref(view)
                )
            )
            check(api.MsiViewExecute(view, 0))
            check(api.MsiViewFetch(view, c.byref(record)))
            with cab.open("wb") as f:
                buf = c.create_string_buffer(65536)
                while True:
                    length = c.c_uint(len(buf))
                    check(api.MsiRecordReadStream(record, 1, buf, c.byref(length)))
                    if not length.value:
                        break
                    f.write(buf.raw[: length.value])
            api.MsiCloseHandle(record)
            api.MsiCloseHandle(view)
            for key, name in FILES.items():
                if (SDK / name).exists():
                    continue
                subprocess.run(["expand.exe", str(cab), "-F:" + key, tmp], stdout=subprocess.DEVNULL)
                file = Path(tmp) / key
                if file.exists():
                    (SDK / name).write_bytes(file.read_bytes())
    api.MsiCloseHandle(db)
    if not all((SDK / name).exists() for name in FILES.values()):
        raise RuntimeError("Incomplete SDK")


if __name__ == "__main__":
    extract()
