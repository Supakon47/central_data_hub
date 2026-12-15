<#
.SYNOPSIS
Starts Central Data Hub after Docker Desktop is ready.

.DESCRIPTION
This script is safe to run repeatedly. It does not rebuild images, delete
containers, alter source data, or expose the application to the Internet.
It starts Docker Desktop if needed, then the normal Compose stack and, when
present, the local Google Sheets override kept outside Git. When the web page
answers it shows a Windows notification; clicking it opens the page.
#>

[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$projectRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$logDirectory = Join-Path $projectRoot "data\logs"
$logPath = Join-Path $logDirectory "central-data-hub-startup.log"

New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null

function Write-StartupLog([string]$message) {
    "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $message" |
        Tee-Object -FilePath $logPath -Append
}

# A Windows notification that stays until dismissed, so staff know when the page can be opened.
function Show-Notice([string]$title, [string]$text) {
    try {
        [void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
        [void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
        $escape = [System.Security.SecurityElement]
        $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
        $xml.LoadXml(@"
<toast activationType="protocol" launch="$siteUrl" scenario="reminder">
  <visual><binding template="ToastGeneric"><text>$($escape::Escape($title))</text><text>$($escape::Escape($text))</text></binding></visual>
  <actions>
    <action content="เปิดเว็บ" activationType="protocol" arguments="$siteUrl" />
    <action content="ปิด" activationType="system" arguments="dismiss" />
  </actions>
</toast>
"@)
        $appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
        [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show(
            [Windows.UI.Notifications.ToastNotification]::new($xml))
    } catch {
        Write-StartupLog "Could not show a notification: $($_.Exception.Message)"
    }
}

$siteUrl = "http://localhost:8000"
$started = Get-Date
Set-Location $projectRoot
Write-StartupLog "Starting Central Data Hub."

# Docker writes to stderr while it is still starting. Under "Stop", Windows PowerShell 5.1
# turns that into a fatal error and the wait loop would end at once; exit codes are checked instead.
$ErrorActionPreference = "Continue"
$dockerReady = $false
$dockerDesktop = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
if (-not (Get-Process -Name "Docker Desktop" -ErrorAction SilentlyContinue) -and (Test-Path -LiteralPath $dockerDesktop)) {
    # Windows starts sign-in apps one after another; asking now can save a minute or two.
    Start-Process -FilePath $dockerDesktop
}
for ($attempt = 1; $attempt -le 30; $attempt++) {
    & docker info *> $null
    if ($LASTEXITCODE -eq 0) {
        $dockerReady = $true
        break
    }
    Start-Sleep -Seconds 10
}

if (-not $dockerReady) {
    Write-StartupLog "Docker Desktop did not become ready within five minutes."
    Show-Notice "Central Data Hub ยังไม่เปิด" "Docker Desktop ไม่พร้อมภายใน 5 นาที เปิด Docker Desktop แล้วรันสคริปต์เปิดระบบอีกครั้ง"
    throw "Docker Desktop is not ready. Open Docker Desktop, then run this script again."
}

$composeArguments = @("compose", "-f", "docker-compose.yml")
$googleOverride = Join-Path $projectRoot "docker-compose.google-sheets.yml"
if (Test-Path -LiteralPath $googleOverride -PathType Leaf) {
    $composeArguments += @("-f", "docker-compose.google-sheets.yml")
}
$composeArguments += @("up", "-d")

& docker @composeArguments
if ($LASTEXITCODE -ne 0) {
    Write-StartupLog "Docker Compose could not start Central Data Hub."
    Show-Notice "Central Data Hub ยังไม่เปิด" "Docker เปิดระบบไม่สำเร็จ ดูรายละเอียดใน data\logs\central-data-hub-startup.log"
    throw "Docker Compose could not start Central Data Hub. See $logPath"
}

# The containers can be up before the web page answers; wait for the page itself.
$pageReady = $false
for ($attempt = 1; $attempt -le 36; $attempt++) {
    try {
        $response = Invoke-WebRequest -Uri "$siteUrl/api/health" -UseBasicParsing -TimeoutSec 5
        if ($response.StatusCode -eq 200) {
            $pageReady = $true
            break
        }
    } catch {
        # Not answering yet.
    }
    Start-Sleep -Seconds 5
}

$seconds = [int]((Get-Date) - $started).TotalSeconds
if (-not $pageReady) {
    Write-StartupLog "Containers started but the web page did not answer within three minutes."
    Show-Notice "Central Data Hub ยังไม่ตอบ" "ระบบเริ่มแล้วแต่หน้าเว็บยังไม่ตอบ ดู log ของ web ด้วย docker compose logs web"
    exit 1
}
Write-StartupLog "Central Data Hub is running ($seconds seconds after this script started)."
Show-Notice "Central Data Hub พร้อมใช้งาน" "คลิกเพื่อเปิด $siteUrl"
