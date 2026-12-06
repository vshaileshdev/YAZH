param(
    [switch]$SetDeviceOwner = $false
)

$adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
if (-not (Test-Path $adb)) {
    Write-Error "adb.exe not found at $adb"
    exit 1
}

Write-Host "Checking connected Android devices..."
& $adb devices

$parentApk = "D:\YAZH\android-apps\parent-app\build\outputs\apk\debug\parent-app-debug.apk"
$childApk  = "D:\YAZH\android-apps\child-app\build\outputs\apk\debug\child-app-debug.apk"

Write-Host "Installing Parent & Child APKs..."
& $adb install -r $parentApk
& $adb install -r $childApk

Write-Host "Granting Usage Access and Overlay permissions to Child App..."
& $adb shell appops set com.yazh.child GET_USAGE_STATS allow
& $adb shell appops set com.yazh.child SYSTEM_ALERT_WINDOW allow
& $adb shell pm grant com.yazh.child android.permission.ACTIVITY_RECOGNITION 2>$null

if ($SetDeviceOwner) {
    Write-Host "Provisioning Child App as Device Owner (requires no existing Google accounts on device)..."
    & $adb shell dpm set-device-owner com.yazh.child/.control.ChildDeviceAdminReceiver
}

Write-Host "Done! Open Earn to Unlock (Parent) and Earn to Unlock (Child) on the device."
