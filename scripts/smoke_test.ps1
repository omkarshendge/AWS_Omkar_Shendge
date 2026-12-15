param(
    [string]$BaseUrl = "https://zzty8g45zf.execute-api.ap-south-1.amazonaws.com",
    [string]$WebhookSecret = ""
)

$ErrorActionPreference = "Stop"
$Headers = @{ "Content-Type" = "application/json" }
if ($WebhookSecret) {
    $Headers["x-webhook-secret"] = $WebhookSecret
}

Write-Host "1. GET /v1/health"
Invoke-RestMethod -Method Get -Uri "$BaseUrl/v1/health" | ConvertTo-Json -Depth 4

Write-Host "`n2. GET /v1/places"
Invoke-RestMethod -Method Get -Uri "$BaseUrl/v1/places" | ConvertTo-Json -Depth 4

Write-Host "`n3. POST /v1/chat"
$ChatBody = @{
    userPhone    = "+919999999999"
    message      = "Suggest a 1-day historical trip in Pune"
    language     = "en"
    includeVoice = $true
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$BaseUrl/v1/chat" -Headers $Headers -Body $ChatBody | ConvertTo-Json -Depth 4

Write-Host "`n4. POST /v1/voice"
$VoiceBody = @{
    text     = "Welcome to the Local Tourism Guide."
    language = "en"
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$BaseUrl/v1/voice" -Headers $Headers -Body $VoiceBody | ConvertTo-Json -Depth 4
