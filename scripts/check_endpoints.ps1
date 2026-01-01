$base='http://127.0.0.1:5000'
$s = New-Object Microsoft.PowerShell.Commands.WebRequestSession
Write-Host 'Logging in as admin...'
try{
    Invoke-WebRequest -Uri ($base + '/login?next=/') -Method Post -Body @{username='admin'; password='123456@@Aa@@'} -WebSession $s -UseBasicParsing -ErrorAction Stop | Out-Null
    Write-Host 'Login OK'
}catch{
    Write-Host 'Login failed or redirected: ' $_.Exception.Message
}
$paths = @('/','/prospects','/agenda','/offers','/api/appointments')
foreach($p in $paths){
    try{
        $r = Invoke-WebRequest -Uri ($base + $p) -WebSession $s -UseBasicParsing -TimeoutSec 5
        Write-Host "$p => $($r.StatusCode)"
        if ($p -eq '/api/appointments'){
            try{ $arr = $r.Content | ConvertFrom-Json; Write-Host "  API returned $($arr.Count) events" } catch { Write-Host '  API JSON parse failed' }
        }
    }catch{
        Write-Host "$p => ERROR: $($_.Exception.Message)"
    }
}

# Try create appointment for prospect 1
try{
    $body = @{ scheduled_at = (Get-Date -Format 'yyyy-MM-ddTHH:mm'); note = 'Script test RDV' }
    $resp = Invoke-WebRequest -Uri ($base + '/prospect/1/appointment') -Method Post -Body $body -WebSession $s -UseBasicParsing -TimeoutSec 10
    Write-Host 'Create appointment status:' $resp.StatusCode
}catch{
    Write-Host 'Create appointment failed:' $_.Exception.Message
}

# Try create offer for prospect 1
try{
    $body = @{ title='Script Offer'; amount='50'; status='test'; description='created by script' }
    $resp = Invoke-WebRequest -Uri ($base + '/prospect/1/offer') -Method Post -Body $body -WebSession $s -UseBasicParsing -TimeoutSec 10
    Write-Host 'Create offer status:' $resp.StatusCode
}catch{
    Write-Host 'Create offer failed:' $_.Exception.Message
}

Write-Host 'Checks complete.'
