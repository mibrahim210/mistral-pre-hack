param([int]$Seconds = 90, [string]$OutputPath = 'm4_out\resources.json')
$samples = @()
$deadline = (Get-Date).AddSeconds($Seconds)
while ((Get-Date) -lt $deadline) {
    $gpu = & nvidia-smi --query-gpu=utilization.gpu,memory.used,memory.total --format=csv,noheader,nounits
    $cpu = Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'"
    $unreal = Get-Process -Name '*AbandonedPark*' -ErrorAction SilentlyContinue
    $clickhouse = & docker stats --no-stream --format '{{.Name}} CPU={{.CPUPerc}} RAM={{.MemUsage}}' clickhouse
    $samples += [pscustomobject]@{
        time = (Get-Date).ToString('o')
        cpu_percent = $cpu.PercentProcessorTime
        gpu_percent_memory_used_total_mib = "$gpu"
        unreal_working_set_bytes = ($unreal | Measure-Object WorkingSet64 -Sum).Sum
        unreal_total_cpu_seconds = ($unreal | Measure-Object CPU -Sum).Sum
        clickhouse = "$clickhouse"
    }
    Start-Sleep -Seconds 5
}
$samples | ConvertTo-Json -Depth 4 | Set-Content -Encoding UTF8 -LiteralPath $OutputPath
