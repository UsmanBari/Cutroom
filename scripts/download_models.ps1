# Downloads the free Kokoro-82M voice model (Apache 2.0) into .\models  (Windows PowerShell)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
Set-Location (Join-Path $PSScriptRoot "..")
New-Item -ItemType Directory -Force -Path models | Out-Null
$base = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1"
if (-not (Test-Path models\kokoro-v1.0.onnx)) { Invoke-WebRequest "$base/kokoro-v1.0.onnx" -OutFile models\kokoro-v1.0.onnx }
if (-not (Test-Path models\voices-v1.0.bin))  { Invoke-WebRequest "$base/voices-v1.0.bin"  -OutFile models\voices-v1.0.bin }
Write-Host "models ready"
