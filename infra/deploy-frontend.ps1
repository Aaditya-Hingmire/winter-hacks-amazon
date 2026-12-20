# Build the React frontend against the deployed API and publish it on AWS Amplify Hosting.
#
#   cd infra
#   .\deploy-frontend.ps1                 # after "sam deploy" has created the backend stack
#
# Why a manual (zip) deployment and not a GitHub-connected Amplify app?  It needs no console
# clicks or GitHub authorisation, and it always ships exactly what is in your working copy.
# Re-run this script whenever the frontend changes.
param(
    [string]$Region = "ap-south-1",
    [string]$Stack = "shaadi-seating-solver",
    [string]$AppName = "shaadi-seating-solver",
    [string]$Branch = "main"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

# 1. The API URL comes from the SAM stack's outputs, so it is never typed by hand.
$api = aws cloudformation describe-stacks --region $Region --stack-name $Stack `
    --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue" --output text
if (-not $api) { throw "No ApiUrl output on stack $Stack. Run 'sam deploy' first." }
Write-Host "API: $api"

# 2. Build. Vite bakes VITE_API_URL into the bundle at build time.
Push-Location (Join-Path $root "frontend")
try {
    $env:VITE_API_URL = $api
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "npm run build failed" }
} finally {
    Remove-Item Env:VITE_API_URL -ErrorAction SilentlyContinue
    Pop-Location
}

# 3. Zip dist/ with forward-slash paths (Compress-Archive on Windows PowerShell 5.1 writes
#    backslashes, which Amplify does not accept as folders).
$zip = Join-Path ([IO.Path]::GetTempPath()) "shaadi-frontend.zip"
if (Test-Path $zip) { Remove-Item $zip }
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$dist = (Resolve-Path (Join-Path $root "frontend\dist")).Path
$archive = [IO.Compression.ZipFile]::Open($zip, "Create")
try {
    Get-ChildItem $dist -Recurse -File | ForEach-Object {
        $name = $_.FullName.Substring($dist.Length + 1).Replace("\", "/")
        [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $_.FullName, $name) | Out-Null
    }
} finally { $archive.Dispose() }

# 4. Create the Amplify app and branch the first time; reuse them afterwards.
$app = aws amplify list-apps --region $Region --query "apps[?name=='$AppName'].appId" --output text
if (-not $app) {
    $app = aws amplify create-app --region $Region --name $AppName --platform WEB --query "app.appId" --output text
}
$hasBranch = aws amplify list-branches --region $Region --app-id $app --query "branches[?branchName=='$Branch'].branchName" --output text
if (-not $hasBranch) {
    aws amplify create-branch --region $Region --app-id $app --branch-name $Branch --stage PRODUCTION | Out-Null
}

# 5. Upload the zip and start the deployment, then wait for it to finish.
$d = aws amplify create-deployment --region $Region --app-id $app --branch-name $Branch --output json | ConvertFrom-Json
Invoke-WebRequest -Uri $d.zipUploadUrl -Method Put -InFile $zip -ContentType "application/zip" -UseBasicParsing | Out-Null
aws amplify start-deployment --region $Region --app-id $app --branch-name $Branch --job-id $d.jobId | Out-Null
do {
    Start-Sleep 5
    $status = aws amplify get-job --region $Region --app-id $app --branch-name $Branch --job-id $d.jobId `
        --query "job.summary.status" --output text
    Write-Host "Deployment: $status"
} while ($status -notin "SUCCEED", "FAILED", "CANCELLED")
if ($status -ne "SUCCEED") { throw "Amplify deployment $status" }
Write-Host "Live at https://$Branch.$app.amplifyapp.com"
