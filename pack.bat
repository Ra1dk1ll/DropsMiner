@echo off
IF NOT EXIST 7z.exe GOTO NO7Z
IF NOT EXIST "VibeDropsMiner" mkdir "VibeDropsMiner"
rem Prepare files
copy /y /v dist\*.exe "VibeDropsMiner"
copy /y /v manual.txt "VibeDropsMiner"
IF EXIST "VibeDropsMiner.zip" (
    rem Add action
    set action=a
) ELSE (
    rem Update action
    set action=u
)
rem Pack and test
7z %action% "VibeDropsMiner.zip" "VibeDropsMiner/" -r
7z t "VibeDropsMiner.zip" * -r
rem Cleanup
IF EXIST "VibeDropsMiner" rmdir /s /q "VibeDropsMiner"
GOTO EXIT
:NO7Z
echo No 7z.exe detected, skipping packaging!
GOTO EXIT
:EXIT
exit %errorlevel%
