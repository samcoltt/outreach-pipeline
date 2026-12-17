' Runs a .bat with no console window (for Task Scheduler):  wscript.exe run_hidden.vbs "C:\path\job.bat"
CreateObject("WScript.Shell").Run """" & WScript.Arguments(0) & """", 0, True
