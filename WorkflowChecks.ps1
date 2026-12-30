param([Parameter(Mandatory)][ValidateSet('lint','test','binlog','versions')][string]$Mode,
      [string]$Target, [switch]$StrictChecks)
$ErrorActionPreference='Stop'
$toolRoot=Join-Path $PSScriptRoot 'integrations\v4'
if ($Mode -eq 'binlog') {
    $bin=Get-Item -LiteralPath $Target
    if ($bin.Extension -ne '.binlog' -or $bin.Length -gt 268435456) {throw 'Expected a local build log under 256 MiB.'}
    $dll=Join-Path $toolRoot 'viewer\StructuredLogger.dll'
    [void][Reflection.Assembly]::LoadFrom($dll)
    $log=[Microsoft.Build.Logging.StructuredLogger.BinaryLog]::ReadBuild($bin.FullName)
    $timings=[Collections.Generic.List[object]]::new()
    $stack=[Collections.Generic.Stack[object]]::new()
    $stack.Push($log)
    while($stack.Count) {
        $item=$stack.Pop()
        if ($item.GetType().Name -eq 'Target') {
            $timings.Add([pscustomobject]@{name=$item.Name;ms=[Math]::Round($item.Duration.TotalMilliseconds,1)})
        }
        if ($item.HasChildren) {foreach($child in $item.Children){$stack.Push($child)}}
    }
    [pscustomobject]@{succeeded=$log.Succeeded;ms=[Math]::Round($log.Duration.TotalMilliseconds);targets=$timings.Count;slowest=@($timings|Sort-Object ms -Descending|Select-Object -First 8)}|ConvertTo-Json -Depth 4 -Compress
    exit 0
}
if ($Mode -in 'test','versions') {Import-Module (Join-Path $toolRoot 'Pester\Pester.psd1') -Force}
if ($Mode -in 'lint','versions') {Import-Module (Join-Path $toolRoot 'PSScriptAnalyzer\PSScriptAnalyzer.psd1') -Force}
if ($Mode -eq 'versions') { Get-Module Pester,PSScriptAnalyzer |ForEach-Object {"$($_.Name) $($_.Version)"};exit 0 }
if ($Mode -eq 'test') {
    if (!$Target) {$Target=Join-Path $PSScriptRoot 'Workflow.Tests.ps1'}
    if (!$Target.EndsWith('.Tests.ps1',[StringComparison]::OrdinalIgnoreCase)) {throw 'Use an explicit reviewed Pester test file.'}
    $config=New-PesterConfiguration
    $config.Run.Path=(Get-Item -LiteralPath $Target).FullName
    $config.TestRegistry.Enabled=$false
    $config.Run.PassThru=$true
    $config.Output.Verbosity='None'
    $result=Invoke-Pester -Configuration $config
    "Pester $($result.PassedCount)/$($result.TotalCount) passed, $($result.FailedCount) failed, $($result.SkippedCount) skipped"
    if ($result.Result -ne 'Passed' -or $result.PassedCount -lt 1) {exit 1}
    exit 0
}
$file=Get-Item -LiteralPath $Target
if ($file.Extension -notin '.ps1','.psm1') {throw 'Choose a PowerShell source.'}
$findings=@(Invoke-ScriptAnalyzer -ScriptDefinition ([IO.File]::ReadAllText($file.FullName)) -Severity Warning,Error)
$bad=@($findings|Where-Object {$_.Severity -eq 'Error'})
"$($file.Name) | $($bad.Count) errors | $($findings.Count-$bad.Count) warnings"
$findings|Sort-Object Line |Select-Object -First 10|ForEach-Object {"L$($_.Line) $($_.Severity) $($_.RuleName)"}
if ($bad.Count -or ($StrictChecks -and $findings.Count)) {exit 1}

