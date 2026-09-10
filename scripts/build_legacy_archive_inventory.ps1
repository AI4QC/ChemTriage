param()

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$archiveRoot = Join-Path $projectRoot "data\historical_datasets\legacy_pre_plan_benchmark_20260719"
$archiveResolved = (Resolve-Path -LiteralPath $archiveRoot).Path
$dataResolved = (Resolve-Path -LiteralPath (Join-Path $projectRoot "data")).Path
if (-not $archiveResolved.StartsWith($dataResolved, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "Archive path escaped the project data directory."
}

$inventoryPath = Join-Path $archiveResolved "archive_inventory.json"
$files = Get-ChildItem -LiteralPath $archiveResolved -Recurse -File |
    Where-Object { $_.FullName -ne $inventoryPath } |
    Sort-Object FullName
$records = foreach ($file in $files) {
    $relativePath = $file.FullName.Substring($archiveResolved.Length).TrimStart([char[]]@("\", "/"))
    [ordered]@{
        relative_path = $relativePath.Replace("\", "/")
        size_bytes = $file.Length
        sha256 = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    }
}
$groups = $records | Group-Object { ($_.relative_path -split "/")[0] }
$document = [ordered]@{
    schema_version = "1.0.0"
    archived_on = "2026-07-19"
    archive_root = "data/historical_datasets/legacy_pre_plan_benchmark_20260719"
    file_count = $records.Count
    total_size_bytes = ($files | Measure-Object Length -Sum).Sum
    top_level_counts = [ordered]@{}
    records = $records
}
foreach ($group in $groups) {
    $document.top_level_counts[$group.Name] = $group.Count
}
$document | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $inventoryPath -Encoding utf8
[pscustomobject]@{
    inventory = $inventoryPath
    files = $document.file_count
    size_bytes = $document.total_size_bytes
} | Format-List
