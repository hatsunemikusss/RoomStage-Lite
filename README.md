<div align="center">

<img src="docs/assets/hero-banner.png" alt="RoomStage Lite · 全屋声场青春版" width="100%" />

<br />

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

## 核心功能动态演示

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="docs/assets/demo-join.gif" alt="多设备勾选与手机免装扫码接入" width="100%" />
      <br />
      <sub><b>01 · 多设备勾选 &amp; 手机扫码免装接入</b><br />电脑音箱、蓝牙音箱勾选即入列；手机浏览器扫一扫秒变无线同步音箱，自动隔离 VB-CABLE 告别回声</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="docs/assets/demo-align.gif" alt="一键声学对齐全过程" width="100%" />
      <br />
      <sub><b>02 · 点一下自动听声对齐，零回声合拍</b><br />电脑麦或手机麦自动测算每台设备真实物理延迟，蓝牙 189 ms 与多台手机全屋瞬间齐拍</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="docs/assets/demo-spatial.gif" alt="全屋音响与 2.0 / 2.1 / 5.1 多设备立体声切换与响度校平" width="100%" />
      <br />
      <sub><b>03 · 全屋音响 ↔ 2.0 / 2.1 / 5.1 立体声 &amp; 粉红噪声校响</b><br />单流零额外带宽实时分频，电脑当低音炮、手机当左右/环绕卫星箱，听着测试音一拖校平音量</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="docs/assets/demo-mobile.gif" alt="手机端反向切歌遥控、全局音量与息屏后台保活" width="100%" />
      <br />
      <sub><b>04 · 既是无线音箱，更是掌上全屋遥控器</b><br />躺在沙发直接切歌、一指同步全屋全局音量，支持息屏与切后台稳定保活</sub>
    </td>
  </tr>
</table>

---

## 实机运行截图

### 桌面端主控台（PyWebView + 系统托盘）

<p align="center">
  <img src="docs/screenshots/dashboard-overview.png" alt="RoomStage Lite 桌面总览控制台" width="100%" />
  <br />
  <sub><b>01 · 总览控制台（LIVE）</b> — 统一共同目标 <code>265.3 ms</code>、VB-CABLE 自动路由隔离、手机扫码接入与曲目/全局音量遥控</sub>
</p>

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/dashboard-spatial.png" alt="多设备立体声与声场工作台" width="100%" />
      <br />
      <sub><b>多设备立体声与声场工作台</b><br />2.0 / 2.1 / 5.1 预设、LR24 分频、粉红噪声 dB 校准与 2D 声场图</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/dashboard-telemetry.png" alt="实时网络校验与漂移监控" width="100%" />
      <br />
      <sub><b>04 · 实时网络校验与漂移监控</b><br />手机端实测锁定 <code>+1.3 ms</code>（<code>+0 ppm</code>）、本机 WASAPI <code>+0.7 ms</code>（欠载 0）</sub>
    </td>
  </tr>
</table>

### 手机浏览器端（扫码即用 · 免安装 App）

<table>
  <tr>
    <td width="250" align="center" valign="middle">
      <img src="docs/screenshots/mobile-client.jpg" alt="RoomStage Lite 手机浏览器端" width="230" />
    </td>
    <td valign="middle">
      <h4>与桌面端统一的瑞士极简口袋控制台</h4>
      <ul>
        <li><b>零安装低延迟接入</b>：扫码即启 <code>HTTPS · AudioWorklet</code> 音频线程，支持<b>后台保活兼容路由</b>（锁屏/切后台不断连）。</li>
        <li><b>声道角色一目了然</b>：顶部实时徽章展示当前分配角色（如 <code>L · 左声道</code> / <code>SUB · 低音 ≤120Hz</code>），方便手持摆放定位。</li>
        <li><b>反向遥控电脑与全局音量</b>：手机直接切歌、暂停并同步调节全屋所有设备的全局音量。</li>
        <li><b>实时声学与误差遥测</b>：底部实时展示声学锚点 <code>+125.3 ms</code> 与 <code>±25 ms</code> 误差曲线（实测锁定 <code>+1.0 ms</code>），支持一键导出或回传单设备诊断日志。</li>
      </ul>
    </td>
  </tr>
