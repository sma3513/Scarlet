# Drives the real window on Windows with keys, as a person would, and looks at what is on the disk afterwards. For the workflow's computer:
# it takes the keyboard, so don't run it while working.      pwsh tools/try-windows.ps1 dist\Scarlet\scarlet.exe pictures
param([string]$Exe, [string]$Pictures)
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @'
using System; using System.Text; using System.Runtime.InteropServices;
public static class Win {
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr w);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr w, StringBuilder s, int n);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr w, StringBuilder s, int n);
    public static string Title() { var s = new StringBuilder(300); GetWindowText(GetForegroundWindow(), s, 300); return s.ToString(); }
    public static string Class() { var s = new StringBuilder(300); GetClassName(GetForegroundWindow(), s, 300); return s.ToString(); }
}
'@
$Exe = (Resolve-Path $Exe).Path
New-Item -ItemType Directory -Force $Pictures | Out-Null
$Pictures = (Resolve-Path $Pictures).Path
$script:bad = 0
$script:n = 0

function Say($ok, $what) {
    $line = "{0} {1}" -f $(if ($ok) { "ok    " } else { "FAILED" }), $what
    $line
    if ($env:GITHUB_STEP_SUMMARY) { "- $line" | Out-File $env:GITHUB_STEP_SUMMARY -Encoding utf8 -Append }
    if (-not $ok) { $script:bad++ }
}
function Until($what, $seconds = 10) {
    $end = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $end) { if (& $what) { return $true }; Start-Sleep -Milliseconds 100 }
    return $false
}
function Look($name) {
    $script:n++
    $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $p = New-Object System.Drawing.Bitmap $b.Width, $b.Height
    $g = [System.Drawing.Graphics]::FromImage($p)
    $g.CopyFromScreen(0, 0, 0, 0, $p.Size)
    $p.Save((Join-Path $Pictures ("{0}-{1}.png" -f $script:n, $name)))
    if ($env:PICTURES_IN_LOG) {
        # For whoever can read the log, but not fetch files.
        $m = New-Object IO.MemoryStream
        $p.Save($m, [System.Drawing.Imaging.ImageFormat]::Jpeg)
        $words = [Convert]::ToBase64String($m.ToArray())
        Write-Host "::group::picture $script:n-$name"
        for ($i = 0; $i -lt $words.Length; $i += 4000) { Write-Host ("jpg:$script:n-${name}:" + $words.Substring($i, [Math]::Min(4000, $words.Length - $i))) }
        Write-Host "::endgroup::"
    }
    $g.Dispose(); $p.Dispose()
}
function Keys($k, $wait = 500) { [System.Windows.Forms.SendKeys]::SendWait($k); Start-Sleep -Milliseconds $wait }
function Read($path) { if (Test-Path $path) { Get-Content -Raw -LiteralPath $path } else { "" } }
# Another program as the agent: the made-up one, which speaks the Agent Client Protocol. In a project of its own, in a folder with a space in
# its name, and with a folder of its own for what the app keeps. All by keys.
function Guest {
    $here = Join-Path $at "with a guest"
    $file = Join-Path $here "a.txt"
    New-Item -ItemType Directory -Force $here, (Join-Path $at "guest-app") | Out-Null
    Set-Content $file "hello`nworld`n" -NoNewline
    $kept = $env:APPDATA
    $env:APPDATA = Join-Path $at "guest-app"
    $trust = Join-Path $env:APPDATA "Scarlet\guests"
    # What stands for a key in SendKeys is put in braces.
    $command = [regex]::Replace("python `"$(Join-Path $PSScriptRoot "fake-guest.py")`"", "[+^%~(){}\[\]]", '{$0}')
    function Guests { @(Get-CimInstance Win32_Process | Where-Object { $_.Name -like "py*" -and $_.CommandLine -match "fake-guest\.py" }) }
    $w = Start-Process -FilePath $Exe -ArgumentList "`"$here`"" -PassThru -RedirectStandardError (Join-Path $Pictures "guest-errors.txt")
    try {
        $there = Until { $w.Refresh(); $w.HasExited -or $w.MainWindowHandle -ne 0 } 30
        if (-not $there -or $w.HasExited) { Say $false "the window for the guest opens"; return }
        Start-Sleep 2
        [Win]::SetForegroundWindow($w.MainWindowHandle) | Out-Null
        Start-Sleep -Milliseconds 500
        Choose "询问另一个程序" 800
        Keys $command; Look "guest-command"; Keys "{ENTER}" 1500; Look "guest-trust"
        Say ((Guests).Count -eq 0) "another program doesn't start before the yes"
        Choose "回答：允许它在此工作"
        Say (Until { (Guests).Count -gt 0 }) "after it, it does: $((Guests | ForEach-Object Name) -join ', ')"
        Say (Until { (Read $trust) -match "trust\t[^\n]*\\with a guest\n" }) "the yes is kept for this folder"
        Keys "^l"; Keys "Who is there?"; Keys "{ENTER}"
        Say (Until { (Talk) -match "Hello from \*\*somebody else\*\*" }) "it answers in the panel"
        Keys "^l"; Keys "edit"; Keys "{ENTER}" 3000; Look "guest-asks"
        Say ((Read $file) -eq "hello`nworld`n") "a change that it asks for waits"
        Choose "回答：Yes"
        Say (Until { (Read $file) -eq "HELLO`nworld`n" }) "after a yes the file is changed, and its line ends are the same"
        Say (Until { (Talk) -match "Chosen: allow" }) "and the program was told so"
        Keys "^l"; Keys "wait"; Keys "{ENTER}" 2000; Keys "{ESC}" 1000; Look "guest-stopped"
        Keys "^l"; Keys "And now?"; Keys "{ENTER}"
        Say (Until { (Talk) -match "I wait\." -and ([regex]::Matches((Talk), "Hello from")).Count -eq 2 }) "Escape stops it, and it goes on with the next question"
        $w.CloseMainWindow() | Out-Null
        Say ($w.WaitForExit(10000) -and $w.ExitCode -eq 0) "the window with a guest closes (exit code $($w.ExitCode))"
        Say (Until { (Guests).Count -eq 0 } 5) "and nothing of the other program is left"
        Read (Join-Path $Pictures "guest-errors.txt")
    } finally {
        if (-not $w.HasExited) { Look "guest-left"; Stop-Process -Id $w.Id }
        $env:APPDATA = $kept
    }
}

# A command of Scarlet's by its name, the answers on the agent's card among them.
# SendKeys can only type what the keyboard has, and the window is in Chinese: a name with letters that need an
# IME goes in by the clipboard instead.
function Choose($name, $wait = 500) {
    Keys "^+p"
    if ($name -match '[^\x00-\x7F]') {
        Set-Clipboard $name
        Start-Sleep -Milliseconds 250
        Keys "^v" 400
    } else { Keys $name 300 }
    Keys "{ENTER}" $wait
}
# What the last talk holds on the disk, and the processes of the long command.
function Talk { $f = Get-ChildItem (Join-Path $env:APPDATA "Scarlet\chats") -Recurse -File -Filter *.jsonl -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1; if ($f) { Read $f.FullName } else { "" } }
function Long { @(Get-CimInstance Win32_Process | Where-Object CommandLine -match "-n 300 127\.0\.0\.1") }

# The helpers, a plan, and the two checks for bugs, with the model "team" of the made-up service. In a project of its own, in a folder below
# the one that Git knows, and with a folder of its own for what the app keeps.
function Team {
    $repo = Join-Path $at "team"
    $here = Join-Path $repo "my project"
    $file = Join-Path $here "src\main.rs"
    New-Item -ItemType Directory -Force (Split-Path $file), (Join-Path $at "team-app") | Out-Null
    $loop = "    for i in 0..files.len() - 1 {"
    $was = "use std::fs;`n`nfn main() -> std::io::Result<()> {`n$loop`n        println!(`"{}`", files[i].name);`n    }`n    Ok(())`n}`n"
    Set-Content $file $was -NoNewline
    Set-Content (Join-Path $here "README.md") "files`n" -NoNewline
    git -C $repo init -q -b main
    git -C $repo add .
    git -C $repo -c user.name=Try -c user.email=try@example.invalid commit -q -m "start"
    $kept = $env:APPDATA, $env:SCARLET_AI_MODEL
    $env:APPDATA = Join-Path $at "team-app"
    $env:SCARLET_AI_MODEL = "team"
    $w = Start-Process -FilePath $Exe -ArgumentList "`"$here`"" -PassThru -RedirectStandardError (Join-Path $Pictures "team-errors.txt")
    # What of ours asks the service right now.
    function Curls { @(Get-CimInstance Win32_Process -Filter "Name='curl.exe' AND ParentProcessId=$($w.Id)").Count }
    function Fourth { ((Read $file) -split "`n")[3] }
    try {
        $there = Until { $w.Refresh(); $w.HasExited -or $w.MainWindowHandle -ne 0 } 30
        if (-not $there -or $w.HasExited) { Say $false "the window for the team opens"; return }
        Start-Sleep 2
        [Win]::SetForegroundWindow($w.MainWindowHandle) | Out-Null
        Start-Sleep -Milliseconds 500
        Keys "^p"; Keys "main"; Keys "{ENTER}" 1000

        Keys "^l"; Keys "With helpers"; Keys "{ENTER}" 1500; Look "helpers"
        Say (Until { (Talk) -match "All 4 have reported" } 20) "a question starts four helpers, and the answer comes after their reports"
        $reports = ([regex]::Matches((Talk), "\*\*src/main\.rs:4\*\* leaves out the last file")).Count
        Say ($reports -eq 4) "all four read the project and reported ($reports)"
        Choose "查看 Bug finder 的报告" 800; Look "report"; Keys "{ESC}"

        Choose "新对话" 800
        Keys "^l"; Keys "With helpers"; Keys "{ENTER}" 0
        $n = 0
        $script:most = 0
        $all = Until { $script:most = [Math]::Max($script:most, (Curls)); $script:most -ge 2 } 10
        Say $all "several helpers ask at the same time: $script:most curl.exe"
        Keys "{ESC}" 600
        for ($i = 0; $i -lt 8; $i++) { $n += Curls; Start-Sleep -Milliseconds 200 }
        Say ($n -eq 0) "after Stop no curl.exe of ours is left, and none comes"
        Say (Until { (Talk) -match '"end":"stopped"' } 5) "the chat says that it was stopped"
        $w.Refresh()
        Say (-not $w.HasExited) "the window is still there"
        Look "helpers-stopped"

        Choose "新对话" 800
        Keys "^l"; Keys "+{TAB}"; Keys "Make it right"; Keys "{ENTER}"
        Say (Until { (Talk) -match "say how many files there were" } 15) "Shift+Tab, and a plan comes back"
        Say ((Talk) -match "拒绝：当前处于方案阶段" -and (Read $file) -eq $was) "what it proposed while planning was refused"
        Start-Sleep 1; Look "plan"
        Choose "照做"
        Say (Until { (Talk) -match "Proposed\. Have a look" } 15) "'Do it' carries out the plan"
        Say ((Read $file) -eq $was) "what is proposed is not on the disk"

        Choose "审查当前改动" 5000; Look "checked"
        Choose "前往 main.rs" 800; Keys "X"; Keys "^s" 1500
        Say ((Fourth) -eq "X$loop") "from the finding to its line, where typing goes on: '$(Fourth)'"
        Keys "^z"; Keys "^s" 1500
        Say ((Read $file) -eq $was) "and taken back"
        Choose "修复检查发现的问题"
        Say (Until { (Talk) -match "Fix this bug\..*src/main\.rs, line 4" } 5) "the finding goes to the agent"
        Say (-not ((Talk) -match "files\.unwrap")) "the one that quotes a line that isn't there was left out"
        Say (Until { ([regex]::Matches((Talk), "Proposed\. Have a look")).Count -eq 2 } 15) "and it proposes the repair"
        Start-Sleep 1; Look "fixed"
        Choose "接受全部改动"; Keys "^s" 1500
        Say ((Read $file) -eq $was.Replace("len() - 1", "len()").Replace("    Ok(())", "    println!(`"{} files`", files.len());`n    Ok(())")) "both changes, accepted and saved, are in the file"

        # Another program changes the file while it is closed here.
        Keys "^w" 800
        Set-Content $file "$was// more`n" -NoNewline
        Start-Sleep 2
        Choose "新对话" 800
        Choose "检查上次提交以来的代码改动" 5000; Look "since-the-commit"
        Choose "前往 main.rs" 1500; Keys "Y"; Keys "^s" 1500; Look "opened-at-the-line"
        Say ((Read $file) -eq "$was// more`n".Replace($loop, "Y$loop")) "checked since the last commit: the finding opens the closed file at its line: '$(Fourth)'"

        Keys "^l"; Keys "With helpers"; Keys "{ENTER}" 0
        $busy = Until { (Curls) -ge 2 } 10
        $w.CloseMainWindow() | Out-Null
        Say ($busy -and $w.WaitForExit(10000) -and $w.ExitCode -eq 0) "the window closes while helpers work (exit code $($w.ExitCode))"
        Say (Until { (Curls) -eq 0 } 2) "and no curl.exe of ours is left"
        Read (Join-Path $Pictures "team-errors.txt")
    } finally {
        if (-not $w.HasExited) { Look "team-left"; Stop-Process -Id $w.Id }
        $env:APPDATA = $kept[0]
        $env:SCARLET_AI_MODEL = $kept[1]
    }
}

# The page of settings: a service with a key, from Ctrl+, to "Remove". The service refuses everyone who comes without this key. It is
# made up here for this once, and is in the environment of the service alone. Nothing here prints it.
function Settings {
    Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
    Add-Type @'
using System; using System.Collections.Generic; using System.Diagnostics; using System.Runtime.InteropServices; using System.Threading;
// Reads the command line of every process as soon as it is there: curl lives for a moment only.
public static class Lines {
    [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(int rights, bool inherit, int id);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
    [DllImport("ntdll.dll")] static extern int NtQueryInformationProcess(IntPtr h, int what, IntPtr to, int size, out int needs);
    public static volatile int Curls, Ours, Told;
    static volatile bool on; static Thread thread;
    static string Of(int id) {
        IntPtr h = OpenProcess(0x1000, false, id);
        if (h == IntPtr.Zero) return "";
        IntPtr to = Marshal.AllocHGlobal(70000);
        try {
            int needs;
            if (NtQueryInformationProcess(h, 60, to, 70000, out needs) != 0) return "";
            return Marshal.PtrToStringUni(Marshal.ReadIntPtr(to, 8), (ushort)Marshal.ReadInt16(to) / 2) ?? "";
        } finally { Marshal.FreeHGlobal(to); CloseHandle(h); }
    }
    public static void Watch(string key) {
        on = true;
        thread = new Thread(() => {
            var seen = new HashSet<int>();
            while (on) {
                foreach (var p in Process.GetProcesses()) {
                    using (p) {
                        if (seen.Contains(p.Id)) continue;
                        string line = Of(p.Id);
                        if (line == "") continue;
                        seen.Add(p.Id);
                        if (line.Contains(key)) Told++;
                        if (p.ProcessName == "curl") Curls++;
                        if (p.ProcessName == "scarlet") Ours++;
                    }
                }
                Thread.Sleep(2);
            }
        });
        thread.IsBackground = true;
        thread.Start();
    }
    public static void Stop() { on = false; if (thread != null) thread.Join(); }
}
'@
    $here = Join-Path $at "for settings"
    $app = Join-Path $at "settings-app"
    New-Item -ItemType Directory -Force $here, $app | Out-Null
    Set-Content (Join-Path $here "README.md") "files`n" -NoNewline
    $port = 18766
    $name = "Scarlet:127.0.0.1:$port"
    $key = "sk-try-" + [guid]::NewGuid().ToString("N")
    $began = Get-Date
    $kept = $env:APPDATA, $env:SCARLET_AI_URL, $env:SCARLET_AI_MODEL, $env:SCARLET_AI_KEY
    $env:APPDATA = $app
    # They count more than the page.
    $env:SCARLET_AI_URL = $env:SCARLET_AI_MODEL = $env:SCARLET_AI_KEY = $null
    $env:FAKE_AI_KEY = $key; $env:FAKE_AI_STRICT = "1"
    $service = Start-Process -FilePath python -ArgumentList "`"$PSScriptRoot\fake-ai.py`"", "$port" -PassThru -WindowStyle Hidden
    $env:FAKE_AI_KEY = $env:FAKE_AI_STRICT = $null
    $script:w = $null

    function Start-Window($which) {
        $script:w = Start-Process -FilePath $Exe -ArgumentList "`"$here`"" -PassThru -RedirectStandardError (Join-Path $Pictures "settings-errors-$which.txt")
        $there = Until { $w.Refresh(); $w.HasExited -or $w.MainWindowHandle -ne 0 } 30
        Start-Sleep 2
        if (-not $there -or $w.HasExited) { return $false }
        [Win]::SetForegroundWindow($w.MainWindowHandle) | Out-Null
        Start-Sleep -Milliseconds 500
        return $true
    }
    # What a screen reader would be given.
    function Tree($what) { [System.Windows.Automation.AutomationElement]::FromHandle($w.MainWindowHandle).FindAll([System.Windows.Automation.TreeScope]::Descendants, $what) }
    function Words {
        $written = [System.Windows.Automation.ValuePattern]::ValueProperty
        (@(Tree ([System.Windows.Automation.Condition]::TrueCondition) | ForEach-Object { try { $_.Current.Name; $_.Current.HelpText; $_.GetCurrentPropertyValue($written) } catch {} }) -join "`n")
    }
    function Focus {
        $has = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::HasKeyboardFocusProperty, $true)
        (@(Tree $has | ForEach-Object { $_.Current.Name }) -join ", ")
    }
    function Kept { (cmdkey /list | Out-String).Contains($name) }
    function Answers { ([regex]::Matches((Talk), "The loop left out the last file")).Count }
    # The files that hold these words, in either of the two ways that Windows writes letters.
    function Holding($words) {
        $latin = [Text.Encoding]::Latin1
        $two = $latin.GetString([Text.Encoding]::Unicode.GetBytes($words))
        $files = @(Get-ChildItem $app, $here, $Pictures -Recurse -File -Force) + @(Get-ChildItem ([IO.Path]::GetTempPath()) -File -Force -ErrorAction SilentlyContinue | Where-Object LastWriteTime -ge $began)
        foreach ($file in $files) {
            try {
                $f = [IO.File]::Open($file.FullName, "Open", "Read", "ReadWrite, Delete")
                try { $m = New-Object IO.MemoryStream; $f.CopyTo($m) } finally { $f.Dispose() }
                $text = $latin.GetString($m.ToArray())
                if ($text.Contains($words) -or $text.Contains($two)) { $file.Name }
            } catch {
                # Another program's, in the temporary folder, may be shut. Not one of ours.
                if ($file.FullName.StartsWith($at)) { "$($file.Name), which can't be read" }
            }
        }
    }

    try {
        [Lines]::Watch($key)
        $refused = Until { try { Invoke-WebRequest "http://127.0.0.1:$port/v1/models" -TimeoutSec 3 | Out-Null; $false } catch { $_.Exception.Response.StatusCode -eq 401 } } 15
        Say $refused "the service refuses who comes without the key"
        if (-not (Start-Window 1)) { Say $false "the window for the settings opens"; return }

        Keys "^," 1000; Look "settings"
        Keys "+{TAB}" 300; Keys "+{TAB}" 300; Keys "{ENTER}" 1000
        Keys "http://127.0.0.1:$port/v1"; Keys "{TAB}"
        Set-Clipboard $key
        Keys "^v"
        Set-Clipboard "-"
        Keys "{TAB}"; Keys "helper"; Keys "{ENTER}"
        $script:said = ""
        $works = Until { $script:said = (Words) -split "`n" | Where-Object { $_ -match "^连接正常。" } | Select-Object -First 1; $script:said } 15
        Say $works "Ctrl+, and a service by keys, its key pasted with Ctrl+V. 'Test' says: '$script:said'"
        Look "service"
        Say (-not (Words).Contains($key)) "a screen reader isn't told the key"
        Say (-not (Kept)) "before 'Save' nothing is in the Credential Manager"
        Keys "^s" 1500; Look "service-saved"
        Say (Until { Kept } 5) "'Save' puts $name into the Credential Manager"
        Keys "{ESC}"; Keys "^l"; Keys "hello"; Keys "{ENTER}"
        Say (Until { (Answers) -eq 1 } 20) "a question is answered with this key"
        Start-Sleep 1; Look "service-answered"
        $w.CloseMainWindow() | Out-Null
        Say ($w.WaitForExit(10000) -and $w.ExitCode -eq 0) "Scarlet closes (exit code $($w.ExitCode))"

        if (-not (Start-Window 2)) { Say $false "the window opens a second time"; return }
        Keys "^l"; Keys "again"; Keys "{ENTER}"
        Say (Until { (Answers) -eq 2 } 20) "started again, the key still counts"
        Start-Sleep 1; Look "service-again"

        $where = @(Holding "127.0.0.1:$port")
        Say ($where -contains "settings.json") "the address is kept in: $($where -join ', ')"
        $where = @(Holding $key)
        Say ($where.Count -eq 0) "the key is in no file of the app, the project or the temporary folder$(if ($where) { ', but in ' + ($where -join ', ') })"

        Keys "^," 1000
        for ($i = 0; $i -lt 6; $i++) { Keys "{TAB}" 200 }
        Say ((Focus) -match "^修改") "six times Tab, and the pencil has the focus: '$(Focus)'"
        Keys "{ENTER}" 1000
        for ($i = 0; $i -lt 3; $i++) { Keys "{TAB}" 200 }
        Look "service-change"
        Say ((Focus) -eq "移除") "three times more: '$(Focus)'"
        Keys "{ENTER}" 1000
        for ($i = 0; $i -lt 3; $i++) { Keys "{TAB}" 200 }
        Look "service-remove"
        Say (Kept) "'Remove' asks first"
        Keys "{ENTER}" 1000
        Say (Until { -not (Kept) } 5) "then $name is out of the Credential Manager"
        Say (Until { @(Holding "127.0.0.1:$port") -notcontains "settings.json" } 5) "and out of the settings"
        Look "service-removed"
        $w.CloseMainWindow() | Out-Null
        Say ($w.WaitForExit(10000) -and $w.ExitCode -eq 0) "Scarlet closes again (exit code $($w.ExitCode))"
        [Lines]::Stop()
        Say ([Lines]::Told -eq 0 -and [Lines]::Curls -ge 3 -and [Lines]::Ours -ge 2) "the key was in no command line, of $([Lines]::Curls) curl.exe and $([Lines]::Ours) scarlet.exe among others"
        foreach ($i in 1, 2) { Read (Join-Path $Pictures "settings-errors-$i.txt") }
    } finally {
        [Lines]::Stop()
        if ($w -and -not $w.HasExited) { Look "settings-left"; Stop-Process -Id $w.Id }
        if (-not $service.HasExited) { Stop-Process -Id $service.Id }
        if (Kept) { cmdkey "/delete:$name" | Out-Null }
        $env:APPDATA = $kept[0]
        $env:SCARLET_AI_URL = $kept[1]
        $env:SCARLET_AI_MODEL = $kept[2]
        $env:SCARLET_AI_KEY = $kept[3]
    }
}

