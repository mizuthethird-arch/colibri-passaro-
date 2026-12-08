#!/bin/sh
# T001: run as ./ws sh tools/test_ws.sh
fail() { echo "FAIL: $*" >&2; exit 1; }

[ -f /.dockerenv ] || fail "not inside a container"
[ "$(id -u)" -ne 0 ] || fail "running as root"
python -c 'import sys' || fail "python does not run"
python -m pytest --version >/dev/null 2>&1 || fail "pytest does not run"

if [ -e /dev/dri ]; then
    # 0x1002 is AMD's PCI vendor id; the llvmpipe software renderer does not match.
    vulkaninfo --summary 2>/dev/null | grep -Eq 'vendorID[[:space:]]*=[[:space:]]*0x1002' ||
        fail "/dev/dri exists but vulkaninfo lists no AMD device"
    echo "ok: AMD GPU listed"
else
    echo "skip: no /dev/dri, GPU not checked"
fi
echo PASS