</table>

---

## 为什么做 RoomStage Lite？

传统的多设备音频同步方案长期存在两难：

- **纯网络时钟同步（如普通局域网推流）**：只能测到网络往返时延（RTT），却**看不见**蓝牙编解码缓冲（120–260 ms）、手机浏览器/操作系统音频管线、DAC 硬件延迟以及 Wi-Fi 上下行链路不对称——结果电脑音箱和手机之间总带着恼人的回声与重影。
- **纯本机声学对齐工具**：只能对齐插在同一台电脑上的本机声卡或蓝牙音箱，无法把手里闲置的 iPhone / Android 手机通过浏览器扫码一起拉入声场。

**RoomStage Lite（全屋声场青春版）** 采用 **「统一路径播放前声学锚定 + 播放中实时网络校验与晶振锁定」** 双阶段同步架构，零云端依赖、纯局域网直连，把电脑多路本机输出、蓝牙音箱与多台手机统一收敛到 **±0.5 ~ 2.0 ms** 的听感零回声同步精度。

---

## 核心同步技术与声学架构

```mermaid
flowchart LR
    SYS["Windows 系统音频<br/>(VB-CABLE 虚拟隔离)"] --> CAP["WASAPI 48kHz 捕获<br/>20ms 帧写入"]
    CAP --> RING["主时间线环形缓冲<br/>MasterTimeline (4.0s)"]

    RING --> LOCAL["PC 多路本机 WASAPI 输出<br/>独立延迟读指针 + PI 微重采样"]
    RING --> ENC["零前瞻编码<br/>PCM16 / Stereo IMA-ADPCM"]
    ENC --> WS["局域网 WSS / WS<br/>携带主时钟时间戳"]

    WS --> CLK["手机端时钟引擎<br/>Min-25% RTT 包络 + Theil-Sen<br/>+ 当前时刻锚定时钟桥"]
    CLK --> WORKLET["AudioWorklet 音频线程<br/>双区 PI 无感微重采样 (±0.8%)"]

    LOCAL --> LR1["本地 LR24 空间分频 & dB 响度"]
    WORKLET --> LR2["端侧同相 LR24 分频 & dB 响度"]

    MIC["参考麦克风<br/>(电脑麦 / HTTPS 手机麦)"] -. "ESS 扫频 + GCC-PHAT<br/>测算真实物理延迟与锚点 Δ" .-> COORD["全局同步协调器<br/>T_common = max(设备延迟) + 安全余量"]
    COORD -. "下发统一目标延迟" .-> LOCAL
    COORD -. "下发目标延迟 + 锚点 Δ" .-> WORKLET
```

### 1. 统一路径播放前声学对齐（ESS Log-Chirp + GCC-PHAT）

<p align="center">
  <img src="docs/assets/anim-acoustic-sync.svg" alt="统一路径播放前声学对齐动画示意" width="100%" />
</p>

为什么必须做“统一路径”声学标定？因为每台发声设备的真实物理延迟由多层黑盒链路叠加而成：

$$
T_{\text{physical}, i} = T_{\text{host-schedule}} + T_{\text{net-down}, i} + T_{\text{os-buf}, i} + T_{\text{bt/dac}, i} + T_{\text{air}, i}
$$

RoomStage Lite 在播放前执行全自动声学测距，将上述所有不可观测延迟一次性吸收为精确标定值：

