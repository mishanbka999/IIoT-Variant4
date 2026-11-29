$ProjectPath = "C:\IoT_Projects\IIoT_Variant4"
$PythonPath = "C:\Program Files\Python313\python.exe"

Set-Location $ProjectPath

Write-Host "Starting IIoT Modbus Server..."

& $PythonPath "$ProjectPath\simulator\modbus_server.py"
