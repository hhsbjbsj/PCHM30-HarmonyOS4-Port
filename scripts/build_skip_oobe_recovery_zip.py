#!/usr/bin/env python3
"""Build universal OrangeFox/TWRP Recovery + KernelSU/Magisk Skip-OOBE ZIP for PCHM30 HarmonyOS 4.2."""
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

OUT_ZIP = Path(sys.argv[1]) if len(sys.argv) >= 2 else Path(r"E:\HarmonyOS4-Skip-OOBE-Recovery.zip")
TMP_DIR = Path(r"C:\Users\user\.gemini\antigravity\brain\fc30280a-839c-4852-af7b-05a166c0fb8b\scratch\hos4_skip_oobe_rec")
if TMP_DIR.exists():
    shutil.rmtree(TMP_DIR)
TMP_DIR.mkdir(parents=True)

module_prop = """id=hos4_skip_oobe
name=HarmonyOS 4.2 跳过开机引导与激活异常 (Recovery/KSU/Magisk 通用)
version=v1.1
versionCode=110
author=PCHM30-HarmonyOS4-Port
description=Skips Huawei HwStartupGuide OOBE and activation lock ("您的设备激活异常") on OPPO A11x (PCHM30) HarmonyOS 4.2.0.227. Flash directly in OrangeFox/TWRP Recovery (works even right after Format Data with zero ADB and zero KSU Manager!) or in KernelSU/Magisk/APatch Manager.
"""

system_prop = """ro.setupwizard.mode=DISABLED
"""

# Lightweight KernelSU init bootstrap script installed at /data/adb/ksud ONLY if real ksud binary does not exist yet.
# boot-harmonyos4.img has KernelSU built into the kernel, which natively invokes:
#   on post-fs-data -> exec u:r:ksu:s0 root -- /data/adb/ksud post-fs-data
#   on property:sys.boot_completed=1 -> exec u:r:ksu:s0 root -- /data/adb/ksud boot-completed
# If the user later installs KernelSU Manager APK, it replaces /data/adb/ksud with the real ksud binary,
# which automatically loads /data/adb/modules/hos4_skip_oobe/ that this ZIP also pre-installs!
ksud_bootstrap = """#!/system/bin/sh
# PCHM30-HOS4-SKIP-OOBE-KSUD (auto-replaced cleanly if user installs KernelSU Manager later)
STAGE="$1"

case "$STAGE" in
    post-fs-data)
        # Hide /system/priv-app/HwStartupGuide BEFORE PackageManagerService scans priv-app!
        if [ -d /system/priv-app/HwStartupGuide ]; then
            if ! mount -t tmpfs -o ro,size=4k,mode=0755,context=u:object_r:system_file:s0 tmpfs /system/priv-app/HwStartupGuide 2>/dev/null; then
                mkdir -p /data/adb/hos4_empty
                chmod 0755 /data/adb/hos4_empty
                chcon u:object_r:system_file:s0 /data/adb/hos4_empty 2>/dev/null || true
                mount -o bind /data/adb/hos4_empty /system/priv-app/HwStartupGuide 2>/dev/null || true
            fi
        fi
        # Clean stale package_cache once so PackageManager drops any cached HwStartupGuide entry
        if [ ! -f /data/adb/.hos4_oobe_cache_cleaned ]; then
            rm -rf /data/system/package_cache/* 2>/dev/null || true
            touch /data/adb/.hos4_oobe_cache_cleaned 2>/dev/null || true
        fi
        ;;
    boot-completed)
        # Unlock StatusBar, QuickSettings, NavigationBar, and Launcher cleanly
        settings put global device_provisioned 1 >/dev/null 2>&1 || true
        settings put secure user_setup_complete 1 >/dev/null 2>&1 || true
        settings put secure tv_user_setup_complete 1 >/dev/null 2>&1 || true
        pm disable-user --user 0 com.huawei.hwstartupguide >/dev/null 2>&1 || true
        am force-stop com.huawei.hwstartupguide >/dev/null 2>&1 || true
        ;;
esac
exit 0
"""

