; electron-builder registers "protocols" for Linux and macOS but not for its NSIS installer.
; "--" ends the options, so nothing inside a link can become a Chromium switch.
!macro customInstall
  WriteRegStr SHELL_CONTEXT "Software\Classes\kakapo" "" "URL:Kakapo project"
  WriteRegStr SHELL_CONTEXT "Software\Classes\kakapo" "URL Protocol" ""
  WriteRegStr SHELL_CONTEXT "Software\Classes\kakapo\DefaultIcon" "" '"$appExe",0'
  WriteRegStr SHELL_CONTEXT "Software\Classes\kakapo\shell\open\command" "" '"$appExe" -- "%1"'
!macroend

; Leave the entry alone when another installation has taken it over.
!macro customUnInstall
  Push $0
  ReadRegStr $0 SHELL_CONTEXT "Software\Classes\kakapo\shell\open\command" ""
  StrCmp $0 '"$INSTDIR\${APP_EXECUTABLE_FILENAME}" -- "%1"' 0 +2
    DeleteRegKey SHELL_CONTEXT "Software\Classes\kakapo"
  Pop $0
!macroend
