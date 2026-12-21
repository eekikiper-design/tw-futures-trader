' 隱藏視窗執行 keep-alive，避免每 5 分鐘閃一次 cmd 視窗。
' 由排程工作呼叫：wscript.exe run_monitor_hidden.vbs
Set fso = CreateObject("Scripting.FileSystemObject")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
Set WshShell = CreateObject("WScript.Shell")
' window style 0 = hidden, False = 不等它結束
WshShell.Run "cmd /c """ & scriptDir & "\run_monitor_autostart.cmd""", 0, False
