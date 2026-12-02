' Starts run_scheduled.bat with no window, so it can't be closed by accident.
' Used by the "Hoopslocale Stat Cards" task in Windows Task Scheduler.
Set fso = CreateObject("Scripting.FileSystemObject")
folder = fso.GetParentFolderName(WScript.ScriptFullName)
Set shell = CreateObject("WScript.Shell")
shell.CurrentDirectory = folder
' 0 = hidden window, True = wait until it finishes (so the task's time limit still applies)
shell.Run "cmd.exe /c """ & folder & "\run_scheduled.bat""", 0, True