- **600–6000 Hz 指数对数扫频（ESS Log-Chirp）**：能量集中在中高频、避开室内 50/60 Hz 交流哼声与低频驻波，具备极高时间分辨率与信噪比；
- **带通 GCC-PHAT 广义互相关 + 直达声首峰检测**：在频域做相位加权白化（PHAT），显著锐化冲激响应主峰；针对房间桌面/墙面可能产生强于直达声的早期反射波，算法采用**能量自适应阈值 + 直达声首峰锁定**，避免误锁到回声峰（强反射仿真下直达声锁定误差 `0.00 ms`）；
- **3 点抛物线亚采样插值 + 多脉冲中值聚合**：在 48 kHz（单样本 20.8 µs）基础上实现亚采样级时延估计，每台设备连续发射 3 声脉冲并按中值与离群值剔除（MAD/spread 置信度评估）输出稳定延迟；
- **统一路径标定与代数消元（Unified-Path Anchoring）**：
  - 校准脉冲不走任何“旁路捷径”，而是**直接注入正式播放的主时间线与手机 `AudioWorklet` 缓冲管线**（固定标定调度延迟 $D_{\text{calib}}$），确保“测到的链路就是播放的链路”；
  - 通过参考麦克风测得脉冲实际到达时刻 $T_{\text{meas}, i}$ 后，自动解算出每台手机的**不可观测硬件与链路不对称锚点**：

    $$
    \Delta_{\text{anchor}, i} = T_{\text{meas}, i} - D_{\text{calib}} - T_{\text{mic-base}}
    $$

  - 所有设备共用同一参考麦克风基线 $T_{\text{mic-base}}$，麦克风自身的录音延迟在多设备求差时被严格消去；且支持**事后单台新增设备补测**而不破坏既有设备的对齐基线；
  - 参考麦克风同时支持 **Windows 本机麦克风** 与 **HTTPS 手机浏览器参考麦克风**（通过独立 `phone-mic-worklet.js` 上行采集）。

### 2. 播放中实时网络校验与长时零漂移锁定

<p align="center">
  <img src="docs/assets/anim-drift-and-spatial.svg" alt="长时晶振漂移锁定与跨端同相 LR24 分频动画示意" width="100%" />
</p>

声学标定解决的是“初始静态偏移”，而在长达数小时的连续播放中，真正决定会不会越听越飘的是**网络拥塞抖动**与**晶振频率偏差（不同设备的 48 kHz 晶振天然存在 10–100 ppm 频差，每小时可累积 36–360 ms 漂移）**。RoomStage Lite 通过四层机制彻底锁死漂移：

1. **最低 25% RTT 包络 + Theil-Sen 稳健时钟滤波（`RobustClockFilter`）**
   - 客户端周期性向主机发送轻量时间戳探测包，仅保留滑动窗口内 **RTT 最低的 25% 样本**（物理意义：排队延迟最接近零的“直达包”），天然过滤 Wi-Fi 突发拥塞毛刺与路由抖动；
   - 使用 **Theil-Sen 非参数中值斜率估计**实时求解主机与手机之间的相对晶振频偏（ppm），即便在 25% 突发 35–115 ms 拥塞毛刺下时钟估计误差仍控制在 `-0.155 ms` 内。
2. **当前时刻锚定时钟桥（Anchored Clock Bridge）**
   - 传统 Web Audio 同步常以“播放启动瞬间”为原点线性外推采样位置，经过数十分钟后微小浮点与晶振误差会累积放大，触发周期性的“锯齿漂移 + 强制跳帧”；
   - 本项目将 `AudioContext.currentTime` 与经过滤波的实时主机时钟在**当前时刻动态锚定**，彻底消除长时累积误差（1 小时连续仿真最大时钟桥误差仅 **`0.1577 ms`**）。
3. **双区 PI 无感微重采样控制器（`AudioWorklet` + 本机 WASAPI）**
   - 手机端在独立高优先级 `AudioWorklet` 音频线程内维护环形播放缓冲，读取指针按误差大小采用**双区 PI 比例-积分调速**：日常误差以 **±0.8% 以内**的音高无感微变速平滑追踪（人耳无法察觉音调变化），无需生硬丢帧或插静音；
   - Windows 本机多路 WASAPI 输出同样采用独立线程小数采样读指针 + ±0.5% PI 微重采样，解决“主板声卡 + 蓝牙音箱”多块异构声卡长期播放逐渐脱节的问题。
