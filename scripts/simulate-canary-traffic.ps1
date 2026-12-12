<#
.SYNOPSIS
    Sends a controlled burst of requests during a CodeDeploy Canary deployment
    to observe 90/10 traffic splitting or trigger the CloudWatch Error Alarm.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$ApiBaseUrl,
    [ValidateSet("health", "feedback")]
    [string]$Endpoint = "feedback",
    [int]$Count = 25,
    [int]$DelayMs = 200
)

$ErrorActionPreference = "Continue"
$targetUrl = "$($ApiBaseUrl.TrimEnd('/'))/$Endpoint"

$statusCounts = @{}
$versionCounts = @{}

Write-Host "Sending $Count GET requests to $targetUrl ..." -ForegroundColor Cyan

for ($i = 1; $i -le $Count; $i++) {
    try {
        $resp = Invoke-WebRequest -Uri $targetUrl -Method Get -UseBasicParsing -TimeoutSec 10
        $code = [string]$resp.StatusCode
        $appVer = $resp.Headers["X-App-Version"]
        $fnVer = $resp.Headers["X-Lambda-Version"]
        if (-not $appVer) { $appVer = "unknown" }
        if (-not $fnVer) { $fnVer = "unknown" }

        $key = "v$appVer (lambda:$fnVer)"
        $statusCounts[$code] = ($statusCounts[$code] -as [int]) + 1
        $versionCounts[$key] = ($versionCounts[$key] -as [int]) + 1

        Write-Host ("[{0:D2}/{1:D2}] HTTP {2} | {3}" -f $i, $Count, $code, $key) -ForegroundColor Green
    }
    catch {
        $code = "ERR"
        if ($_.Exception.Response) {
            $code = [string][int]$_.Exception.Response.StatusCode
        }
        $statusCounts[$code] = ($statusCounts[$code] -as [int]) + 1
        Write-Host ("[{0:D2}/{1:D2}] HTTP {2} | Error response (triggers CloudWatch alarm)" -f $i, $Count, $code) -ForegroundColor Red
    }

    if ($DelayMs -gt 0 -and $i -lt $Count) {
        Start-Sleep -Milliseconds $DelayMs
    }
}

Write-Host "`n=== Traffic Summary ===" -ForegroundColor Yellow
$statusCounts.GetEnumerator() | ForEach-Object { Write-Host "HTTP $($_.Key): $($_.Value)" }
$versionCounts.GetEnumerator() | ForEach-Object { Write-Host "Version $($_.Key): $($_.Value)" }

