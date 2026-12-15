param(
    [string]$Profile = "tourism-dev",
    [string]$Region = "ap-south-1",
    [string]$StackName = "tourism-guide-dev"
)

$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $PSScriptRoot
$DistDir = Join-Path $RootDir "dist"
$ZipPath = Join-Path $DistDir "lambda.zip"
$TemplatePath = Join-Path $RootDir "infra\template.yaml"

Write-Host "1. Packaging Lambda source from $RootDir\src ..."
New-Item -ItemType Directory -Force -Path $DistDir | Out-Null
if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }

$BuildDir = Join-Path $DistDir "pkg"
if (Test-Path $BuildDir) { Remove-Item $BuildDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $BuildDir | Out-Null

Copy-Item -Path (Join-Path $RootDir "src") -Destination (Join-Path $BuildDir "src") -Recurse
Get-ChildItem -Path $BuildDir -Include "__pycache__" -Recurse -Directory | Remove-Item -Recurse -Force

Compress-Archive -Path (Join-Path $BuildDir "*") -DestinationPath $ZipPath -Force
Write-Host "Created $ZipPath"

Write-Host "2. Deploying CloudFormation stack '$StackName' in $Region ..."
aws cloudformation deploy `
    --template-file $TemplatePath `
    --stack-name $StackName `
    --capabilities CAPABILITY_NAMED_IAM `
    --profile $Profile `
    --region $Region

if ($LASTEXITCODE -ne 0) { throw "CloudFormation deploy failed." }

Write-Host "3. Updating Lambda function code ..."
aws lambda update-function-code `
    --function-name "tourism-guide-api" `
    --zip-file "fileb://$ZipPath" `
    --profile $Profile `
    --region $Region | Out-Null

if ($LASTEXITCODE -ne 0) { throw "Lambda code update failed." }

Write-Host "4. Stack outputs:"
aws cloudformation describe-stacks `
    --stack-name $StackName `
    --query "Stacks[0].Outputs" `
    --output table `
    --profile $Profile `
    --region $Region
