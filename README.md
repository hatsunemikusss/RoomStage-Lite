<div align="center">

# RoomStage Lite · 全屋声场青春版

**零额外硬件成本，把手边的电脑音箱、蓝牙音箱与手机变成亚毫秒同步的全屋音响 / 2.0 / 2.1 / 5.1 立体声系统**

[简体中文](README.md) | [English](README_EN.md)

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-111111.svg?style=flat-square)](LICENSE)
[![CI](https://github.com/hatsunemikusss/RoomStage-Lite/actions/workflows/ci.yml/badge.svg)](https://github.com/hatsunemikusss/RoomStage-Lite/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/hatsunemikusss/RoomStage-Lite?style=flat-square&color=E1261C)](https://github.com/hatsunemikusss/RoomStage-Lite/releases)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-4a4a46.svg?style=flat-square)](#运行环境)
[![Python](https://img.shields.io/badge/Python-3.12%2B-4a4a46.svg?style=flat-square)](#从源码运行)

</div>

---

## 为什么做 RoomStage Lite？

市面上的多设备音频同步方案往往各有短板：纯网络同步容易受蓝牙编解码延迟与 Wi-Fi 抖动影响而产生恼人回声；纯本机声学对齐软件又无法把闲置手机扫码拉进来一起当音箱。

**RoomStage Lite（全屋声场青春版）** 将两条路线融合为一个轻量、零云端、完全局域网直连的桌面工具：

1. **播放前声学对齐（ESS 对数扫频 + GCC-PHAT）**：在真正放歌前，让每台电脑输出、蓝牙音箱和已扫码手机通过**与正常播放完全一致的音频链路**依次发出扫频脉冲，用电脑或手机麦克风实测真实物理延迟与硬件锚点，消除蓝牙延迟、DAC 缓冲和 Wi-Fi 上下行不对称。
2. **播放中实时网络校验与漂移锁定**：手机端采用最小延迟包络时钟滤波 + 当前时刻锚定时钟桥 + `AudioWorklet` 双区 PI 微重采样（±0.8% 无感调速），长时间播放依然稳定保持在 **±1~2 ms** 合拍。
3. **全屋音响 & 多设备立体声自由切换**：既能让所有设备播放完整立体声（全屋漫游听歌），也能一键拆分成 **2.0 左右声道 / 2.1 重低音 / 3.0 左中右 / 4.0 环绕 / 5.1 影院**，并内置专业级 **LR24（24 dB/oct）同相分频** 与 **等能量粉红噪声响度平衡校准**。

---

## 核心特性

- **全设备覆盖**：同时驱动多台 Windows 本机输出（主板扬声器、蓝牙音箱、显示器音频、有线耳机）+ 多台局域网手机（iOS / Android 浏览器扫码即用，无需安装任何 App）。
- **统一路径播放前声学对齐**：支持全部设备一键对齐、勾选子集批量校准与单台独立校准（保持同一麦克风基线），内置 3 声全设备同步验证拍与单台试音；支持电脑本机麦或 HTTPS 手机麦作为参考麦。
- **两大播放模式与 7 种声道角色**：
  - **全屋音响模式（ALL FULL）**：全部设备输出完整立体声。
  - **多设备立体声模式（SPATIAL）**：支持 `L` / `R` / `SUB` / `C` / `SL` / `SR` / `FULL` 自由分配、一键预设、左右互换与 2D 实时声场示意图；PC 本机与手机端采用逐样本位级一致的 Linkwitz-Riley 4 阶（LR24）分频（`60–200 Hz` 可调）与卫星箱高通保护。
- **声道实测与 dB 响度平衡校准**：内置 `L / R / SUB / C / SL·SR` 单测、全声道巡检以及专业功放同款的 **「左↔右 / 低音↔主箱等能量粉红噪声交替循环」**，边听边拖 `-12.0 ~ +6.0 dB` 滑块即可把不同型号设备的响度调到完全一致。
- **双端瑞士极简控制台 & 媒体遥控**：桌面端（PyWebView + 系统托盘）与手机端统一瑞士工业风设计，双端均支持**跨设备全局音量**、**Windows 正在播放曲目显示与切歌/暂停控制**（兼容 Chrome、Edge、网易云、QQ音乐、Spotify、Apple Music、PotPlayer 等）。
- **安全声卡隔离与日志诊断**：启动自动检测是否已安装 VB-CABLE（未安装时顶部弹出安装引导与一键重检），广播时自动切换 Windows 默认输出至 VB-CABLE 避免本机回声，停止/退出/异常重启自动还原原扬声器；每次启动覆盖本次会话日志，支持一键原生「另存为」导出 `.log / .zip / .json` 与手机单设备日志上传。

---

## 快速上手（Windows 绿色便携版）

### 1. 下载与前置准备
- 前往 [**Releases**](https://github.com/hatsunemikusss/RoomStage-Lite/releases) 下载最新的 `RoomStage-Lite-v1.0.0-win64.zip` 并解压到任意英文或中文路径。
- **强烈推荐安装免费虚拟声卡** [VB-Audio Virtual Cable](https://vb-audio.com/Cable/)（安装后重启一次电脑），用于无回声捕获系统音频。

### 2. 三步开听
1. **启动软件**：双击 `RoomStageLite.exe` 打开桌面控制台，勾选需要同步的电脑扬声器/蓝牙音箱。
2. **手机扫码加入**：手机连接与电脑相同的 Wi-Fi，扫描右侧 **HTTPS 二维码**（首次访问自签名证书点「高级 → 继续访问」），点击手机上的 **「开始收听」**。
3. **一键对齐并播放**：点击顶部 **「一键声学对齐」** 完成声学标定，随后点击 **「开始同步播放」**，打开任意音乐/视频播放器即可享受全屋合拍或 2.0 / 2.1 / 5.1 空间声场！

> 若需调整各设备音量、改名或单独微调毫秒延迟，请进入 **「02 已连接设备」**；若想切换全屋音响 / 多设备立体声、设置低音分频或做左右粉红噪声响度校准，直接在 **「01 总览控制台」** 顶部「播放模式」栏操作即可。

---

## 从源码运行

### 运行环境
- Windows 10 / 11 (x64)
- Python 3.12+（推荐 3.12）
- Node.js 20+（仅运行前端同步与 LR24 一致性测试时需要）

```powershell
git clone https://github.com/hatsunemikusss/RoomStage-Lite.git
cd RoomStage-Lite

# 创建虚拟环境并安装依赖
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# 启动桌面端（或双击 run.bat）
.\.venv\Scripts\python main.py

# 也可不启动 PyWebView 窗口，直接用系统浏览器打开控制台
.\.venv\Scripts\python main.py --browser
```

### 运行测试与本地打包

```powershell
# 运行全部 49 项 Python 单元测试与协议集成测试
.\.venv\Scripts\python -m pytest -v tests/

# 运行浏览器端时钟滤波、ADPCM、长时锚定与 Python↔JS LR24 位级一致性测试
node tests/test_js_sync.mjs

# 打包 Windows 绿色便携版 ZIP（输出至 dist/）
powershell -ExecutionPolicy Bypass -File .\scripts\build-release.ps1 -Version v1.0.0
```

---

## 常见问题（FAQ）

<details>
<summary><b>1. 双击 RoomStageLite.exe 时 Windows 弹出“已保护你的电脑（SmartScreen）”？</b></summary>

开源个人项目未购买昂贵的商业 EV 代码签名证书，因此 Windows SmartScreen 首次遇到新版本 exe 时会弹出未知发布者提示。点击弹窗中的 **「更多信息」→「仍要运行」** 即可。每次 Release 均由 GitHub Actions 在公开云端环境透明构建并附带 `.sha256` 校验值，你也可以直接拉取源码自行构建。
</details>

<details>
<summary><b>2. 手机扫码后网页打不开或一直转圈？</b></summary>

1. 确认手机和电脑连在同一个局域网 Wi-Fi（且路由器未开启 AP 隔离）；
2. 在 **「05 系统设置 -> 局域网绑定网卡」** 确认选中了正确的 Wi-Fi IPv4（程序会自动过滤常见的代理 TUN 虚拟网卡）；
3. 右键以管理员身份运行软件目录下的 `scripts\allow-firewall.ps1`，在 Windows 专用局域网放行 `8443 / 8080` 端口。
</details>

<details>
<summary><b>3. 为什么推荐用 HTTPS 二维码，首次访问提示证书不安全安全吗？</b></summary>

浏览器规范要求仅在安全上下文（HTTPS）下才开放低延迟 `AudioWorklet` 与手机麦克风权限。软件启动时会在你本机 `%LOCALAPPDATA%\RoomStageLite\certs\` 自动生成专属局域网自签名证书，全程局域网直连不经过任何外网服务器，首次访问点击「高级 → 继续访问」即可；也可以点击二维码下方链接下载安装本地 CA 根证书永久消除提示。
</details>

<details>
<summary><b>4. 遇到同步漂移或异常怎么反馈？</b></summary>

请打开 **「05 系统设置 → 保存日志…」** 将本次运行日志、遥测与状态快照另存为 `.log` 或 `.zip`；如果是单台手机异常，也可展开手机页底部的 **「DEVICE LOG · 单设备诊断日志」** 点击「传到电脑目录」或「导出本机日志」，然后连同日志一起提交 [GitHub Issue](https://github.com/hatsunemikusss/RoomStage-Lite/issues/new/choose)。
</details>

---

## 致谢（Acknowledgments）

本项目为完全独立从零编写的开源实现，设计理念深受以下两个优秀项目的启发，特此致谢：

- [DormCast](https://github.com/DrivingGodJ/DormCast) — 启发了虚拟声卡安全路由隔离与手机浏览器扫码免安装局域网接入体验；
- [VoiceSpreader](https://voicespreader.mysheet.xyz/) — 启发了多本机输出驱动与播放前声学脉冲对齐的工程思路。

---

## 开源协议（License）

本项目采用 [**GNU General Public License v3.0 (GPL-3.0)**](LICENSE) 开源许可协议。欢迎 Star、Fork、提 Issue 与 PR！
