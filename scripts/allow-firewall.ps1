# Run as Administrator to allow SyncWave LAN ports on Windows Private network only.
param(
    [int]$HttpsPort = 8443,
    [int]$HttpPort = 8080
)

$ErrorActionPreference = "Stop"

Write-Host "Adding Windows Firewall inbound rules for SyncWave (Private profile, LocalSubnet)..." -ForegroundColor Cyan

New-NetFirewallRule -DisplayName "SyncWave HTTPS ($HttpsPort)" `
    -Direction Inbound -Action Allow -Protocol TCP -LocalPort $HttpsPort `
    -Profile Private -RemoteAddress LocalSubnet -ErrorAction SilentlyContinue | Out-Null

New-NetFirewallRule -DisplayName "SyncWave HTTP ($HttpPort)" `
    -Direction Inbound -Action Allow -Protocol TCP -LocalPort $HttpPort `
    -Profile Private -RemoteAddress LocalSubnet -ErrorAction SilentlyContinue | Out-Null

New-NetFirewallRule -DisplayName "SyncWave mDNS (UDP 5353)" `
    -Direction Inbound -Action Allow -Protocol UDP -LocalPort 5353 `
    -Profile Private -RemoteAddress LocalSubnet -ErrorAction SilentlyContinue | Out-Null

Write-Host "Done! Firewall rules created for Private LocalSubnet." -ForegroundColor Green