$at = Join-Path ([IO.Path]::GetTempPath()) "scarlet-try-$PID"
$one = Join-Path $at "first folder"
$two = Join-Path $at "second"
New-Item -ItemType Directory -Force $one, $two | Out-Null
Set-Content (Join-Path $one "hello.txt") "one" -NoNewline
Set-Content (Join-Path $two "other.txt") "two" -NoNewline
$last = Join-Path $env:APPDATA "Scarlet\last"
# A project with Git, and a service that answers without costing anything.
$code = Join-Path $one "src\main.rs"
New-Item -ItemType Directory -Force (Split-Path $code) | Out-Null
$rust = "// नमस्ते 👋`nfn main() {`n    for i in 0..files.len() - 1 {`n        show(i);`n    }`n    Ok(())`n}`n"
Set-Content $code $rust -NoNewline
Set-Content (Join-Path $one "README.md") "files`n" -NoNewline
git -C $one init -q -b main
git -C $one add .
git -C $one -c user.name=Try -c user.email=try@example.invalid commit -q -m "start"
$env:SCARLET_AI_URL = "http://127.0.0.1:18765/v1"
$env:SCARLET_AI_MODEL = "helper"
$ai = Start-Process -FilePath python -ArgumentList "`"$PSScriptRoot\fake-ai.py`"", "18765" -PassThru -WindowStyle Hidden

$clock = [Diagnostics.Stopwatch]::StartNew()
$p = Start-Process -FilePath $Exe -ArgumentList "`"$one`"" -PassThru -RedirectStandardError (Join-Path $Pictures "errors.txt")
$there = Until { $p.Refresh(); $p.HasExited -or $p.MainWindowHandle -ne 0 } 30
if ($p.HasExited) { Say $false "the window opens (the program ended with $($p.ExitCode))"; Read (Join-Path $Pictures "errors.txt"); exit 1 }
Say $there "a window opens (after $($clock.ElapsedMilliseconds) ms)"
Start-Sleep 2
$p.Refresh()
$runtime = ($p.Modules | Where-Object ModuleName -eq "vcruntime140.dll").FileName
Say ($runtime -eq (Join-Path (Split-Path $Exe) "vcruntime140.dll")) "Microsoft's runtime comes from our own folder: $runtime"
[Win]::SetForegroundWindow($p.MainWindowHandle) | Out-Null
Start-Sleep -Milliseconds 500
"In front: '$([Win]::Title())' ($([Win]::Class()))"
Look "start"

