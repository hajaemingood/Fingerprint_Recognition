#define Root SourcePath + "..\..\"
#ifndef CrtDir
  #error Build with packaging\windows\build.ps1 and specify the x64 Microsoft CRT directory.
#endif

[Setup]
AppId=SME3007.FingerprintLab
AppName=Fingerprint Lab
AppVersion=1.1.0
AppPublisher=SME3007 Fingerprint Lab
DefaultDirName={localappdata}\Programs\FingerprintLab
DisableDirPage=no
DefaultGroupName=Fingerprint Lab
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0
OutputDir={#Root}dist\installer
OutputBaseFilename=FingerprintLab-Setup-x64
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\fingerprint_compare.exe
VersionInfoVersion=1.1.0.0

[Languages]
Name: "ko"; MessagesFile: "compiler:Languages\Korean.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "{#Root}dist\fingerprint_compare.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Root}dist\fvc2026-submission.html"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Root}dist\IndustryAlgorithm.dll"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Root}dist\onnxruntime.dll"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#CrtDir}\msvcp140.dll"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#CrtDir}\msvcp140_1.dll"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#CrtDir}\vcruntime140.dll"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#CrtDir}\vcruntime140_1.dll"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Root}dist\fonts\*.ttf"; DestDir: "{app}\fonts"; Flags: ignoreversion
Source: "{#Root}dist\fonts\*.woff2"; DestDir: "{app}\fonts"; Flags: ignoreversion
Source: "{#Root}dist\fonts\LICENSE-NAVER.txt"; DestDir: "{app}\fonts"; Flags: ignoreversion
Source: "{#Root}build\dependencies\onnxruntime\LICENSE"; DestDir: "{app}\licenses\onnxruntime"; Flags: ignoreversion
Source: "{#Root}build\dependencies\onnxruntime\ThirdPartyNotices.txt"; DestDir: "{app}\licenses\onnxruntime"; Flags: ignoreversion
Source: "{#Root}data\fvc\FVC2004_DB1_B\101_1.tif"; DestDir: "{app}\samples\FVC2004_DB1_B"; Flags: ignoreversion
Source: "{#Root}data\fvc\FVC2004_DB1_B\101_2.tif"; DestDir: "{app}\samples\FVC2004_DB1_B"; Flags: ignoreversion
Source: "{#Root}data\fvc\FVC2004_DB1_B\102_1.tif"; DestDir: "{app}\samples\FVC2004_DB1_B"; Flags: ignoreversion
Source: "sample-pairs.csv"; DestDir: "{app}\samples"; Flags: ignoreversion
Source: "QuickStart.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Fingerprint Lab"; Filename: "{app}\fingerprint_compare.exe"; WorkingDir: "{app}"
Name: "{group}\Fingerprint Lab Quick Start"; Filename: "{app}\QuickStart.txt"
