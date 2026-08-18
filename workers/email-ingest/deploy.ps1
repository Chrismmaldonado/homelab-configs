param([Parameter(Mandatory=$true)][string]$WorkersToken)
$env:CLOUDFLARE_API_TOKEN = $WorkersToken
$env:CLOUDFLARE_ACCOUNT_ID = "b049b28a9216c24330e70045576d784f"
Set-Location "C:\Users\chris\homelab-configs\workers\email-ingest"
npx wrangler deploy
# Put secrets
$ingest = (Get-Content "C:\Users\chris\.cursor\homelab\secrets.env" | Where-Object { $_ -match "^MAIL_INGEST_TOKEN=" }) -replace "^MAIL_INGEST_TOKEN=",""
$ingest | npx wrangler secret put INGEST_TOKEN
"chrismaldonado9450@gmail.com" | npx wrangler secret put FALLBACK_EMAIL