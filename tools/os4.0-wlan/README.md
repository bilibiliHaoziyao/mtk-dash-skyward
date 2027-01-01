# OS4.0 社区增量（v15–v19）构建材料

本目录收录社区构建 "Skyward OS4.0"（酷安 @jxnsd，2026-12-31 发布）时在 v14 基础上
迭代的增量材料。2027-01-01 由仓库作者逐项哈希核验后并入（GPL-3.0-or-later）。

## 内容

| 文件 | 说明 |
|---|---|
| `halwrap.sh` | v16 新增：包裹启动 keymint / gatekeeper / weaver / secure_element / omapi / boot 服务的兼容层（先 LD_PRELOAD 新版 keymaster/keymint 库再 exec）。提取自 v19 recovery ramdisk（`system/bin/halwrap.sh`） |
| `wpa_supplicant.patched` | WLAN 修复：对 `AServiceManager_addService` 注册调用的 4 字节补丁（跳过与 recovery 旧 servicemanager 不兼容的 AIDL 注册），SHA-256 `e107c7af…`。根因分析与补丁细节见 [`WLAN_RECOVERY_PATCH.md`](WLAN_RECOVERY_PATCH.md) |
| `build_image.py` / `repack_cpio.py` / `verify_final.py` | 构建方交付的注入与校验脚本：在 skyward-pack 产出的 vendor_boot 上，把 `halwrap.sh`、`wpa_supplicant.patched` 注入 recovery ramdisk 并替换 device.toml 的 [wlan] 两项（该项已并入 `devices/dash.toml` v19） |

## 与主构建流程的关系

`skyward-pack vendorboot` 的注入清单不含上述两个文件。复现 v19 镜像的完整流程：

1. 按 README 主流程构建 v14 基线 `vendor_boot`；
2. 用 `tools/os4.0-wlan/build_image.py` 在基线上注入本目录两个文件
   （脚本同时校验各部件 SHA-256）。

## 并入时未收录的内容

- 构建方 `skyward/` 源码快照与 v14 仓库逐字节一致（仅缺 assets/.github/resources/slides），无增量，故不收录；
- `crates/skyward-programs/src/secure.rs` 中 weaver 路由表新增 `(".nxp", …)` 一行：
  该修改**未编译进任何发布镜像**（v19 主程序与 v14 逐字节一致），且其数组长度声明
  未同步（`; 3]` 塞入 4 个元素，无法通过编译），v19 的 weaver 识别实际依赖
  `devices/dash.toml` 的 `ready_service` 服务名匹配，故不并入。
