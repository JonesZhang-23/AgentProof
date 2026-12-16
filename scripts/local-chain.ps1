# Run from PowerShell. Environment settings are inherited by subsequent commands.
param(
    [ValidateRange(1024,65535)][int]$Port=18545,
    [ValidatePattern('^[A-Za-z0-9_-]+$')][string]$Name='chain-test'
)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$dir=Join-Path $root ".local/$Name"
$anvil=Join-Path $root 'contracts/node_modules/@foundry-rs/anvil-win32-amd64/bin/anvil.exe'
$python=Join-Path $root '.venv/Scripts/python.exe'
if (!(Test-Path $anvil)) {throw 'Run npm ci --prefix contracts first'}
if (!(Test-Path $python)) {throw 'Run uv sync first'}
if ($env:AGENTPROOF_SIGNING_KEY -or $env:AGENTPROOF_REGISTRY) {throw 'Local demo expects no external signer or registry override'}
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$env:AGENTPROOF_RPC_URL="http://127.0.0.1:$Port"
$env:AGENTPROOF_CHAIN_DIR=$dir
$pidFile=Join-Path $dir 'anvil.pid'
function Test-AgentProofRpc {
    try {
        $reply=Invoke-RestMethod -Uri $env:AGENTPROOF_RPC_URL -Method Post -ContentType 'application/json' -Body '{"jsonrpc":"2.0","method":"eth_chainId","params":[],"id":1}' -TimeoutSec 2
        return ($reply.result -eq '0x7a69')
    } catch { return $false }
}
if (!(Test-AgentProofRpc)) {
    $proc=Start-Process -FilePath $anvil -WorkingDirectory $dir -WindowStyle Hidden -PassThru -ArgumentList @(
        '--silent','--host','127.0.0.1','--port',"$Port",'--state','anvil.json','--state-interval','2'
    )
    for ($i=0; $i -lt 30; $i++) {
        Start-Sleep -Milliseconds 250
        if ($proc.HasExited) {throw "Anvil could not bind to port $Port or load the state"}
        if (Test-AgentProofRpc) {break}
    }
    if (!(Test-AgentProofRpc)) {throw "Anvil did not respond on port $Port"}
    Set-Content -LiteralPath $pidFile -Value $proc.Id
} elseif (!(Test-Path (Join-Path $dir 'registry-31337.txt'))) {
    throw 'An existing RPC has no trusted local registry file. Choose another port and directory.'
}
Push-Location (Join-Path $root 'backend')
try {
    & $python -m app.blockchain
    if ($LASTEXITCODE -ne 0) {throw 'Registry deployment or verification failed'}
} finally {Pop-Location}
Write-Output "Anvil ready on $env:AGENTPROOF_RPC_URL"

