param()

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$outputRoot = Join-Path $projectRoot "data\sources\raw\operations"
$manifestRoot = Join-Path $projectRoot "data\sources\source_manifests"
New-Item -ItemType Directory -Force -Path $outputRoot | Out-Null
New-Item -ItemType Directory -Force -Path $manifestRoot | Out-Null

$sources = @(
    @{ source_id = "PB1-SRC-O001"; kind = "operation"; filename = "ewu_centrifuge_rotor_sop.pdf"; url = "https://in.ewu.edu/ehs/wp-content/uploads/sites/116/2017/02/Centrifuge-and-Rotor-SOP.pdf" },
    @{ source_id = "PB1-SRC-O002"; kind = "operation"; filename = "rochester_sonicator_safety.html"; url = "https://www.safety.rochester.edu/labsafety/sonicators.html" },
    @{ source_id = "PB1-SRC-O003"; kind = "operation"; filename = "epa_method_3052_microwave_digestion.pdf"; url = "https://www.epa.gov/sites/default/files/2015-12/documents/3052.pdf" },
    @{ source_id = "PB1-SRC-O004"; kind = "operation"; filename = "duke_dsc_operator_guide.pdf"; url = "https://smif.pratt.duke.edu/sites/smif.pratt.duke.edu/files/2023/DSC_guide.pdf" },
    @{ source_id = "PB1-SRC-O005"; kind = "operation"; filename = "wisconsin_separatory_funnel_safety.html"; url = "https://www2.chem.wisc.edu/deptfiles/genchem/lab/labdocs/modules/sepfunl/sepfunlsafe.htm" },
    @{ source_id = "PB1-SRC-O006"; kind = "operation"; filename = "illinois_rotary_evaporator_sop.pdf"; url = "https://braun.matse.illinois.edu/files/2018/02/SOP_BI-001_Rotovap-1.pdf" },
    @{ source_id = "PB1-SRC-O007"; kind = "operation"; filename = "boise_volatiles_into_glovebox_sop.pdf"; url = "https://www.boisestate.edu/wp-content/uploads/sites/551/2022/10/Volatiles-into-Glovebox-SOP-1_0.pdf" },
    @{ source_id = "PB1-SRC-O008"; kind = "operation"; filename = "nih_pmc_coin_cell_construction.html"; url = "https://pmc.ncbi.nlm.nih.gov/articles/PMC4781721/" },
    @{ source_id = "PB1-SRC-O009"; kind = "operation"; filename = "osha_silicon_device_fabrication.html"; url = "https://www.osha.gov/semiconductors/silicon/device-fabrication" },
    @{ source_id = "PB1-SRC-O010"; kind = "operation"; filename = "epa_academic_laboratory_waste_faq.html"; url = "https://www.epa.gov/hwgenerators/frequent-questions-about-managing-hazardous-waste-academic-laboratories" },
    @{ source_id = "PB1-SRC-O011"; kind = "operation"; filename = "nih_pmc_coin_cell_testing.html"; url = "https://pmc.ncbi.nlm.nih.gov/articles/PMC3476756/" },
    @{ source_id = "PB1-SRC-O012"; kind = "operation"; filename = "berkeley_cem_mars5_operation_manual.pdf"; url = "https://arf.berkeley.edu/files/attachments/equipment/mars5_Operation_Manual.pdf" }
)

$records = @()
foreach ($source in $sources) {
    $target = Join-Path $outputRoot $source.filename
    $record = [ordered]@{
        source_id = $source.source_id
        kind = $source.kind
        filename = $source.filename
        url = $source.url
        local_path = "data/sources/raw/operations/$($source.filename)"
        status = "download_failed"
        sha256 = $null
        size_bytes = 0
        error = $null
    }
    try {
        Invoke-WebRequest -Uri $source.url -OutFile $target -MaximumRedirection 10 -Headers @{ "User-Agent" = "ChemConsensus-PlanBenchmark/1.0 (+research dataset construction)" }
        $bytes = [System.IO.File]::ReadAllBytes($target)
        if ($bytes.Length -lt 200) {
            throw "downloaded payload is unexpectedly small"
        }
        $extension = [System.IO.Path]::GetExtension($target).ToLowerInvariant()
        if ($extension -eq ".pdf") {
            $header = [System.Text.Encoding]::ASCII.GetString($bytes, 0, [Math]::Min(5, $bytes.Length))
            if ($header -ne "%PDF-") {
                throw "expected PDF signature but received another payload"
            }
        }
        elseif ($extension -eq ".html") {
            $prefixLength = [Math]::Min(4096, $bytes.Length)
            $prefix = [System.Text.Encoding]::UTF8.GetString($bytes, 0, $prefixLength).ToLowerInvariant()
            if (($prefix -notmatch "<html") -and ($prefix -notmatch "<!doctype")) {
                throw "expected HTML document but received another payload"
            }
        }
        $record.status = "downloaded_verified"
        $record.sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $target).Hash.ToLowerInvariant()
        $record.size_bytes = (Get-Item -LiteralPath $target).Length
    }
    catch {
        $record.error = $_.Exception.Message
        if (Test-Path -LiteralPath $target) {
            $rejectedRoot = Join-Path $projectRoot "data\sources\rejected_downloads"
            New-Item -ItemType Directory -Force -Path $rejectedRoot | Out-Null
            $rejected = Join-Path $rejectedRoot $source.filename
            Move-Item -Force -LiteralPath $target -Destination $rejected
            $record.quarantined_path = "data/sources/rejected_downloads/$($source.filename)"
        }
    }
    $records += [pscustomobject]$record
}

$manifest = [ordered]@{
    schema_version = "1.0.0"
    downloaded_on = "2026-07-19"
    purpose = "Close operation-specific source gaps for the 50-mother phase-one capacity plan."
    records = $records
}
$manifestPath = Join-Path $manifestRoot "new_operation_batch3_log.json"
$manifest | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $manifestPath -Encoding utf8
$records | Select-Object source_id, status, size_bytes, filename, error | Format-Table -AutoSize
