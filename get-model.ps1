# Download a model into models\ and check its SHA-256.
#   .\get-model.ps1            default 7B Q4_K_M (about 4.7 GB)
#   .\get-model.ps1 lowram     1.5B Q4_K_M (about 1.1 GB)
#   .\get-model.ps1 bigbox     7B Q8_0 (about 8.1 GB)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # much faster downloads in Windows PowerShell
$dir = Join-Path $PSScriptRoot "models"
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$name = if ($args.Count -ge 1) { $args[0].ToLower() } else { "default" }
switch ($name) {
    "default" {
        $file = "qwen2.5-coder-7b-instruct-q4_k_m.gguf"
        $url = "https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/13fb94bfda8c8cf22497dc57b78f391a9acb426a/$file"
        $sha = "509287F78CB4D4CF6B3843734733B914B2C158E43E22A7F4BF5E963800894D3C"
        $sizeNote = "4.7 GB"
    }
    "lowram" {
        $file = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
        $url = "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/91cad51170dc346986eccefdc2dd33a9da36ead9/$file"
        $sha = "6A1A2EB6D15622BF3C96857206351BA97E1AF16C30D7A74EE38970E434E9407E"
        $sizeNote = "1.1 GB"
    }
    "bigbox" {
        $file = "qwen2.5-coder-7b-instruct-q8_0.gguf"
        $url = "https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/13fb94bfda8c8cf22497dc57b78f391a9acb426a/$file"
        $sha = "B36A4E1C3DDF2BA6FD5501B926128E5FC6430881CAAFF07E9629BD18F06F685F"
        $sizeNote = "8.1 GB"
    }
    default { throw "Unknown model '$name'. Use: default, lowram, or bigbox." }
}
$dest = Join-Path $dir $file
$part = "$dest.part"
if ((Test-Path $dest) -and ((Get-FileHash $dest -Algorithm SHA256).Hash -eq $sha)) {
    Write-Host "$file is already here and verified."; exit 0
}
Write-Host "Downloading $file ($sizeNote) from Hugging Face. This can take a while..."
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