customize_sh = """#!/system/bin/sh
ui_print "============================================="
ui_print " HarmonyOS 4.2 跳过开机引导 / 激活异常模块"
ui_print "============================================="
ui_print "- 隐藏 /system/priv-app/HwStartupGuide"
ui_print "- 设置 ro.setupwizard.mode=DISABLED"
ui_print "- 自动写入 device_provisioned=1 & user_setup_complete=1"

REPLACE="
/system/priv-app/HwStartupGuide
"

mkdir -p "$MODPATH/system/priv-app/HwStartupGuide"
touch "$MODPATH/system/priv-app/HwStartupGuide/.replace"

set_perm "$MODPATH/post-fs-data.sh" 0 0 0755
set_perm "$MODPATH/service.sh" 0 0 0755
ui_print "- 安装完成！重启后将直接跳过开机引导进入鸿蒙桌面。"
"""

post_fs_data_sh = """#!/system/bin/sh
MODDIR="${0%/*}"
if [ ! -f "$MODDIR/.cache_cleaned" ]; then
    rm -rf /data/system/package_cache/* 2>/dev/null || true
    touch "$MODDIR/.cache_cleaned" 2>/dev/null || true
fi
"""

service_sh = """#!/system/bin/sh
TRIES=0
while [ "$TRIES" -lt 120 ]; do
    if pm path android >/dev/null 2>&1; then
        break
    fi
    sleep 1
    TRIES=$((TRIES + 1))
done

sleep 2
settings put global device_provisioned 1 >/dev/null 2>&1 || true
settings put secure user_setup_complete 1 >/dev/null 2>&1 || true
settings put secure tv_user_setup_complete 1 >/dev/null 2>&1 || true
pm disable-user --user 0 com.huawei.hwstartupguide >/dev/null 2>&1 || true
am force-stop com.huawei.hwstartupguide >/dev/null 2>&1 || true

CUR="$(dumpsys window 2>/dev/null | grep -E 'mCurrentFocus|mFocusedApp' | head -n 2)"
case "$CUR" in
    *hwstartupguide*|*WifiSetupActivity*|*SetupWizard*)
        am start -a android.intent.action.MAIN -c android.intent.category.HOME >/dev/null 2>&1 || true
        ;;
esac
"""

update_binary = """#!/sbin/sh
# Universal OrangeFox/TWRP Recovery + KernelSU/Magisk/APatch Skip-OOBE Installer
# Works directly in OrangeFox/TWRP Recovery even right after Format Data (ZERO ADB, ZERO KSU Manager needed!).

OUTFD="$2"
ZIPFILE="$3"

ui_print() {
    if [ -n "$OUTFD" ] && [ -e "/proc/self/fd/$OUTFD" ]; then
        echo "ui_print $1" > "/proc/self/fd/$OUTFD"
        echo "ui_print" > "/proc/self/fd/$OUTFD"
    else
        echo "$1"
    fi
}

# Delegate if invoked inside Magisk/KSU manager app
if [ -f /data/adb/magisk/util_functions.sh ] && [ "$BOOTMODE" = "true" ]; then
    . /data/adb/magisk/util_functions.sh
    mount_partitions
    api_level_arch_detect
    install_module
    exit 0
fi

ui_print "============================================="
ui_print " HarmonyOS 4.2 跳过开机引导 / 激活异常补丁"
ui_print " OrangeFox / TWRP Recovery 专用直刷包"
ui_print "============================================="

mount /data 2>/dev/null || true
if [ ! -d /data ]; then
    ui_print "[ERROR] 无法挂载 /data 分区，请先在 Recovery 中挂载 Data！"
    exit 1
fi

# 1. Install full KSU/Magisk module into /data/adb/modules/hos4_skip_oobe
mkdir -p /data/adb/modules/hos4_skip_oobe/system/priv-app/HwStartupGuide 2>/dev/null || true
MODDIR="/data/adb/modules/hos4_skip_oobe"
unzip -o "$ZIPFILE" module.prop system.prop post-fs-data.sh service.sh -d "$MODDIR" >/dev/null 2>&1 || true
touch "$MODDIR/system/priv-app/HwStartupGuide/.replace" 2>/dev/null || true
chmod 0755 /data/adb /data/adb/modules "$MODDIR" "$MODDIR/post-fs-data.sh" "$MODDIR/service.sh" 2>/dev/null || true
chmod 0644 "$MODDIR/module.prop" "$MODDIR/system.prop" 2>/dev/null || true
ui_print "- [1/3] 已写入通用模块至 $MODDIR"

# 2. Install lightweight KernelSU init hook at /data/adb/ksud ONLY if real ksud binary is not present
# (boot-harmonyos4.img has KernelSU built-in and executes /data/adb/ksud at post-fs-data & boot-completed!)
NEED_BOOTSTRAP=1
if [ -f /data/adb/ksud ]; then
    if ! grep -q "PCHM30-HOS4-SKIP-OOBE-KSUD" /data/adb/ksud 2>/dev/null; then
        NEED_BOOTSTRAP=0
        ui_print "- [2/3] 检测到已有原生 KernelSU ksud，保留原文件并由模块接管"
    fi
fi

if [ "$NEED_BOOTSTRAP" = "1" ]; then
    unzip -p "$ZIPFILE" ksud_bootstrap.sh > /data/adb/ksud
    chmod 0755 /data/adb/ksud
    chown 0:0 /data/adb/ksud 2>/dev/null || true
    chcon u:object_r:adb_data_file:s0 /data/adb/ksud 2>/dev/null || true
    rm -f /data/adb/.hos4_oobe_cache_cleaned 2>/dev/null || true
    ui_print "- [2/3] 已部署内置 KernelSU 开机无感屏蔽钩子 (/data/adb/ksud)"
    ui_print "        (开机前自动隐藏 HwStartupGuide，后续装 KSU 管理器会自动无缝接管)"
fi

# 3. Clean stale package cache so PackageManager immediately drops HwStartupGuide on reboot
rm -rf /data/system/package_cache/* 2>/dev/null || true
sync

ui_print "- [3/3] 完成！现在直接重启系统即可跳过开机引导直达鸿蒙 4.2 桌面！"
ui_print "============================================="
exit 0
"""

