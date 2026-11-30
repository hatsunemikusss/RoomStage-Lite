# SyncWave

多设备**播放前声学对齐** + **实时网络校验与漂移锁定**的 Windows 局域网音频同步软件。

同时支持**多台电脑本机输出设备**（主板扬声器、蓝牙音箱、有线耳机、显示器音频等）与**多台局域网手机浏览器扫码免安装接入**，在开始播放前实测每一台设备的真实物理声学延迟，并在长时间播放中持续通过网络校时与微重采样保持亚毫秒级合拍。

---

## 核心特性

- **统一路径播放前声学对齐（ESS 对数扫频 + GCC-PHAT）**
  - 电脑本机输出与手机端使用与实时播放完全一致的音频链路进行声学脉冲测量，直接消除硬件 DAC、蓝牙编解码、Wi-Fi 非对称与参考麦延迟。
  - 支持**电脑本机麦克风**或 **HTTPS 手机浏览器麦克风**作为参考麦。
  - 支持全部设备一键对齐、勾选子集批量校准以及单设备独立校准（保持统一麦克风基线），并提供全设备同步验证拍与单台试音。
- **实时网络校时与微重采样漂移锁定**
  - 手机端基于 `RobustClockFilter`（最小延迟包络 + Theil-Sen 晶振漂移估计）与当前时刻锚定时钟桥，避免长时播放时钟漂移或跳变。
  - `AudioWorklet` + 双区 PI 微重采样（±0.8% 无感调速）持续吸收 Wi-Fi 抖动；HTTP 环境自动回退至兼容调度播放器。
  - 48kHz Int16 无损 PCM 与 4:1 无状态立体声 IMA-ADPCM 两种零编码延迟传输模式按需切换。
- **安全自动隔离默认声卡**
  - 支持配合 VB-CABLE 自动切换 Windows 默认输出至 `CABLE Input` 进行回环捕获，并在停止播放、退出软件或异常重启后自动还原系统原默认扬声器。
- **双端瑞士风格控制台与媒体遥控**
  - 桌面端（PyWebView + 系统托盘）与手机端统一采用瑞士国际主义风格界面。
  - 支持每台设备独立音量、静音、毫秒微调、自定义改名，以及跨设备**全局音量控制**与 **Windows 正在播放曲目遥控**（上一首 / 播放·暂停 / 下一首）。
- **会话日志与单设备诊断导出**
  - 每次启动自动覆盖本次会话的运行日志与遥测日志；桌面端支持原生「另存为」导出 `.log / .zip / .json`，手机端支持导出单设备日志或一键上传到电脑日志目录。

---

## 运行环境

- Windows 10 / 11 (x64)
- Python 3.12+
- 推荐安装 [VB-Audio Virtual Cable](https://vb-audio.com/Cable/) 用于捕获系统音频而不与本机物理扬声器产生回声

---

## 快速开始

```powershell
# 1. 创建虚拟环境并安装依赖
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# 2. 启动桌面端（也可直接双击 run.bat）
.\.venv\Scripts\python main.py

# 或以纯浏览器模式启动（不使用桌面壳窗口）
.\.venv\Scripts\python main.py --browser
```

> 若局域网手机扫码无法访问，可右键以管理员身份运行 [`scripts/allow-firewall.ps1`](scripts/allow-firewall.ps1)，仅在 Windows 专用网络配置下放行 SyncWave 端口。

---

## 使用流程

1. **接入设备**：在桌面端勾选需要参与同步的电脑本机输出设备；手机连接同一 Wi-Fi，扫描桌面端 **HTTPS 二维码**并点击「开始收听」。
2. **声学对齐**：点击「一键声学对齐」，将参考麦克风置于听音位，等待各设备依次发出扫频脉冲完成标定；可点击「试听同步验证拍」用人耳复核合拍效果。
3. **开始同步播放**：点击「开始同步播放」，所有本机输出与手机自动按共同目标延迟合拍出声。

---

## 运行测试

```powershell
# Python 单元测试与协议集成测试
.\.venv\Scripts\python -m pytest -v tests/

# 前端时钟滤波、微重采样、ADPCM 与长时锚定仿真测试
node tests/test_js_sync.mjs
```

---

## 项目结构

```text
SyncWave/
├── main.py                      # 入口脚本
├── run.bat                      # Windows 一键启动脚本
├── scripts/
│   └── allow-firewall.ps1       # 可选局域网防火墙放行脚本
├── syncwave/
│   ├── engine.py                # 核心调度引擎
│   ├── config.py                # 配置与标定缓存持久化
│   ├── logging_utils.py         # 会话日志、遥测与另存为打包
│   ├── media_control.py         # Windows GSMTC 曲目读取与媒体键控制
│   ├── audio/                   # PortAudio COM Actor、WASAPI 捕获、时间轴、ADPCM、多路输出
│   ├── acoustic/                # ESS 扫频、GCC-PHAT、麦克风采集与声学校准器
│   ├── sync/                    # 时钟滤波与多设备延迟协调器
│   ├── network/                 # FastAPI HTTP/HTTPS + WebSocket、局域网证书与 mDNS
│   ├── desktop/                 # PyWebView 桌面窗口与系统托盘
│   └── web/
│       ├── dashboard/           # 桌面端总控台前端
│       └── client/              # 手机端接收器与 AudioWorklet 播放器
└── tests/                       # Python & Node.js 自动化测试
```
