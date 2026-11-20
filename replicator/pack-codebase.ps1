<#
.SYNOPSIS
    Packs the codebase into a single text file for sharing with Gemini or other LLMs.
.EXAMPLE
    .\pack-codebase.ps1
    .\pack-codebase.ps1 -Output my_codebase.txt
#>
param(
    [string]$Directory = $PSScriptRoot,
    [string]$Output = "codebase.txt"
)

$ScriptPath = Join-Path $PSScriptRoot "pack-codebase.py"
python $ScriptPath $Directory -o $Output

