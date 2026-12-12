<#
.SYNOPSIS
    Creates the KMS-encrypted SSM SecureString admin key without committing secrets to Git.
#>
param(
    [string]$ProjectName = "it317e-feedback-api",
    [ValidateSet("dev", "prod")]
    [string]$Environment = "dev",
    [string]$Region = "ap-south-1",
    [string]$Profile = "",
    [string]$AdminKey
)

$ErrorActionPreference = "Stop"

if (-not $AdminKey) {
    $secure = Read-Host -Prompt "Enter a strong X-Admin-Key value for DELETE /feedback/{id}" -AsSecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try {
        $AdminKey = [Runtime.InteropServices.Marshal]::PtrToStringAuto($ptr)
    }
    finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
    }
}

if ([string]::IsNullOrWhiteSpace($AdminKey)) {
    throw "AdminKey cannot be empty."
}

$paramName = "/$ProjectName/$Environment/admin-key"
Write-Host "Writing encrypted SSM SecureString parameter: $paramName ($Region)..." -ForegroundColor Cyan

$profileArgs = @()
if (-not [string]::IsNullOrWhiteSpace($Profile)) {
    $profileArgs = @("--profile", $Profile)
}

aws ssm put-parameter `
    --name $paramName `
    --description "Admin moderation key for DELETE /feedback/{id} (KMS encrypted via alias/aws/ssm)" `
    --type SecureString `
    --key-id "alias/aws/ssm" `
    --value $AdminKey `
    --overwrite `
    --region $Region `
    @profileArgs | Out-Null

Write-Host "Done. Set this key locally in your Postman environment ('admin_key') - never commit it to Git." -ForegroundColor Green

