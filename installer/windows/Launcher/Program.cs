using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Security.Principal;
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
                        return Start(rec.Python, new[] { "-E", "-s", "-m", "vcomputer", "learn", learnDir },
                                     learnDir, rec, true);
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

        static int Start(string exe, string[] args, string cwd, InstallRecord rec, bool console, bool raw = false)
        {
            // raw: аргументы уже собраны в командную строку (cmd /K "...")
            string argLine = raw ? args[0] + " \"" + args[1] + "\"" : Proc.Join(args);
            var psi = new ProcessStartInfo(exe, argLine)
            {
                UseShellExecute = false,
                CreateNoWindow = false,
                WorkingDirectory = Directory.Exists(cwd) ? cwd : rec.ResolveUserDir(),
            };
            Proc.CleanPythonEnv(psi.Environment, rec.Python);
            psi.Environment.Remove("PIP_NO_INPUT");
            Process.Start(psi);
            return 0;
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
            var log = new List<string>();
            Uninstaller.Remove(rec, log.Add);
            Uninstaller.ScheduleSelfDelete(exe);
            // launcher.exe в папке программы может быть ещё занят процессом, который нас запустил
            // и ждёт (тихое удаление) — тогда папку дочищаем через несколько секунд после выхода.
            bool onlyLauncherLeft = Directory.Exists(target) && Array.TrueForAll(
                Directory.GetFileSystemEntries(target),
                f => Path.GetFileName(f).Equals("launcher.exe", StringComparison.OrdinalIgnoreCase)
                  || Path.GetFileName(f).Equals("uninstall.exe", StringComparison.OrdinalIgnoreCase));
            if (onlyLauncherLeft) Uninstaller.ScheduleDirDelete(target);
            bool ok = !Directory.Exists(target) || onlyLauncherLeft;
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