4. **全局共同目标 $T_{\text{common}}$ 调度与路由变更检测**
   - 同步协调器自动汇总矩阵内所有活跃设备（本机扬声器、蓝牙音箱、手机），以最慢设备延迟基准叠加可调抗抖动余量（默认 `60 ms`）作为全屋统一发声时间点：

     $$
     T_{\text{common}} = \max_{i}\left(T_{\text{base}, i}\right) + M_{\text{safety}}
     $$
   - 实时监测蓝牙耳机摘戴或手机音频路由突变事件，一旦硬件链路延迟突变立即在监控台给出重校提醒。

### 3. 零额外带宽的跨端同相分频（LR24）与等能量响度校准

在切换至 **「多设备立体声模式（SPATIAL）」** 时，软件不需要为每台设备单独编码或重复传输音频流：

- **单流广播 + 端侧同相 DSP**：局域网始终只传输一份 48 kHz 立体声流（**零额外网络带宽、零额外缓冲延迟**），每台电脑本机输出与手机端在本地按各自声道角色（`L / R / SUB / C / SL / SR / FULL`）实时完成矩阵混音与分频；
- **位级一致的 Linkwitz-Riley 4 阶（LR24, 24 dB/oct）分频**：Python 后端（`spatial_dsp.py`）与浏览器端（`audio-worklet.js` / `fallback-player.js`）采用完全一致的双级联 Butterworth（$Q = \sqrt{0.5}$）双二阶系数公式，自动化测试实测 **Python ↔ JS 逐样本最大误差 `0.00e+0`**。当电脑主音箱担任 `SUB` 低音炮、两台手机担任 `L / R` 卫星箱时，分频点（`60–200 Hz` 可调）严格同相叠加，不会因相位反转导致人声或低频塌陷；
- **校准自动旁路 + 等能量粉红噪声响度匹配**：执行声学对齐或单台试音时自动旁路空间分频器保证脉冲波形无畸变；内置专业功放同款的 **等 RMS 能量带限粉红噪声交替循环**（`左 ↔ 右` 与 `低音 ↔ 主箱`），配合每台设备 `-12.0 ~ +6.0 dB` 独立响度滑块，轻松把不同尺寸扬声器的听感响度调到一致。

### 4. 低延迟编解码与 Windows 声卡隔离

- **0 ms 前瞻延迟 Stereo IMA-ADPCM**：除无损 `PCM16` 外，内置每帧独立、无状态（丢包不连锁爆音）的 4:1 Stereo IMA-ADPCM 编解码器（Python 编码与浏览器 JS 解码位级一致，SNR > 35 dB），弱网环境下可降低 75% Wi-Fi 带宽占用；
- **VB-CABLE 自动检测与安全路由守卫**：启动即自动检测是否安装 `VB-Audio Virtual Cable`（未安装时顶部弹出安装引导并支持一键重检）；开启广播时通过 Windows `IPolicyConfig` COM 接口自动接管系统默认输出至 `CABLE Input` 防止本机直出产生回声，停止、退出甚至异常崩溃重启后均自动还原用户原扬声器。

### 自动化验证指标一览

