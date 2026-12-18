# User-level lifecycle of an existing AMF installation. Never install or rotate credentials.
[CmdletBinding()]
param(
  [ValidateSet('Install','Status','Commit','Pause','Resume','Disable','RestoreLaunchers')]
  [string]$Action='Status',
  [string]$Python=(Get-Command python.exe -ErrorAction Stop).Source
)
$ErrorActionPreference='Stop'
$root=Join-Path $HOME '.aspace\dc'
$runKey='HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$taskName='ASpace AMF Recovery'
$me=[Security.Principal.WindowsIdentity]::GetCurrent().Name
$pythonw=Join-Path (Split-Path $Python) 'pythonw.exe'
$monitor=Join-Path $PSScriptRoot 'amf_recovery.py'
$pause=Join-Path $root 'run\amf-maintenance'
$report=Join-Path $root 'run\amf-recovery.json'
$backup=Join-Path $root 'run\amf-previous-launchers.json'
$old=@{
 'ASpace Sovereign DC Relay'='launch-relay.vbs'
 'ASpace Sovereign DC OpenAI Tunnel'='launch-openai-tunnel.vbs'
 'ASpace Sovereign DC Tools'='launch-tools.vbs'
}
function Read-State {
  if(Test-Path -LiteralPath $report){Get-Content -Raw -LiteralPath $report | ConvertFrom-Json}
}
function Get-Launchers {
  $values=Get-ItemProperty -LiteralPath $runKey
  $known=@{}
  foreach($name in $old.Keys){
    $expected='wscript.exe "'+(Join-Path $root $old[$name])+'"'
    if($values.$name){
      if($values.$name -ne $expected){throw "Refusing changed startup entry: $name"}
      $known[$name]=$expected
    }
  }
  return $known
}
function Assert-TaskOwner($job){
  if(!$job -or $job.Actions.Count -ne 1 -or $job.Actions[0].Execute -ne $pythonw -or
    $job.Actions[0].Arguments -ne ('"'+$monitor+'"') -or
    $job.Principal.RunLevel -ne 'Limited' -or $job.Principal.LogonType -ne 'Interactive'){
      throw 'Refusing unknown task or deployment path'
  }
}
$job=Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
switch($Action){
 'Install' {
    if($job){Assert-TaskOwner $job}
    if(!(Test-Path $pythonw) -or !(Test-Path $monitor)){throw 'Missing Python or recovery monitor'}
    if(Test-Path $pause){throw 'Maintenance active. Inspect before Resume.'}
    $prev=Get-Launchers
    if(!(Test-Path $backup)){
        $prev | ConvertTo-Json -Compress | Set-Content -LiteralPath $backup -Encoding UTF8
    }
    Push-Location $PSScriptRoot
    try {
        & $Python -c "import amf_recovery as a, fastmcp, sovereign_dc_tools, sovereign_dc_relay; assert a.prerequisites(), 'AMF installation incomplete'"
        if($LASTEXITCODE){throw 'Preflight failed'}
    } finally {Pop-Location}
    if(!$job){
        $exec=New-ScheduledTaskAction -Execute $pythonw -Argument ('"'+$monitor+'"') -WorkingDirectory $PSScriptRoot
        $who=New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
        $logon=New-ScheduledTaskTrigger -AtLogOn -User $me
        $retry=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
        $settings=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
        Register-ScheduledTask -TaskName $taskName -TaskPath '\' -Description 'AMF for the signed-in owner. Monitor local tools, authenticated relay and existing OpenAI tunnel. No user action replay.' -Action $exec -Trigger @($logon,$retry) -Settings $settings -Principal $who | Out-Null
    }
    if($job -and $job.State -eq 'Disabled'){throw 'Disabled by operator. Use Resume explicitly.'}
    if(!$job -or $job.State -ne 'Running'){Start-ScheduledTask -TaskName $taskName -TaskPath '\'}
 }
 'Commit' {
    Assert-TaskOwner $job
    $s=Read-State
    if($job.State -ne 'Running' -or !$s.local_ready -or
       ((Get-Date).ToUniversalTime()-[DateTimeOffset]::Parse($s.at).UtcDateTime).TotalSeconds -gt 45){
        throw 'Need a fresh, healthy recovery snapshot'
    }
    $proc=Get-CimInstance Win32_Process -Filter ("ProcessId="+[int]$s.monitor)
    if($proc.ExecutablePath -ne $pythonw -or !$proc.CommandLine.Contains($monitor)){throw 'Monitor identity mismatch'}
    $known=Get-Launchers
    $saved=Get-Content -Raw -LiteralPath $backup | ConvertFrom-Json
    foreach($name in $known.Keys){if($saved.$name -ne $known[$name]){throw 'Backup does not match'}}
    foreach($name in $known.Keys){Remove-ItemProperty -LiteralPath $runKey -Name $name}
 }
 'Pause' {
    Assert-TaskOwner $job
    New-Item -Path $pause -ItemType File -Force | Out-Null
 }
 'Resume' {
    Assert-TaskOwner $job
    if(Test-Path $pause){Remove-Item -LiteralPath $pause}
    if($job.State -eq 'Disabled'){Enable-ScheduledTask -InputObject $job | Out-Null}
    if($job.State -ne 'Running'){Start-ScheduledTask -InputObject $job}
 }
 'Disable' {
    Assert-TaskOwner $job
    New-Item -Path $pause -ItemType File -Force | Out-Null
    Disable-ScheduledTask -InputObject $job | Out-Null
    Stop-ScheduledTask -InputObject $job
 }
 'RestoreLaunchers' {
    if($job){Assert-TaskOwner $job; if($job.State -ne 'Disabled'){throw 'Disable recovery first'}}
    $known=Get-Launchers
    $saved=Get-Content -Raw -LiteralPath $backup | ConvertFrom-Json
    foreach($name in $old.Keys){
        if(!$saved.$name){continue}
        $expected='wscript.exe "'+(Join-Path $root $old[$name])+'"'
        if($saved.$name -ne $expected){throw 'Unrecognized backup entry'}
        if(!$known[$name]){New-ItemProperty -LiteralPath $runKey -Name $name -Value $expected -PropertyType String | Out-Null}
    }
 }
}
$job=Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
[pscustomobject]@{task=$taskName;state=[string]$job.State;paused=(Test-Path $pause);report=(Read-State)} | ConvertTo-Json -Depth 5 -Compress
