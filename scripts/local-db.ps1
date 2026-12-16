$ErrorActionPreference='Stop'
Set-Location "$PSScriptRoot/.."
$bin = "C:/Program Files/MySQL/MySQL Server 8.0/bin"
$flags=@('--no-defaults','--basedir=.','--datadir=.local/apmysql',"--lc-messages-dir=$bin/../share","--plugin-dir=$bin/../lib/plugin",'--skip-log-bin')
if (!(Test-Path .local/apmysql)) {
    & "$bin/mysqld.exe" @flags --initialize-insecure --log-error-verbosity=1
    if ($LASTEXITCODE) {throw 'MySQL initialization failed'}
}
# 仅供可信单用户机器上的临时演示库使用
$proc=Start-Process -WindowStyle Hidden "$bin/mysqld.exe" -PassThru -ArgumentList @('--no-defaults','--basedir=.','--datadir=.local/apmysql',"--lc-messages-dir=`"$bin/../share`"","--plugin-dir=`"$bin/../lib/plugin`"",'--bind-address=127.0.0.1','--port=13307','--mysqlx=OFF','--secure-file-priv=NULL','--skip-log-bin','--innodb-buffer-pool-size=64M')
Start-Sleep -Seconds 3
if ($proc.HasExited) {throw 'Startup failed'}
& "$bin/mysql.exe" --no-defaults --host=127.0.0.1 -P13307 -uroot -e 'select @@datadir;create database if not exists agentproof_demo character set utf8mb4'
if ($LASTEXITCODE) {throw 'Connection failed'}
if (!(Get-NetTCPConnection -LocalPort 16379 -State Listen -ErrorAction SilentlyContinue)){
Start-Process -WindowStyle Hidden redis-server -ArgumentList @('--port','16379','--bind','127.0.0.1','--dir','.local','--dbfilename','ap.rdb')
}
