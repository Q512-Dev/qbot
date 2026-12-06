# Download the default model into models\ and check its SHA-256.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # much faster downloads in Windows PowerShell
$dir = Join-Path $PSScriptRoot "models"
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$file = "qwen2.5-coder-7b-instruct-q4_k_m.gguf"
$url = "https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/13fb94bfda8c8cf22497dc57b78f391a9acb426a/$file"
$sha = "509287F78CB4D4CF6B3843734733B914B2C158E43E22A7F4BF5E963800894D3C"
$dest = Join-Path $dir $file
$part = "$dest.part"
if ((Test-Path $dest) -and ((Get-FileHash $dest -Algorithm SHA256).Hash -eq $sha)) {
    Write-Host "$file is already here and verified."; exit 0
}
Write-Host "Downloading $file (4.7 GB) from Hugging Face. This can take a while..."
if (Get-Command curl.exe -ErrorAction SilentlyContinue) {
    & curl.exe -L --fail -C - -o $part $url
    if ($LASTEXITCODE -ne 0) { throw "download failed (curl exit $LASTEXITCODE); run again to resume" }
} else {
    Invoke-WebRequest -Uri $url -OutFile $part -UseBasicParsing
}
Write-Host "Checking SHA-256..."
if ((Get-FileHash $part -Algorithm SHA256).Hash -ne $sha) {
    Remove-Item $part; throw "SHA-256 mismatch; the download was removed. Run again."
}
Move-Item -Force $part $dest
Write-Host "Done: models\$file"