| 验证模块 | 实测指标 | 对应测试套件 |
| :--- | :--- | :--- |
| **声学对齐（噪声 + 强反射）** | 加噪误差 `< 0.35 ms`；强墙面反射直达声锁定误差 **`0.00 ms`** | `tests/test_acoustic_dsp.py` |
| **蓝牙延迟 × Wi-Fi 不对称矩阵** | 9 组组合场景解算 $\Delta_{\text{anchor}}$ 残差 **`< 0.25 ms`** | `tests/test_sync_math.py` |
| **抗突发拥塞时钟滤波** | 25% 突发 35–115 ms 拥塞下误差 **`-0.155 ms`** | `tests/test_js_sync.mjs` |
| **1 小时连续播放时钟桥** | 3600 秒锚定时钟最大误差 **`0.1577 ms`** | `tests/test_js_sync.mjs` |
| **Python ↔ JS LR24 跨端分频** | 逐样本最大偏差 **`0.00e+0`**（位级一致）；L/R 串扰 `< -120 dB` | `tests/test_spatial_dsp.py` & `test_js_sync.mjs` |
| **端到端真机实测（见上方截图）** | iPhone 浏览器 `AudioWorklet` **`+0.7 ~ +1.4 ms`**（`+0 ppm`）；本机 WASAPI **`+0.7 ms`**（欠载 `0`） | 实机网络校验监控面板 |

---

## 核心功能清单

- **全设备混合矩阵**：同时驱动多台 Windows 本机输出（主板扬声器、蓝牙音箱、显示器音频、有线耳机）+ 多台局域网手机（iOS / Android 浏览器扫码即用，免装 App）。
- **播放前声学工作台**：支持全部设备一键对齐、勾选子集批量校准与单台独立补测，内置 3 声全矩阵同步验证拍与单台试音；支持电脑本机麦或 HTTPS 手机麦。
- **全屋音响 & 多设备立体声**：一键切换 `ALL FULL` 全屋音响与 `SPATIAL` 空间声场（`2.0 / 2.1 / 3.0 / 4.0 / 双倍立体声 / 5.1` 预设 + 左右互换 + 2D 实时声场图 + 粉红噪声 dB 响度校准）。
- **双端瑞士极简控制台 & 媒体遥控**：桌面端（PyWebView + 系统托盘）与手机端统一界面，双端均支持**跨设备全局音量**与 **Windows 正在播放曲目/切歌/暂停遥控**（兼容网易云、QQ音乐、Spotify、Apple Music、Chrome、Edge、PotPlayer 等）。
- **完备的日志与诊断工具**：每次启动自动刷新本次会话日志，支持一键原生「另存为」导出 `.log / .zip / .json`，手机端支持单设备诊断日志导出或一键回传至电脑日志目录。

---

## 快速上手（Windows 绿色便携版）

### 1. 下载与前置准备
- 前往 [**Releases**](https://github.com/hatsunemikusss/RoomStage-Lite/releases) 下载最新的 `RoomStage-Lite-v1.0.0-win64.zip` 并解压到任意目录。
- **强烈推荐安装免费虚拟声卡** [VB-Audio Virtual Cable](https://vb-audio.com/Cable/)（安装后重启一次电脑），用于自动隔离 Windows 系统默认输出、彻底避免电脑扬声器与手机之间的双重回声。（注：软件启动时也会自动检测，若未安装会在顶部提示并引导前往官网下载。）

### 2. 三步开听
1. **启动软件**：双击 `RoomStageLite.exe` 打开桌面控制台，勾选需要同步的电脑扬声器 / 蓝牙音箱。
2. **手机扫码加入**：手机连接与电脑相同的 Wi-Fi，扫描右侧 **HTTPS 二维码**（首次访问自签名证书点「高级 → 继续访问」），点击手机上的 **「开始收听」**。
3. **一键对齐并播放**：点击顶部 **「一键声学对齐」** 完成声学标定，随后点击 **「开始同步播放」**，打开任意音乐/视频播放器即可享受全屋合拍或 2.0 / 2.1 / 5.1 空间声场！

> 进阶调节：在 **「02 已连接设备」** 可单独改名、调音量与手动毫秒微调；在 **「01 总览控制台」** 顶部「播放模式」栏可实时切换全屋/多设备立体声、调整 LR24 分频点或启动左右粉红噪声响度平衡。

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
# 运行全部 51 项 Python 单元测试与协议集成测试
.\.venv\Scripts\python -m pytest -v tests/

# 运行浏览器端时钟滤波、ADPCM、1 小时锚定与 Python↔JS LR24 位级一致性测试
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
