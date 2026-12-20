# Optional PowerShell launcher for the authoritative build_windows.bat script.
# It does not change ExecutionPolicy or any Windows security setting.
$batch = Join-Path $PSScriptRoot 'build_windows.bat'
$command = "call `"$batch`""
& cmd.exe /d /c $command
exit $LASTEXITCODE
