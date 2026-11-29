$ProjectPath = "C:\IoT_Projects\IIoT_Variant4"
$PythonPath = "C:\Program Files\Python313\python.exe"
$LogPath = "$ProjectPath\Report\gateway.log"

Set-Location $ProjectPath

Write-Host "Starting IIoT MQTT Gateway..."
& $PythonPath "$ProjectPath\gateway\modbus_to_mqtt.py" *>> $LogPath
