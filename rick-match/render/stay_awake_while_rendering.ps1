# Keeps Windows from idle-sleeping until Claude's render work is done, then lets go and exits.
# v2 (2026-11-29): the v1 only held while blender.exe ran, so the PC slept in the gaps between renders (3:25 AM).
# Now it holds continuously until render\STOP_AWAKE exists (Claude creates it when finished) or 16 hours pass.
# The screen may still turn off; only system sleep is blocked. Changes no power settings.
Add-Type -Namespace Win32 -Name Power -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);'
$ES_CONTINUOUS = [uint32]2147483648; $ES_SYSTEM_REQUIRED = [uint32]1
$stop = Join-Path $PSScriptRoot "STOP_AWAKE"
if (Test-Path $stop) { Remove-Item $stop -Force }
$t0 = Get-Date
while (-not (Test-Path $stop) -and ((Get-Date) - $t0).TotalHours -lt 16) {
    [Win32.Power]::SetThreadExecutionState($ES_CONTINUOUS -bor $ES_SYSTEM_REQUIRED) | Out-Null
    Start-Sleep -Seconds 30
}
[Win32.Power]::SetThreadExecutionState($ES_CONTINUOUS) | Out-Null
if (Test-Path $stop) { Remove-Item $stop -Force }