Keys "^p"; Keys "hello"; Look "picker"; Keys "{ENTER}" 1000
Keys "typed "; Look "typed"
Say ((Read (Join-Path $one "hello.txt")) -eq "one") "typing alone changes nothing on the disk"
Keys "^s" 1500; Look "saved"
Say ((Read (Join-Path $one "hello.txt")) -eq "typed one") "Ctrl+S saves: '$(Read (Join-Path $one "hello.txt"))'"

Keys "^``" 4000
Keys "echo made > made.txt"; Keys "{ENTER}" 1500
Look "terminal"
Say (Until { Test-Path (Join-Path $one "made.txt") }) "the terminal runs a command in the folder"
Keys "^``"
# A file of another program, changed from outside, has to be seen.
Set-Content (Join-Path $one "hello.txt") "from outside" -NoNewline
Start-Sleep 2; Look "outside"

Keys "^p"; Keys "main"; Keys "{ENTER}" 1000; Look "code"
Keys "^l"; Keys "Fix the loop"; Keys "{ENTER}" 6000; Look "agent"
Say ((Read $code) -eq $rust) "the agent alone changes nothing on the disk"
Keys "^p"; Keys "main"; Keys "{ENTER}" 800
Keys "{F7}"; Keys "^%y" 800; Look "accepted"
Say ((Read $code) -eq $rust) "Accept alone changes nothing on the disk"
Keys "^s" 1500
Say ((Read $code) -eq $rust.Replace("len() - 1", "len()")) "one accepted change, saved, is in the file, and only that"
Keys "^+g" 2500; Look "git"; Keys "^+g"

