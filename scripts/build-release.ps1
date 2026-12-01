# Build Windows x64 portable release ZIP for RoomStage Lite (全屋声场青春版).
param(
    [string]$Version = "v1.0.0",
    [string]$PythonExe = ".\.venv\Scripts\python.exe"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RepoRoot

if (-not (Test-Path $PythonExe)) {
    $PythonExe = "python"
}

Write-Host "[1/5] Generating application icon..." -ForegroundColor Cyan
& $PythonExe "scripts/generate_icon.py"
if ($LASTEXITCODE -ne 0) { throw "Icon generation failed" }

Write-Host "[2/5] Checking PyInstaller..." -ForegroundColor Cyan
& $PythonExe -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('PyInstaller') else 1)"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing PyInstaller..." -ForegroundColor Yellow
    & $PythonExe -m pip install "pyinstaller>=6.10.0"
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller installation failed" }
}

Write-Host "[3/5] Building PyInstaller --onedir bundle..." -ForegroundColor Cyan
& $PythonExe -m PyInstaller --clean --noconfirm "RoomStageLite.spec"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }

$OutDir = Join-Path $RepoRoot "dist\RoomStageLite"
if (-not (Test-Path (Join-Path $OutDir "RoomStageLite.exe"))) {
    throw "Expected output executable not found at $OutDir\RoomStageLite.exe"
}

Write-Host "[4/5] Staging firewall helper, .NET config, LICENSE, and quick-start guide..." -ForegroundColor Cyan
$ScriptsOut = Join-Path $OutDir "scripts"
New-Item -ItemType Directory -Force -Path $ScriptsOut | Out-Null
Copy-Item -Force (Join-Path $RepoRoot "scripts\allow-firewall.ps1") (Join-Path $ScriptsOut "allow-firewall.ps1")
if (Test-Path (Join-Path $RepoRoot "LICENSE")) {
    Copy-Item -Force (Join-Path $RepoRoot "LICENSE") (Join-Path $OutDir "LICENSE")
}

# Allow .NET Framework CLR (pythonnet / pywebview) to load DLLs extracted from downloaded ZIPs (Mark of the Web)
$ExeConfig = @"
<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <runtime>
    <loadFromRemoteSources enabled="true" />
  </runtime>
</configuration>
"@
[System.IO.File]::WriteAllText((Join-Path $OutDir "RoomStageLite.exe.config"), $ExeConfig, (New-Object System.Text.UTF8Encoding($false)))

$QuickStart = @"
RoomStage Lite（全屋声场青春版） $Version — Windows 绿色便携版
================================================================

1. 直接双击 RoomStageLite.exe 启动桌面控制台。
   - 若 Windows SmartScreen 首次提示“未知发布者”，这是因为开源软件未购买商业签名证书，
     点击「更多信息 -> 仍要运行」即可。
2. 推荐安装免费虚拟声卡 VB-Audio Virtual Cable (https://vb-audio.com/Cable/)，
   以便自动隔离系统默认输出，避免本机回声。
3. 若局域网手机扫码打不开页面，请右键以管理员身份运行 scripts\allow-firewall.ps1，
   仅在 Windows 专用网络放行局域网音频端口（默认 8443 / 8080）。
4. 配置文件与日志保存于：%LOCALAPPDATA%\RoomStageLite\
   遇到同步问题可在「05 系统设置 -> 保存日志…」另存为报告并在 GitHub 提交 Issue。

开源主页：https://github.com/hatsunemikusss/RoomStage-Lite
许可证：GNU General Public License v3.0 (GPL-3.0)
"@
[System.IO.File]::WriteAllText((Join-Path $OutDir "使用说明.txt"), $QuickStart, (New-Object System.Text.UTF8Encoding($false)))

Write-Host "[5/5] Creating portable ZIP and SHA256 checksum..." -ForegroundColor Cyan
$ZipName = "RoomStage-Lite-$Version-win64.zip"
$ZipPath = Join-Path $RepoRoot "dist\$ZipName"
if (Test-Path $ZipPath) { Remove-Item -Force $ZipPath }
Compress-Archive -Path $OutDir -DestinationPath $ZipPath -CompressionLevel Optimal

$Hash = (Get-FileHash -Algorithm SHA256 -Path $ZipPath).Hash.ToLowerInvariant()
$ShaPath = "$ZipPath.sha256"
[System.IO.File]::WriteAllText($ShaPath, "$Hash  $ZipName`n", (New-Object System.Text.UTF8Encoding($false)))

$SizeMB = [Math]::Round((Get-Item $ZipPath).Length / 1MB, 1)
Write-Host "Build complete!" -ForegroundColor Green
Write-Host "  ZIP    : $ZipPath ($SizeMB MB)"
Write-Host "  SHA256 : $Hash"
