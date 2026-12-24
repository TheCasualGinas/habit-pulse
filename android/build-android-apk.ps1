$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ToolsRoot   = Join-Path $env:LOCALAPPDATA "HabitPulseBuildTools"
$JdkDir      = Join-Path $ToolsRoot "jdk17"
$GradleDir   = Join-Path $ToolsRoot "gradle"
$SdkDir      = Join-Path $ToolsRoot "android-sdk"
$ReleaseDir  = Join-Path $ProjectRoot "release"

New-Item -ItemType Directory -Force -Path $ToolsRoot, $ReleaseDir | Out-Null

function Download-File($Url, $Dest) {
    Write-Host "Downloading $Url -> $Dest"
    curl.exe -L --fail --silent --show-error -o $Dest $Url
    if ($LASTEXITCODE -ne 0) { throw "Failed to download $Url" }
}

# 1. Portable OpenJDK 17 (Adoptium Temurin)
$JavaExe = Get-ChildItem -Path $JdkDir -Filter "java.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $JavaExe) {
    $jdkZip = Join-Path $ToolsRoot "jdk17.zip"
    Download-File "https://api.adoptium.net/v3/binary/latest/17/ga/windows/x64/jdk/hotspot/normal/eclipse" $jdkZip
    Write-Host "Extracting JDK 17..."
    Remove-Item -Recurse -Force $JdkDir -ErrorAction SilentlyContinue
    Expand-Archive -Path $jdkZip -DestinationPath $JdkDir -Force
    Remove-Item -Force $jdkZip -ErrorAction SilentlyContinue
    $JavaExe = Get-ChildItem -Path $JdkDir -Filter "java.exe" -Recurse | Select-Object -First 1
}
$JavaHome = Split-Path -Parent (Split-Path -Parent $JavaExe.FullName)
Write-Host "Using JAVA_HOME=$JavaHome"

# 2. Portable Gradle 8.7
$GradleBat = Get-ChildItem -Path $GradleDir -Filter "gradle.bat" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $GradleBat) {
    $gradleZip = Join-Path $ToolsRoot "gradle-8.7-bin.zip"
    Download-File "https://services.gradle.org/distributions/gradle-8.7-bin.zip" $gradleZip
    Write-Host "Extracting Gradle 8.7..."
    Remove-Item -Recurse -Force $GradleDir -ErrorAction SilentlyContinue
    Expand-Archive -Path $gradleZip -DestinationPath $GradleDir -Force
    Remove-Item -Force $gradleZip -ErrorAction SilentlyContinue
    $GradleBat = Get-ChildItem -Path $GradleDir -Filter "gradle.bat" -Recurse | Select-Object -First 1
}
Write-Host "Using GRADLE=$($GradleBat.FullName)"

# 3. Android SDK Command-Line Tools + Platform 34 + Build Tools 34.0.0
$SdkManager = Join-Path $SdkDir "cmdline-tools\latest\bin\sdkmanager.bat"
if (-not (Test-Path $SdkManager)) {
    $cmdZip = Join-Path $ToolsRoot "cmdline-tools.zip"
    Download-File "https://dl.google.com/android/repository/commandlinetools-win-11076708_latest.zip" $cmdZip
    $tmpExtract = Join-Path $ToolsRoot "cmdline-tmp"
    Remove-Item -Recurse -Force $tmpExtract -ErrorAction SilentlyContinue
    Expand-Archive -Path $cmdZip -DestinationPath $tmpExtract -Force
    $latestDir = Join-Path $SdkDir "cmdline-tools\latest"
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $latestDir) | Out-Null
    Remove-Item -Recurse -Force $latestDir -ErrorAction SilentlyContinue
    Move-Item -Path (Join-Path $tmpExtract "cmdline-tools") -Destination $latestDir
    Remove-Item -Recurse -Force $tmpExtract, $cmdZip -ErrorAction SilentlyContinue
}

$env:JAVA_HOME        = $JavaHome
$env:ANDROID_HOME     = $SdkDir
$env:ANDROID_SDK_ROOT = $SdkDir
$env:PATH             = "$JavaHome\bin;$SdkDir\cmdline-tools\latest\bin;$env:PATH"

$platform34 = Join-Path $SdkDir "platforms\android-34"
$buildTools = Join-Path $SdkDir "build-tools\34.0.0"
if (-not (Test-Path $platform34) -or -not (Test-Path $buildTools)) {
    Write-Host "Installing Android SDK Platform 34 & Build-Tools 34.0.0..."
    # Accept licenses automatically
    $yesStream = ("y`n" * 40)
    $yesStream | & $SdkManager "--sdk_root=$SdkDir" "--licenses" | Out-Null
    $yesStream | & $SdkManager "--sdk_root=$SdkDir" "platform-tools" "platforms;android-34" "build-tools;34.0.0"
    if ($LASTEXITCODE -ne 0) { throw "sdkmanager failed" }
}

# Write local.properties for Gradle
$escapedSdk = $SdkDir.Replace("\", "\\")
Set-Content -Path (Join-Path $ProjectRoot "local.properties") -Value "sdk.dir=$escapedSdk" -Encoding ASCII

# 4. Build Release APK (signed with debug key for direct sideloading)
Write-Host "Building Android APK with Gradle..."
Push-Location $ProjectRoot
try {
    & $GradleBat.FullName assembleRelease --no-daemon
    if ($LASTEXITCODE -ne 0) { throw "Gradle build failed" }
} finally {
    Pop-Location
}

$builtApk = Join-Path $ProjectRoot "app\build\outputs\apk\release\app-release.apk"
if (-not (Test-Path $builtApk)) {
    throw "Expected APK not found at $builtApk"
}

$appGradle = Get-Content (Join-Path $ProjectRoot "app\build.gradle") -Raw
$verMatch = [regex]::Match($appGradle, 'versionName\s+"([^"]+)"')
$appVer = if ($verMatch.Success) { $verMatch.Groups[1].Value } else { "1.2.0" }

$finalApk = Join-Path $ReleaseDir "HabitPulse-Android-$appVer.apk"
Copy-Item -Force $builtApk $finalApk
$sizeMb = [Math]::Round((Get-Item $finalApk).Length / 1MB, 2)
$sha256 = (Get-FileHash -Path $finalApk -Algorithm SHA256).Hash.ToLower()

$manifestObj = [ordered]@{
    version      = $appVer
    published_at = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    notes        = "Habit Pulse Android v$appVer`n- Dong bo xuyen mang 4G/Wi-Fi qua Syncthing Folder hoac Cloud Server`n- Auto-Update kiem tra phien ban va xac nhan cai dat APK`n- An toan 100% voi app ngan hang (chi dung UsageStatsManager)"
    download_url = "https://github.com/TheCasualGinas/habit-pulse/releases/download/v$appVer/HabitPulse-Android-$appVer.apk"
    sha256       = $sha256
}
$manifestPath = Join-Path $ReleaseDir "manifest-android.json"
$manifestObj | ConvertTo-Json -Depth 4 | Set-Content -Path $manifestPath -Encoding UTF8

Write-Host ""
Write-Host "=== ANDROID APK BUILD SUCCESS ==="
Write-Host "APK      : $finalApk ($sizeMb MB)"
Write-Host "SHA-256  : $sha256"
Write-Host "Manifest : $manifestPath"
