# OPPO A11x (PCHM30) — HarmonyOS 4.2.0.227 Port

Reproducible single-partition SAR EROFS port of **HUAWEI Mate 50 (`CET-AL00`, HarmonyOS 4.2.0.227 / Android 12 API 31)** onto **OPPO A11x (`PCHM30` / `OP4A54`, Snapdragon 665 `SM6125`, Linux 4.14.357, frozen Android 11 `/vendor` & `/odm`)**.

Fits inside stock `5.10 GiB` `/dev/block/sda7` (`5,473,566,720` bytes) with **~597 MiB headroom** — zero GPT repartitioning and zero modifications to `/vendor`, `/odm`, `/dtbo`, `/vbmeta`, or `/recovery`.

## Highlights & Engineering Fixes

- **SELinux Enforcing**: Full `secilc` compilation gate against PCHM30 frozen Android 11 `/vendor` SELinux CIL (`30.0.cil` + `vendor_sepolicy.cil`).
- **Single-Partition SAR EROFS (`-zlz4hc,9`)**: Merges `system` + `hw_product` + `cust` + `version` into a single `~4.5 GiB` EROFS image with verified `security.selinux` xattrs and `fsck.erofs` integrity check.
- **Native `720x1600@60Hz` IPS LCD Display**:
  - Disables Mate 50 ROG `1088x2400` override (`sys.rog.width=720`, `sys.rog.height=1600`, `persist.sys.rog.configmode=0`).
  - Removes Mate 50 `RoundCornerDisplay` PNG masks and `frameworkResOverlay.apk` (zero software punch-hole black block, zero software rounded corners).
  - Calibrated Android 12 `0..255` backlight curve (`PCHM30DeviceOverlay.apk` + bind-mounted `FrameworksResTarget.apk`) — visible dim floor (`0x91`, never black) to bright max (`0x715`).
  - Scales launcher icon sizes for 720p (`ro.config.app_big_icon_size=120`, `ro.launcher.icon_size_narrow=112`).
- **Huawei Custom `55xx` UID/GID Compatibility**:
  - Bind-mounts merged `vendor_passwd` + `vendor_group` (8 PCHM30 QTI `2901..2908` + 15 Huawei `5509..5533` including `vendor_securityserver`, `vendor_installer`, `vendor_odmf`, `vendor_dsoftbus`, `vendor_cloudservice`) over `/vendor/etc/passwd` & `/vendor/etc/group` in `on post-fs`.
  - Eliminates `setgroups()` `EINVAL` (`gids=[-1]`) and `selinux_android_setcontext()` crashes across Settings, ThemeManager, SecurityServer, and all Huawei system apps.
- **Official China CET-AL00 Cust Chain & Apps**:
  - Wires `/hw_product/hw/default/parent_cust.cfg` to the `CET-AL00` China customization chain, unlocking all 19 official HarmonyOS 4.2 themes, Celia Keyboard (`小艺输入法`), and HwBrowser.
- **Linux 4.14 BPF & Networking (`netd` / 5GHz Wi-Fi / SoftAP / BT)**:
  - Runs `bpfloader` as `/system/bin/hw_net_init` to avoid kernel A16 `uname` spoofing so Android 12 loads native Linux 4.14 BPF programs.
  - Patches Huawei-only BPF helper `10001` (`0x2711`) in `/system/etc/bpf/hwnetd.o` and removes Linux 4.19+ `gpu_mem.o`.
  - Strips conflicting `vendor.qti.hardware.wifi.hostapd` VINTF entry so SoftAP uses standard AOSP `IHostapd`.
- **Hardware HAL Bridges & Media**:
  - Patches `libvibratorservice.so` (`connectHal` null-extension dereference on QTI AIDL `IVibrator`).
  - API 30/31 repacked AOSP `com.android.vndk.v30.apex` for clean `vendor.media.omx` hardware codecs.
  - Rear capacitive fingerprint bridge (`pchm30-fingerprint-bridge` linked via `DT_NEEDED libpchm30_cppcompat.so` for Android 12 `libc++` compatibility).
  - Qualcomm Dual-SIM RIL (`HwQualcommRIL` / `qcrild`), 48kHz Audio (`audioserver` + Histen SWS), Camera (`HwCamera2` + `GrapheneCamera`, 8 camera devices).

## Build Pipeline

```bash
# 1. Extract Huawei UPDATE.APP (update_full_base.zip + update_full_cust_CET-AL00_all_cn.zip)
python3 scripts/extract_huawei_ota.py update_full_base.zip raw_base/
python3 scripts/unpack_android_imgs.py raw_base/SUPER.img parts/

# 2. Build single-partition EROFS system image (with secilc + fsck.erofs + xattr verification)
bash scripts/build_harmonyos4_erofs.sh parts/ raw_cust/version.raw.img out/

# 3. Package stream-verified OrangeFox/TWRP flashable ZIP
python3 scripts/package_orangefox_zip.py out/boot-harmonyos4.img out/system-harmonyos4-erofs.img PCHM30-HarmonyOS4-Final-Flashable.zip out/build-report.txt
```
