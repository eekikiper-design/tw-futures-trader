' Hidden-window keep-alive launcher (avoid cmd window flash every 5 min).
' Called by Task Scheduler: wscript.exe run_monitor_hidden.vbs
Set fso = CreateObject("Scripting.FileSystemObject")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
Set WshShell = CreateObject("WScript.Shell")
' window style 0 = hidden, False = do not wait
WshShell.Run "cmd /c """ & scriptDir & "\run_monitor_autostart.cmd""", 0, False