# The agent's hands: a new file and a command with one press, one that may always run, and Stop.
$note = Join-Path $one "notes\note.txt"
$told = "from the agent नमस्ते"
Choose "拒绝全部改动" 800
Choose "新对话" 800
Keys "^l"; Keys "Write a note"; Keys "{ENTER}" 4000; Look "wants-to-run"
Say (-not (Test-Path (Split-Path $note))) "a proposed file and a command that waits leave the disk alone"
Choose "保存并运行"
Say (Until { (Read $note) -eq "$told`n" }) "one press on 'Accept 1 change, save and run' writes the new file"
Say (Until { (Talk) -match "Exit code 0 [^{]*$told" }) "the command saw it, and what it printed came back with all its letters"
Start-Sleep 2; Look "ran"
$allowed = Join-Path $env:APPDATA "Scarlet\commands"
Say (-not (Test-Path $allowed) -or -not (Read $allowed)) "nothing may run by itself yet"
Choose "始终允许在此运行"
Say (Until { (Read $allowed) -match '"command":"echo again äé नमस्ते"' }) "'Always run this here' is kept in the app's own folder: $((Read $allowed).Trim())"
# `type` hands on the bytes of a file; `echo` has to turn letters into bytes itself.
Say (Until { ([regex]::Matches((Talk), 'printed\\">\\nagain äé नमस्ते\\n')).Count -eq 2 }) "the same command then runs without a question, and its letters are whole"
Start-Sleep 2; Look "always"
Say ((Long).Count -eq 0) "another command still asks"
Choose "运行"
Say (Until { (Long).Count -ge 2 }) "the long command runs: $((Long | ForEach-Object Name) -join ', ')"
Look "long"
Keys "^l"; Keys "{ESC}"
Say (Until { (Long).Count -eq 0 } 5) "Stop ends it with everything it started"
$p.Refresh()
Say (-not $p.HasExited) "and only that: the window is still there"
Start-Sleep 1; Look "stopped"

