<#
.SYNOPSIS
    Deletes all AWS resources created for UC06 after evaluation (Criterion 7 proof).
#>
param(
    [string]$ProjectName = "it317e-feedback-api",
    [ValidateSet("dev", "prod")]
    [string]$Environment = "dev",
    [string]$Region = "ap-south-1",
    [string]$Profile = "",
    [string]$SecOpsProfile = "",
    [string]$ApiProfile = ""
)

$ErrorActionPreference = "Stop"

$pArgs = @()
if (-not [string]::IsNullOrWhiteSpace($Profile)) {
    $pArgs = @("--profile", $Profile)
}
$secArgs = $pArgs
if (-not [string]::IsNullOrWhiteSpace($SecOpsProfile)) {
    $secArgs = @("--profile", $SecOpsProfile)
}
$apiArgs = $pArgs
if (-not [string]::IsNullOrWhiteSpace($ApiProfile)) {
    $apiArgs = @("--profile", $ApiProfile)
}

$appStack = "$ProjectName-$Environment"
$pipelineStack = "$ProjectName-$Environment-pipeline"
$accountId = (aws sts get-caller-identity --query Account --output text @pArgs).Trim()
$artifactBucket = "$ProjectName-$Environment-artifacts-$accountId-$Region"
$ssmParam = "/$ProjectName/$Environment/admin-key"

$deployRoleName = "$ProjectName-$Environment-cfn-deploy-role"
$ErrorActionPreference = "Continue"
$deployRoleArn = (aws iam get-role --role-name $deployRoleName --query Role.Arn --output text @pArgs 2>$null)
$hasDeployRole = ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($deployRoleArn))
$ErrorActionPreference = "Stop"

Write-Host "1. Deleting Application Stack: $appStack ..." -ForegroundColor Cyan
if ($hasDeployRole) {
    aws cloudformation delete-stack --stack-name $appStack --role-arn $deployRoleArn.Trim() --region $Region @pArgs
} else {
    aws cloudformation delete-stack --stack-name $appStack --region $Region @pArgs
}
aws cloudformation wait stack-delete-complete --stack-name $appStack --region $Region @pArgs
Write-Host "   Application stack deleted." -ForegroundColor Green

Write-Host "2. Emptying Versioned S3 Artifact Bucket: $artifactBucket ..." -ForegroundColor Cyan
$ErrorActionPreference = "Continue"
aws s3api head-bucket --bucket $artifactBucket --region $Region @pArgs 2>$null
$bucketFound = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = "Stop"

if ($bucketFound) {
    $versionsJson = aws s3api list-object-versions --bucket $artifactBucket --output json @pArgs | ConvertFrom-Json
    $objectsToDelete = @()
    if ($versionsJson.Versions) {
        foreach ($v in $versionsJson.Versions) {
            $objectsToDelete += @{ Key = $v.Key; VersionId = $v.VersionId }
        }
    }
    if ($versionsJson.DeleteMarkers) {
        foreach ($d in $versionsJson.DeleteMarkers) {
            $objectsToDelete += @{ Key = $d.Key; VersionId = $d.VersionId }
        }
    }
    for ($i = 0; $i -lt $objectsToDelete.Count; $i += 1000) {
        $end = [Math]::Min($i + 999, $objectsToDelete.Count - 1)
        $batch = @{ Objects = $objectsToDelete[$i..$end]; Quiet = $true } | ConvertTo-Json -Depth 5 -Compress
        $tempFile = [System.IO.Path]::GetTempFileName()
        try {
            Set-Content -Path $tempFile -Value $batch -Encoding Ascii
            aws s3api delete-objects --bucket $artifactBucket --delete "file://$tempFile" --region $Region @pArgs | Out-Null
        }
        finally {
            Remove-Item $tempFile -ErrorAction SilentlyContinue
        }
    }
    Write-Host "   Bucket emptied ($($objectsToDelete.Count) object versions/markers removed)." -ForegroundColor Green
} else {
    Write-Host "   Bucket not found or already deleted." -ForegroundColor Yellow
}

Write-Host "3. Deleting Pipeline Stack: $pipelineStack ..." -ForegroundColor Cyan
aws cloudformation delete-stack --stack-name $pipelineStack --region $Region @pArgs
aws cloudformation wait stack-delete-complete --stack-name $pipelineStack --region $Region @pArgs
Write-Host "   Pipeline stack deleted." -ForegroundColor Green

Write-Host "4. Deleting SSM SecureString parameter (if present): $ssmParam ..." -ForegroundColor Cyan
$ErrorActionPreference = "Continue"
aws ssm delete-parameter --name $ssmParam --region $Region @secArgs 2>$null
$ErrorActionPreference = "Stop"
Write-Host "`n5. Verification Snapshot (Screenshot this for Criterion 7):" -ForegroundColor Yellow
$ErrorActionPreference = "Continue"
aws cloudformation list-stacks --stack-status-filter CREATE_COMPLETE UPDATE_COMPLETE ROLLBACK_COMPLETE --region $Region @pArgs --query "StackSummaries[?contains(StackName, '$ProjectName')].StackName"
aws lambda list-functions --region $Region @apiArgs --query "Functions[?contains(FunctionName, '$ProjectName')].FunctionName"
aws dynamodb list-tables --region $Region @apiArgs --query "TableNames[?contains(@, '$ProjectName')]"
$ErrorActionPreference = "Stop"
