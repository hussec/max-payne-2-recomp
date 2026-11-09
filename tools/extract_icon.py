#!/usr/bin/env python3
"""Extract the main application icon from a Windows PE executable as a .ico file."""
import struct
import sys
import pefile


def extract_icon(exe_path, ico_path):
    pe = pefile.PE(exe_path)
    group_entries = {}
    icon_entries = {}

    if not hasattr(pe, "DIRECTORY_ENTRY_RESOURCE"):
        return False

    for entry in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if entry.id == pefile.RESOURCE_TYPE["RT_GROUP_ICON"]:
            for group in entry.directory.entries:
                data_rva = group.directory.entries[0].data.struct.OffsetToData
                size = group.directory.entries[0].data.struct.Size
                group_entries[group.id or group.name] = pe.get_data(data_rva, size)
        elif entry.id == pefile.RESOURCE_TYPE["RT_ICON"]:
            for icon in entry.directory.entries:
                data_rva = icon.directory.entries[0].data.struct.OffsetToData
                size = icon.directory.entries[0].data.struct.Size
                icon_entries[icon.id or icon.name] = pe.get_data(data_rva, size)

    if not group_entries or not icon_entries:
        return False

    # Prefer group 128 (IDR_MAINFRAME / IDI_APPLICATION) or the first group
    gid = 128 if 128 in group_entries else sorted(group_entries.keys())[0]
    grp_data = group_entries[gid]
    idReserved, idType, idCount = struct.unpack("<HHH", grp_data[:6])

    entries = []
    offset = 6 + idCount * 16
    images = []

    for i in range(idCount):
        entry_data = grp_data[6 + i * 14 : 6 + (i + 1) * 14]
        bWidth, bHeight, bColorCount, bReserved, wPlanes, wBitCount, dwBytesInRes, nID = struct.unpack(
            "<BBBBHHIH", entry_data
        )
        if nID not in icon_entries:
            continue
        img_data = icon_entries[nID]
        entries.append(
            struct.pack(
                "<BBBBHHI",
                bWidth,
                bHeight,
                bColorCount,
                bReserved,
                wPlanes,
                wBitCount,
                len(img_data),
            )
            + struct.pack("<I", offset)
        )
        images.append(img_data)
        offset += len(img_data)

    if not entries:
        return False

    ico_data = struct.pack("<HHH", 0, 1, len(entries)) + b"".join(entries) + b"".join(images)
    with open(ico_path, "wb") as f:
        f.write(ico_data)
    return True


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: extract_icon.py <exe_path> <out_ico_path>", file=sys.stderr)
        sys.exit(1)
    if not extract_icon(sys.argv[1], sys.argv[2]):
        sys.exit(2)
