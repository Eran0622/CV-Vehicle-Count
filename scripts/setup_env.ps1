<#
.SYNOPSIS
    Windows 一键配置 vehicle_counter 运行环境。
.DESCRIPTION
    在项目根目录创建 .venv，安装 PyTorch(cu118)、Ultralytics 源码、依赖、Gradio 与本项目。
    如需 CPU 版 PyTorch，把 -TorchIndex 改为 https://download.pytorch.org/whl/cpu 并去掉 +cu118。
.EXAMPLE
    pwsh -File scripts\setup_env.ps1
#>
param(
    [string]$Python = "python",
    [string]$TorchVersion = "2.7.1+cu118",
    [string]$TorchVisionVersion = "0.22.1+cu118",
    [string]$TorchIndex = "https://download.pytorch.org/whl/cu118",
    [string]$PipIndex = "",
    [switch]$SkipUltralyticsClone
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
Write-Host "[setup] 项目根目录: $Root"

$pip = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $pip)) {
    Write-Host "[setup] 创建虚拟环境 .venv"
    & $Python -m venv .venv
}
$py = Join-Path $Root ".venv\Scripts\python.exe"
$pipArgs = @()
if ($PipIndex) { $pipArgs = @("--index-url", $PipIndex) }

Write-Host "[setup] 安装 PyTorch $TorchVersion"
& $py -m pip install $pipArgs "torch==$TorchVersion" "torchvision==$TorchVisionVersion" --index-url $TorchIndex

if (-not $SkipUltralyticsClone) {
    if (-not (Test-Path "vendor\ultralytics\pyproject.toml")) {
        Write-Host "[setup] 克隆 Ultralytics 官方源码到 vendor/ultralytics"
        New-Item -ItemType Directory -Path vendor -Force | Out-Null
        git clone --depth 1 https://github.com/ultralytics/ultralytics.git vendor/ultralytics
    }
}
Write-Host "[setup] 安装 Ultralytics（可编辑模式，不重装依赖）"
& $py -m pip install --no-deps --no-build-isolation -e vendor\ultralytics

Write-Host "[setup] 安装运行依赖（含 gradio / pytest）"
& $py -m pip install $pipArgs -r requirements.txt

Write-Host "[setup] 安装本项目（可编辑模式）"
& $py -m pip install --no-deps --no-build-isolation -e .

Write-Host "[setup] 冒烟测试"
& $py -m pytest tests -q

if (-not (Test-Path "data\yolo11n.pt")) {
    Write-Host "[setup] 未找到 data/yolo11n.pt，首次运行时会自动下载（或手动放入该路径）"
}
Write-Host "[setup] 完成。示例：.\.venv\Scripts\python.exe -m vehicle_counter run --config configs/default.yaml --out outputs/demo"