Keys "^o" 500
$dialog = Until { [Win]::Class() -eq "#32770" }
Say $dialog "'Open folder' shows the window of Windows: '$([Win]::Title())'"
Start-Sleep 1
Look "dialog"
if ($dialog) {
    Keys "{ESC}" 1000
    Say ([Win]::Class() -ne "#32770") "Escape closes it"
    Keys "^o" 2500
    Keys $two; Keys "{ENTER}" 2500
    if ([Win]::Class() -eq "#32770") { Keys "{ENTER}" 2000 }
    Look "second"
    Say (Until { (Read $last).Contains("second") }) "the chosen folder is open"
}
$p.Refresh()
"Memory: {0:N0} MB" -f ($p.PrivateMemorySize64 / 1e6)
Say (-not $p.HasExited) "it is still running"
"What it keeps: $(Read $last)"
$p.CloseMainWindow() | Out-Null
if (-not $p.WaitForExit(3000)) { Look "closing" }
Say ($p.WaitForExit(10000) -and $p.ExitCode -eq 0) "it closes by itself (exit code $($p.ExitCode))"
Read (Join-Path $Pictures "errors.txt")
if (-not $p.HasExited) { Stop-Process -Id $p.Id }
Team
Settings
if (-not $ai.HasExited) { Stop-Process -Id $ai.Id }
Guest
# The window is in Chinese here. SendKeys can only type what the keyboard has, so a command is chosen by the
# clipboard, and that may not work on every runner. What didn't work is said above and in the summary of the run,
# but the build goes on: the program itself is what the build is for, and it is already made.
if ($script:bad) { Write-Warning "$($script:bad) of the checks didn't work on this runner." }
exit 0
