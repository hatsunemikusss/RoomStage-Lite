# Run as Administrator to allow RoomStage Lite LAN ports on Windows Private network only.
param(
    [int]$HttpsPort = 8443,
    [int]$HttpPort = 8080
)

$ErrorActionPreference = "Stop"

Write-Host "Adding Windows Firewall inbound rules for RoomStage Lite (Private profile, LocalSubnet)..." -ForegroundColor Cyan

New-NetFirewallRule -DisplayName "RoomStage Lite HTTPS ($HttpsPort)" `
    -Direction Inbound -Action Allow -Protocol TCP -LocalPort $HttpsPort `
    -Profile Private -RemoteAddress LocalSubnet -ErrorAction SilentlyContinue | Out-Null

New-NetFirewallRule -DisplayName "RoomStage Lite HTTP ($HttpPort)" `
    -Direction Inbound -Action Allow -Protocol TCP -LocalPort $HttpPort `
    -Profile Private -RemoteAddress LocalSubnet -ErrorAction SilentlyContinue | Out-Null

New-NetFirewallRule -DisplayName "RoomStage Lite mDNS (UDP 5353)" `
    -Direction Inbound -Action Allow -Protocol UDP -LocalPort 5353 `
    -Profile Private -RemoteAddress LocalSubnet -ErrorAction SilentlyContinue | Out-Null

Write-Host "Done! Firewall rules created for Private LocalSubnet." -ForegroundColor Green