updater_script = "#MAGISK\n"

files = {
    "META-INF/com/google/android/update-binary": update_binary,
    "META-INF/com/google/android/updater-script": updater_script,
    "module.prop": module_prop,
    "system.prop": system_prop,
    "customize.sh": customize_sh,
    "post-fs-data.sh": post_fs_data_sh,
    "service.sh": service_sh,
    "ksud_bootstrap.sh": ksud_bootstrap,
    "system/priv-app/HwStartupGuide/.replace": "",
}

for rel, content in files.items():
    p = TMP_DIR / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(content.replace("\r\n", "\n").encode("utf-8"))

# Syntax-check all shell scripts in WSL sh -n
for sh_rel in ["META-INF/com/google/android/update-binary", "customize.sh", "post-fs-data.sh", "service.sh", "ksud_bootstrap.sh"]:
    wsl_p = "/mnt/c/" + str((TMP_DIR / sh_rel)).replace("\\", "/")[3:]
    r = subprocess.run(["wsl", "--", "sh", "-n", wsl_p], capture_output=True, text=True)
    assert r.returncode == 0, f"Syntax error in {sh_rel}: {r.stderr}"
    print(f"[PASS] sh -n {sh_rel}")

# Pack ZIP
with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for rel, content in files.items():
        zi = zipfile.ZipInfo(rel, date_time=(2026, 12, 5, 0, 0, 0))
        zi.compress_type = zipfile.ZIP_DEFLATED
        if rel.endswith(".sh") or rel.endswith("update-binary"):
            zi.external_attr = 0o100755 << 16
        else:
            zi.external_attr = 0o100644 << 16
        zf.writestr(zi, content.replace("\r\n", "\n").encode("utf-8"))

# Remove obsolete KSU-only filename if present
old_zip = Path(r"E:\HarmonyOS4-Skip-OOBE-KSU.zip")
if old_zip.exists() and old_zip != OUT_ZIP:
    old_zip.unlink()

print(f"[SUCCESS] Created {OUT_ZIP} ({OUT_ZIP.stat().st_size} bytes)")
with zipfile.ZipFile(OUT_ZIP, "r") as zf:
    print("Contents:", zf.namelist())
