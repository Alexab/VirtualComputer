using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Pipes;
using System.Net;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace VirtualComputer.Setup
{
    /// <summary>
    /// launcher.exe — через него работают все ярлыки Virtual Computer. Убирает из окружения
    /// PYTHONHOME, PYTHONPATH и подобное, ставит Python первым в PATH и запускает нужное:
    ///
    ///   launcher.exe run [папка]        vcomputer run в папке компьютера («Мой компьютер»)
    ///   launcher.exe script файл.py     программа (пример, урок) обычным python
    ///   launcher.exe idle [файл]        редактор IDLE
    ///   launcher.exe code [папка]       VS Code
    ///   launcher.exe console [папка]    командная строка с готовыми python и vcomputer
    ///   launcher.exe learn [папка]      локальный учебный помощник
    ///   launcher.exe setup-user         создать папку пользователя («Документы\Virtual Computer»)
    ///   launcher.exe uninstall [/quiet] удалить Virtual Computer
    ///
    /// В путях «@user» заменяется папкой пользователя — так ярлыки установки «для всех» ведут
    /// каждого пользователя в его «Документы».
    /// </summary>
    internal static class Program
    {
        const string Title = "Virtual Computer";

        [STAThread]
        static int Main(string[] args)
        {
            Application.EnableVisualStyles();
            string exe = Process.GetCurrentProcess().MainModule.FileName;
            string programDir = Path.GetDirectoryName(exe);
            // uninstall.exe — та же программа: без параметров она удаляет Virtual Computer
            bool isUninstallExe = Path.GetFileNameWithoutExtension(exe).StartsWith("uninstall", StringComparison.OrdinalIgnoreCase)
                               || Path.GetFileNameWithoutExtension(exe).StartsWith("vcomputer-uninstall", StringComparison.OrdinalIgnoreCase);
            string command = args.Length > 0 && !args[0].StartsWith("/") ? args[0].ToLowerInvariant()
                           : isUninstallExe ? "uninstall" : "run";
            if (command == "uninstall" && (args.Length == 0 || args[0].StartsWith("/")))
                args = Prepend("uninstall", args);
            try
            {
                if (command == "uninstall") return Uninstall(exe, programDir, args);
                InstallRecord rec = InstallRecord.Load(programDir);
                if (rec == null) return Fail("Не найден " + InstallRecord.FileName + " рядом с launcher.exe. Переустановите Virtual Computer.");
                string arg = args.Length > 1 ? Expand(args[1], rec) : null;
                string userDir = rec.ResolveUserDir();
                if (command != "setup-user" && !File.Exists(Path.Combine(userDir, UserData.MyComputer, "vcomputer.toml")))
                    UserData.Ensure(rec, null);
                switch (command)
                {
                    case "run":
                        string folder = arg ?? Path.Combine(userDir, UserData.MyComputer);
                        return Start(rec.Python, new[] { "-E", "-s", "-m", "vcomputer", "run" }, folder, rec, true);
                    case "script":
                        if (arg == null) return Fail("Не указана программа.");
                        return Start(rec.Python, new[] { "-E", "-s", arg }, Path.GetDirectoryName(arg), rec, true);
                    case "idle":
                        var idleArgs = new List<string> { "-E", "-s", "-m", "idlelib" };
                        if (arg != null) idleArgs.Add(arg);
                        string cwd = arg != null ? Path.GetDirectoryName(arg) : Path.Combine(userDir, UserData.MyComputer);
                        return Start(string.IsNullOrEmpty(rec.Pythonw) ? rec.Python : rec.Pythonw, idleArgs.ToArray(), cwd, rec, false);
                    case "code":
                        if (string.IsNullOrEmpty(rec.VsCode) || !File.Exists(rec.VsCode)) return Fail("VS Code не найден.");
                        string codeDir = arg ?? Path.Combine(userDir, UserData.MyComputer);
                        return Start(rec.VsCode, new[] { codeDir }, codeDir, rec, false);
                    case "console":
                        string consoleDir = arg ?? Path.Combine(userDir, UserData.MyComputer);
                        string hello = "title Virtual Computer & echo Virtual Computer " + rec.Version
                                     + " & echo Команды: vcomputer run, vcomputer learn, vcomputer lesson, vcomputer check, vcomputer examples, python & echo.";
                        return Start(Environment.GetEnvironmentVariable("ComSpec") ?? "cmd.exe",
                                     new[] { "/K", "chcp 65001 > nul & " + hello }, consoleDir, rec, true, raw: true);
                    case "learn":
                        string learnDir = arg ?? Path.Combine(userDir, "Обучение");
                        Directory.CreateDirectory(learnDir);
                        return RunLearningTray(rec, learnDir);
                    case "docs":
                        return OpenDocs(rec, arg);
                    case "setup-user":
                        UserData.Ensure(rec, null);
                        return 0;
                    default:
                        return Fail("Неизвестная команда: " + command);
                }
            }
            catch (Exception e)
            {
                return Fail(e.Message);
            }
        }

        static string[] Prepend(string first, string[] rest)
        {
            var list = new List<string> { first };
            list.AddRange(rest);
            return list.ToArray();
        }

        static string Expand(string arg, InstallRecord rec)
        {
            if (arg.StartsWith("@user", StringComparison.OrdinalIgnoreCase))
                return rec.ResolveUserDir() + arg.Substring(5);
            return arg;
        }

        static int OpenDocs(InstallRecord rec, string page)
        {
            string target = string.IsNullOrEmpty(page)
                ? Path.Combine(rec.DocsDir, "index.html")
                : Path.Combine(rec.DocsDir, page);
            string fullTarget = Path.GetFullPath(target);
            string fullDocs = Path.GetFullPath(rec.DocsDir);
            if (!fullTarget.StartsWith(fullDocs.TrimEnd('\\') + "\\", StringComparison.OrdinalIgnoreCase)
                || !File.Exists(fullTarget))
                return Fail("Документация не найдена: " + fullTarget);
            Process.Start(new ProcessStartInfo(fullTarget) { UseShellExecute = true });
            return 0;
        }

        static int Start(string exe, string[] args, string cwd, InstallRecord rec, bool console, bool raw = false)
        {
            // raw: аргументы уже собраны в командную строку (cmd /K "...")
            string argLine = raw ? args[0] + " \"" + args[1] + "\"" : Proc.Join(args);
            var psi = new ProcessStartInfo(exe, argLine)
            {
                UseShellExecute = false,
                CreateNoWindow = !console,
                WorkingDirectory = Directory.Exists(cwd) ? cwd : rec.ResolveUserDir(),
            };
            Proc.CleanPythonEnv(psi.Environment, rec.Python);
            psi.Environment.Remove("PIP_NO_INPUT");
            Process.Start(psi);
            return 0;
        }

        static int RunLearningTray(InstallRecord rec, string workspace)
        {
            string pipeName = LearnTrayControl.PipeName(workspace);
            bool created;
            using (var mutex = new Mutex(true, pipeName, out created))
            {
                if (!created)
                {
                    try
                    {
                        using (var pipe = new NamedPipeClientStream(".", pipeName, PipeDirection.Out))
                        {
                            pipe.Connect(2000);
                            using (var writer = new StreamWriter(pipe, Encoding.UTF8, 1024, true))
                            { writer.WriteLine("open"); writer.Flush(); }
                        }
                        return 0;
                    }
                    catch (Exception e) { return Fail("Учебный помощник уже запущен, но не ответил: " + e.Message); }
                }

                var start = new ProcessStartInfo(rec.Python,
                    Proc.Join(new[] { "-E", "-s", "-m", "vcomputer", "learn", workspace,
                                     "--no-browser", "--launcher-ready" }))
                {
                    UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = workspace,
                    RedirectStandardOutput = true, RedirectStandardError = true,
                };
                Proc.CleanPythonEnv(start.Environment, rec.Python);
                start.Environment["PYTHONIOENCODING"] = "utf-8";
                var process = Process.Start(start);
                if (process == null) return Fail("Не удалось запустить учебный помощник.");
                var startupError = new StringBuilder();
                process.ErrorDataReceived += (s, e) => { if (e.Data != null) lock (startupError) startupError.AppendLine(e.Data); };
                process.BeginErrorReadLine();
                string readyLine = null;
                try
                {
                    var read = process.StandardOutput.ReadLineAsync();
                    if (!read.Wait(15000)) throw new TimeoutException("Сервер не сообщил адрес за 15 секунд.");
                    readyLine = read.Result;
                    if (readyLine == null || !readyLine.StartsWith("VC_LEARN_READY\t", StringComparison.Ordinal))
                    {
                        string error;
                        lock (startupError) error = startupError.ToString();
                        throw new InvalidOperationException(string.IsNullOrEmpty(error)
                            ? "Помощник завершился до запуска страницы." : error.Trim());
                    }
                    var fields = readyLine.Split('\t');
                    if (fields.Length != 3) throw new InvalidOperationException("Некорректный ответ учебного помощника.");
                    var context = new LearningTrayContext(rec, workspace, pipeName, fields[1], fields[2], process, mutex);
                    context.OpenBrowser();
                    Application.Run(context);
                    return 0;
                }
                catch (Exception e)
                {
                    try { KillTree(process); } catch (Exception) { }
                    return Fail("Не удалось открыть учебный помощник: " + e.Message);
                }
            }
        }

        static void KillTree(Process process)
        {
            if (process == null || process.HasExited) return;
            try
            {
                var kill = Process.Start(new ProcessStartInfo("taskkill.exe", "/PID " + process.Id + " /T /F")
                    { UseShellExecute = false, CreateNoWindow = true, RedirectStandardError = true, RedirectStandardOutput = true });
                if (kill != null) kill.WaitForExit(5000);
            }
            catch (Exception) { try { process.Kill(); } catch (Exception) { } }
        }

        sealed class LearningTrayContext : ApplicationContext
        {
            readonly InstallRecord record;
            readonly string workspace, pipeName, url, token;
            readonly Process server;
            readonly Mutex mutex;
            readonly NotifyIcon icon;
            readonly Form dispatcher;

            public LearningTrayContext(InstallRecord rec, string folder, string pipe, string page, string apiToken,
                                       Process child, Mutex owner)
            {
                record = rec; workspace = folder; pipeName = pipe; url = page; token = apiToken;
                server = child; mutex = owner;
                dispatcher = new Form { ShowInTaskbar = false, ShowIcon = false, Opacity = 0,
                    FormBorderStyle = FormBorderStyle.FixedToolWindow, WindowState = FormWindowState.Minimized };
                dispatcher.Show(); dispatcher.Hide();
                var menu = new ContextMenuStrip();
                menu.Items.Add("Открыть помощник", null, (s, e) => OpenBrowser());
                menu.Items.Add("Открыть папку работ", null, (s, e) => Process.Start("explorer.exe", workspace));
                menu.Items.Add("Справка и документация", null, (s, e) => OpenDocs(record, "index.html"));
                menu.Items.Add("Остановить программу", null, (s, e) => Post("/api/stop"));
                menu.Items.Add(new ToolStripSeparator());
                menu.Items.Add("Завершить", null, (s, e) => Shutdown());
                icon = new NotifyIcon
                {
                    Icon = File.Exists(Path.Combine(rec.ProgramDir, "vcomputer.ico"))
                        ? new Icon(Path.Combine(rec.ProgramDir, "vcomputer.ico")) : SystemIcons.Application,
                    Text = "Virtual Computer — учебный помощник", ContextMenuStrip = menu, Visible = true,
                };
                icon.DoubleClick += (s, e) => OpenBrowser();
                server.EnableRaisingEvents = true;
                server.Exited += (s, e) =>
                {
                    try { icon.Text = "Virtual Computer — помощник остановлен"; } catch (Exception) { }
                    try { dispatcher.BeginInvoke((Action)ExitThread); } catch (InvalidOperationException) { }
                };
                var pipeThread = new Thread(PipeLoop) { IsBackground = true, Name = "VC tray pipe" };
                pipeThread.Start();
            }

            public void OpenBrowser()
            {
                try { Process.Start(new ProcessStartInfo(url) { UseShellExecute = true }); }
                catch (Exception e) { MessageBox.Show("Не удалось открыть браузер: " + e.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Error); }
            }

            void PipeLoop()
            {
                while (!server.HasExited)
                {
                    try
                    {
                        using (var pipe = new NamedPipeServerStream(pipeName, PipeDirection.In, 1,
                            PipeTransmissionMode.Byte, PipeOptions.Asynchronous))
                        {
                            pipe.WaitForConnection();
                            using (var reader = new StreamReader(pipe, Encoding.UTF8))
                            {
                                string command = reader.ReadLine();
                                if (command == "open") OpenBrowser();
                                else if (command == "shutdown")
                                    dispatcher.BeginInvoke((Action)Shutdown);
                            }
                        }
                    }
                    catch (Exception) { return; }
                }
            }

            void Post(string path)
            {
                try
                {
                    var request = (HttpWebRequest)WebRequest.Create(url.TrimEnd('/') + path);
                    request.Method = "POST"; request.ContentType = "application/json";
                    request.Timeout = 5000; request.ReadWriteTimeout = 5000;
                    request.Headers["X-VC-Token"] = token; request.Headers["Origin"] = new Uri(url).GetLeftPart(UriPartial.Authority);
                    byte[] body = Encoding.UTF8.GetBytes("{}"); request.ContentLength = body.Length;
                    using (var stream = request.GetRequestStream()) stream.Write(body, 0, body.Length);
                    using (var response = (HttpWebResponse)request.GetResponse()) { }
                }
                catch (Exception) { }
            }

            void Shutdown()
            {
                Post("/api/session/shutdown");
                if (!server.WaitForExit(5000)) KillTree(server);
            }

            protected override void ExitThreadCore()
            {
                if (icon != null) { icon.Visible = false; icon.Dispose(); }
                if (dispatcher != null) dispatcher.Dispose();
                if (server != null && !server.HasExited) KillTree(server);
                if (mutex != null) { try { mutex.ReleaseMutex(); } catch (ApplicationException) { } }
                base.ExitThreadCore();
            }
        }

        static int Uninstall(string exe, string programDir, string[] args)
        {
            bool quiet = Array.Exists(args, a => a.Equals("/quiet", StringComparison.OrdinalIgnoreCase));
            int fromIndex = Array.FindIndex(args, a => a.Equals("/from", StringComparison.OrdinalIgnoreCase));
            string target = fromIndex >= 0 && fromIndex + 1 < args.Length ? args[fromIndex + 1] : programDir;
            InstallRecord rec = InstallRecord.Load(target);
            if (rec == null) return Fail("Не найден " + InstallRecord.FileName + " в " + target);

            bool insideProgramDir = exe.StartsWith(target.TrimEnd('\\') + "\\", StringComparison.OrdinalIgnoreCase);
            string rest = "uninstall /from " + Proc.Quote(target) + (quiet ? " /quiet" : "");
            if (rec.AllUsers && !IsAdmin())
            {
                // для всех пользователей нужны права администратора
                string copy = CopyToTemp(exe);
                try
                {
                    var p = Process.Start(new ProcessStartInfo(copy, rest) { UseShellExecute = true, Verb = "runas" });
                    if (quiet && p != null) { p.WaitForExit(); return p.ExitCode; }
                    return 0;
                }
                catch (System.ComponentModel.Win32Exception)
                {
                    return Fail("Для удаления нужны права администратора.");
                }
            }
            if (insideProgramDir)
            {
                string copy = CopyToTemp(exe);
                var p = Process.Start(new ProcessStartInfo(copy, rest) { UseShellExecute = false });
                if (quiet && p != null) { p.WaitForExit(); return p.ExitCode; }
                return 0;
            }
            if (!quiet && MessageBox.Show(
                    "Удалить Virtual Computer " + rec.Version + "?\n\nВаши программы в «" + rec.ResolveUserDir() + "» останутся.",
                    Title, MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes)
                return 5;
            string workspace = Path.Combine(rec.ResolveUserDir(), "Обучение");
            if (LearnTrayControl.IsRunning(rec.LauncherExe))
            {
                bool sent = false;
                var until = DateTime.UtcNow.AddSeconds(3);
                while (DateTime.UtcNow < until && !sent)
                {
                    sent = LearnTrayControl.Send(workspace, "shutdown", 500);
                    if (!sent) Thread.Sleep(100);
                }
                LearnTrayControl.WaitForExit(rec.LauncherExe, 8000);
            }
            var log = new List<string>();
            bool removed = Uninstaller.Remove(rec, log.Add);
            Uninstaller.ScheduleSelfDelete(exe);
            // launcher.exe в папке программы может быть ещё занят процессом, который нас запустил
            // и ждёт (тихое удаление) — тогда папку дочищаем через несколько секунд после выхода.
            bool onlyLauncherLeft = Directory.Exists(target) && Array.TrueForAll(
                Directory.GetFileSystemEntries(target),
                f => Path.GetFileName(f).Equals("launcher.exe", StringComparison.OrdinalIgnoreCase)
                  || Path.GetFileName(f).Equals("uninstall.exe", StringComparison.OrdinalIgnoreCase)
                  || Path.GetFileName(f).Equals(InstallRecord.FileName, StringComparison.OrdinalIgnoreCase));
            if (!removed && onlyLauncherLeft)
            {
                // Текущий uninstaller.exe может быть загружен родительским процессом, который ждёт код выхода.
                // Сохраняем отложенное удаление папки, но уже сейчас убираем ярлыки и запись программ.
                Uninstaller.Remove(rec, log.Add, false);
                Uninstaller.ScheduleDirDelete(target);
            }
            bool ok = !Directory.Exists(target) || (!removed && onlyLauncherLeft);
            if (!quiet)
                MessageBox.Show(ok ? "Virtual Computer удалён."
                        : "Virtual Computer удалён, но часть файлов удалить не удалось:\n" + target,
                        Title, MessageBoxButtons.OK, MessageBoxIcon.Information);
            return ok ? 0 : 1;
        }

        static string CopyToTemp(string exe)
        {
            string tmp = Path.Combine(Path.GetTempPath(), "vcomputer-uninstall-" + Guid.NewGuid().ToString("N").Substring(0, 8) + ".exe");
            File.Copy(exe, tmp, true);
            return tmp;
        }

        static bool IsAdmin()
        {
            return new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator);
        }

        static int Fail(string message)
        {
            MessageBox.Show(message, Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
