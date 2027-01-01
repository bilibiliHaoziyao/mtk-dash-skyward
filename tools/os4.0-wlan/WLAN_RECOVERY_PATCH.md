# Skyward OS4.0 — Recovery WLAN 修复说明

## 1. 背景

Skyward OS4.0.img 基于基础版 recovery 镜像修改。基础版已经完成 MT6639 WLAN 驱动与固件启动链路的修复（见下），但在 Skyward Recovery 中点击 WiFi 时，`wpa_supplicant` 仍以 `exit status: 1` 退出，导致无法扫描/连接热点。

基础版驱动层验证结果：

- `0x81021604 == 0x1d1e`
- `FW_START EVT success`
- `mtk_pci_probe done(0)`
- `wlan0 / p2p0 / p2p1` 正常出现、模块常驻

## 2. 根因分析

### 2.1 recovery 自带旧运行库

基础版 `skyward/device.toml` 中：

```toml
supplicant = "/vendor/bin/hw/wpa_supplicant"
libraries = ["/system/lib64", "/vendor/lib64"]
```

recovery ramdisk 自带的 `/system/lib64` 是精简旧版运行库（props sdk=32），Android 17 的 `/vendor/bin/hw/wpa_supplicant` 所需符号缺失：

- `libc++.so`（700400 B）缺少 `basic_stringstream` 符号
- `libbinder.so`（610168 B）缺少 `BBinder::setTransactionCodeMap`
- `libbinder_ndk.so`（85696 B）缺少 `APersistableBundle_dup / delete`

真实系统库位于 `/mnt/system/system/lib64`（libc++ 1152760 B、libbinder 1018496 B、libbinder_ndk 205680 B）；其中 `/mnt/system/system/lib64/libc.so` 是指向缺失 `/apex/...` 的软链，因此需要把 bootstrap 目录放在搜索路径最前：

```text
LD_LIBRARY_PATH=/mnt/system/system/lib64/bootstrap:/mnt/system/system/lib64:/vendor/lib64:/system/lib64
```

### 2.2 AIDL 注册与 recovery servicemanager 不兼容

Android 17 的 `/vendor/bin/hw/wpa_supplicant` 为 AIDL 版本，启动时执行：

```text
Initing aidl control
Starting AIDL supplicant
xm aidl AIBinder_setExtension result: 0
```

随后 `AidlManager::registerAidlService` 调用 `AServiceManager_addService`，向 servicemanager 注册 `android.hardware.wifi.supplicant.ISupplicant/default`。recovery 内的老 servicemanager（67,632 B）与真实系统新 libbinder 的稳定性协议不兼容：

- `servicemanager.ready` 未设置时，`libbinder` 在 futex 上等待；
- 设置 `servicemanager.ready=true` 后，老 servicemanager 报 `Stability: Can only set known stability, not 0.`，`registerAidlService` 返回失败，`wpa_supplicant` 直接退出 255。

Skyward Recovery 并不使用该 AIDL 服务，它只等待 classic control socket：

```text
/skyward/run/supplicant/sockets/wlan0
```

并通过 abstract socket `skyward-wpa-<pid>-<n>` 发送 `PING` / `SCAN` 等命令。

## 3. Skyward OS4.0.img 修改内容

### 3.1 新增补丁版 `/system/bin/wpa_supplicant`

- 源文件：设备 `/vendor/bin/hw/wpa_supplicant`（3,601,352 字节）
- 补丁文件：`patches/wpa_supplicant.patched`
- 修改位置：文件偏移 / 虚拟地址 `0x2f1ba4`

| 偏移 | 原字节 / 指令 | 新字节 / 指令 | 作用 |
|---|---|---|---|
| `0x2f1ba4` | `83 63 01 94` = `bl #0x34a9b0`（PLT `AServiceManager_addService`） | `e0 03 1f 2a` = `mov w0, wzr` | 跳过向老 servicemanager 的 AIDL 注册，w0=0 走成功分支 |

后续仅执行本地 `AIBinder_DeathRecipient_new`，不再访问 servicemanager。补丁版 SHA256：

```text
e107c7afb00031a12f3fdd9b7d22f104b425547ea48460a4ad560f697466ad05
```

cpio 条目：`system/bin/wpa_supplicant`，mode `0100755`，uid/gid 0，ino 910。

### 3.2 修改 `skyward/device.toml` 两行

```diff
-supplicant = "/vendor/bin/hw/wpa_supplicant"     # [实测] 06_hw_bins 清单内含 wpa_supplicant
+supplicant = "/system/bin/wpa_supplicant"     # [实测] 06_hw_bins 清单内含 wpa_supplicant
-libraries = ["/system/lib64", "/vendor/lib64"]
+libraries = ["/mnt/system/system/lib64/bootstrap", "/mnt/system/system/lib64", "/vendor/lib64", "/system/lib64"]
```

其他配置（interface、service、probe、16 个 modules、attempts 等）保持不变。最终配置见 `configs/device_final.toml`。

## 4. 真机验证

在同一台设备的 recovery 环境中，手动运行补丁版二进制和相同的库路径：

```sh
LD_LIBRARY_PATH=/mnt/system/system/lib64/bootstrap:/mnt/system/system/lib64:/vendor/lib64:/system/lib64 \
  /data/local/tmp/wpa_supplicant.patched -i wlan0 -D nl80211 -c /skyward/run/supplicant/wpa_supplicant.conf -dd
```

结果：

- 启动后 2 秒内常驻，日志出现 `registerInterface control for: wlan0` / `Added interface wlan0`；
- 创建 `/skyward/run/supplicant/sockets/wlan0`；
- `wpa_cli ping` 返回 `PONG`；
- `status` 返回 `wpa_state=DISCONNECTED`；
- `scan` 返回 `OK`；
- `scan_results` 返回多条周边热点。

刷入最终镜像后通过 Skyward UI 点 WiFi 验证：

- 不花屏、无内核 Oops/Panic；
- `wpa_supplicant` 常驻；
- 扫描到 15 个周边热点；
- 成功连接 WPA2 热点，通过 DHCP 获取地址并检测到网络可访问互联网。

## 5. 镜像校验结果

- `Skyward OS4.0.img`：67,108,864 字节，SHA256 `ae074dfc7745af63881a8d528ae52348388f6a3b555fda75f6fe2920b2a36b90`
- 基础镜像：SHA256 `403eec97ebc5c164986dbeb605bf093693e32831bf9a1af9279b73922a9f1ccd`（已不再随发布包分发）
- type2 fragment：28,540,387 → 29,931,799 字节
- vendor_ramdisk_size：61,760,467 → 63,151,879；slack 3,415,848 字节
- platform fragment、dtb：与基础镜像逐字节一致
- recovery cpio：908 → 909 entries，仅 `skyward/device.toml` 数据变化并新增 `system/bin/wpa_supplicant`
- `wlan_drv_gen4m_6991_6639_new9gen2.ko`：SHA256 `6432b8fb4ed6588b96f4bebcbd701f8222c22286c906de5e375f8d00187280cd`，三处 `mt6639_mcu_init` 补丁保持

校验命令：

```bash
python scripts/verify_final.py "Skyward OS4.0.img"
```

## 6. 复现构建

基础版镜像已不在发布包中；如需复现：

```bash
python scripts/build_image.py base.img "Skyward OS4.0.img"
```

要求 `base.img` 的 SHA256 为 `403eec97ebc5c164986dbeb605bf093693e32831bf9a1af9279b73922a9f1ccd`。
