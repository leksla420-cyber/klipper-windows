#!/bin/bash
# Build Klipper.exe, "Klipper Print.exe" and "Klipper Stop.exe" (MinGW-w64)
set -e
cd "$(dirname "$0")"
OUT=${1:-out}; mkdir -p "$OUT"
ICONS=..
build() {  # exe-name launch-cmd icon description
  local name="$1" cmd="$2" icon="$3" desc="$4"
  cat > res.rc <<RC
#include <windows.h>
1 ICON "$ICONS/$icon"
1 VERSIONINFO
FILEVERSION 0,5,0,0
PRODUCTVERSION 0,5,0,0
FILEOS VOS_NT_WINDOWS32
FILETYPE VFT_APP
BEGIN
  BLOCK "StringFileInfo"
  BEGIN
    BLOCK "040904B0"
    BEGIN
      VALUE "CompanyName", "Klipper for Windows"
      VALUE "FileDescription", "$desc"
      VALUE "FileVersion", "0.5"
      VALUE "InternalName", "klipper_stub"
      VALUE "LegalCopyright", "GNU GPLv3"
      VALUE "OriginalFilename", "$name"
      VALUE "ProductName", "Klipper for Windows (portable)"
      VALUE "ProductVersion", "0.5"
    END
  END
  BLOCK "VarFileInfo"
  BEGIN
    VALUE "Translation", 0x409, 1200
  END
END
RC
  x86_64-w64-mingw32-windres res.rc -O coff -o res.o
  x86_64-w64-mingw32-gcc -O2 -s -municode -mwindows -finput-charset=UTF-8 \
      -DLAUNCH_CMD="L\"$cmd\"" -o "$OUT/$name" klipper_stub.c res.o
  rm -f res.rc res.o
}
build "Klipper.exe" start klipper.ico "Klipper - start and open Fluidd"
build "Klipper Print.exe" print klipper_print.ico "Klipper - print a G-code file"
build "Klipper Stop.exe" stop klipper_stop.ico "Klipper - stop Klipper and Moonraker"
ls -la "$OUT"
