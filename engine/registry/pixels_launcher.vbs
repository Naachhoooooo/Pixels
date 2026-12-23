Set objShell = CreateObject("WScript.Shell")
strDir = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
strPs1 = strDir & "\pixels_handler.ps1"
strArg = ""
If WScript.Arguments.Count > 0 Then
    strArg = WScript.Arguments(0)
End If
strCmd = "powershell.exe -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File """ & strPs1 & """ """ & strArg & """"
objShell.Run strCmd, 0, False
