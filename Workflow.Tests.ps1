BeforeAll {
    $script:SourceRoot = $PSScriptRoot
}
Describe 'LocalWorkflow source defaults' {
    It 'ships without project aliases in the example' {
        $profiles = Get-Content -LiteralPath (Join-Path $SourceRoot 'profiles.example.json') -Raw | ConvertFrom-Json -AsHashtable
        $profiles.Count | Should -Be 0
    }
    It 'leaves personal usage import off in the example' {
        $settings = Get-Content -LiteralPath (Join-Path $SourceRoot 'settings.example.json') -Raw | ConvertFrom-Json
        $settings.codex_usage | Should -BeFalse
        $settings.measure_tokens | Should -BeFalse
    }
    It 'ignores local state, profiles, and settings' {
        $rules = Get-Content -LiteralPath (Join-Path $SourceRoot '.gitignore')
        foreach ($rule in @('local/', 'settings.json', 'profiles.json', '*.jsonl', '*.gguf')) {
            $rules | Should -Contain $rule
        }
    }
    It 'parses the check dispatcher without executing any build scripts' {
        $tokens = $null
        $problems = $null
        [void][Management.Automation.Language.Parser]::ParseFile((Join-Path $SourceRoot 'WorkflowChecks.ps1'),[ref]$tokens,[ref]$problems)
        $problems.Count | Should -Be 0
    }
}
