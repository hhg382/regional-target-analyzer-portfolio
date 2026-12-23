#define MyAppName "Regional Target Analyzer"
#define MyAppKoreanName "지역별 영업 타깃 분석 도구"
#define MyAppVersion "0.1.1"
#define MyAppPublisher "Regional Target Analyzer"
#define MyAppExeName "RegionalTargetAnalyzer.exe"

[Setup]
AppId={{B61A0D52-3F1D-4EF2-92D3-2D7ED89F3311}
AppName={#MyAppName}
AppVerName={#MyAppName} {#MyAppVersion}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\RegionalTargetAnalyzer
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\release
OutputBaseFilename=RegionalTargetAnalyzer-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=lowest

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "..\release\RegionalTargetAnalyzer\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppKoreanName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppKoreanName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

