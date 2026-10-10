# Contributing - 贡献指南

## 代码指南

 - HACK 代码：实现不完全正确但当前开发测试阶段中必须使用的妥协代码应明确注释标注 HACKHACK yyMMddHHmm <提交者名称> hack原因，最佳实现方式

## 有用的资源

游戏资产文件

- `"D:\粉刷匠大作战\2608新的逆向计划！\_agent-sandbox\gx_dump"` - 游戏解包资源，包括 Lua 侧代码和配置文件
- `"D:\粉刷匠大作战\2608新的逆向计划！\V3-1.3.3\native_Gamma\libShellClient.so.i64"` - 游戏引擎 Native (C++) 侧代码 的 IDB

打包

- `"D:\粉刷匠大作战\2608新的逆向计划！\Gamma引擎相关\FORMAT-NOTES.md"` - Gamma 引擎打包格式解析
- `"D:\粉刷匠大作战\2608新的逆向计划！\Gamma引擎相关\gamma_formats.py"` - 相关实用工具脚本，可用于打包文件
- `/storage/emulated/0/MT2/mcp/re0_apks/` - 客户端 APK 包体存放位置，请始终使用最新包体（最后修改时间）

## 模拟器环境

```
> adb devices
List of devices attached
emulator-5558   device
```

允许使用 Root 权限

MT MCP 需 adb forward 8787 端口，http://127.0.0.1:8787/mcp

### 客户端日志

 `/storage/emulated/0/Android/data/com.shandagames.bop/files/log/202610/` - 最后修改时间

## 客户端打包须知

请直接完整修改 APK 包体。

需要修改客户端时，请确认使用的基础 APK 包体是否为最新包体，避免回归。

MT MCP 工作区可靠性未知，请确认

虽然文件名上带有哈希，粉刷匠没有实际使用哈希校验，但请确保打包后的 .r 格式正确

根据情况，请检查 filelist 是否需要修改

- 截至目前，我们的 version 服尚未实现热更新资源下发
- 直接使用 /storage/emulated/0/Android/data/com.shandagames.bop/files/cache/ 和 /storage/emulated/0/Android/data/com.shandagames.bop.bilibili/files/cache/ 存放最新资源 patch 当前并不可取
- 使用 /storage/emulated/0/Android/data/com.shandagames.bop/files/bin/ 存放最新的 libShellClient.so 可行，但不建议，尽量封包