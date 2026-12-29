using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Threading;
using Microsoft.Win32;
using System.Windows.Forms;

namespace VirtualComputer.Setup
{
    /// <summary>Что именно ставить: выбор пользователя после анализа.</summary>
    internal sealed class InstallPlan
    {
        public bool OwnPython = true;
        public PythonInfo Existing;
        public string ProgramDir;
        public string UserDir;            // пусто — «Документы\Virtual Computer»
        public bool AllUsers;
        public bool Desktop;
        public string VsCode;             // null — без ярлыка VS Code
        public string ArpKeyName = InstallRecord.DefaultArpKeyName;
        public string StartMenuOverride;  // для проверки
        public bool RegisterArp = true;
        public bool AllowOnlineWheels = true;
        public bool Quiet;

        public static string DefaultProgramDir(bool allUsers)
        {
            return allUsers
                ? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Virtual Computer")
                : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Programs\Virtual Computer");
        }
    }

    /// <summary>Установка по плану: Python, пакеты, файлы, папка пользователя, ярлыки, регистрация.</summary>
    internal sealed class Engine
    {
        readonly Payload payload;
        readonly ArtifactSource source;
        readonly Log log;
        public event Action<int, string> Progress;     // проценты, этап

        public Engine(Payload payload, ArtifactSource source, Log log)
        {
            this.payload = payload;
            this.source = source;
            this.log = log;
        }

        internal static bool SameDirectory(string left, string right)
        {
            if (string.IsNullOrWhiteSpace(left) || string.IsNullOrWhiteSpace(right)) return false;
            string a = Path.GetFullPath(left);
            string b = Path.GetFullPath(right);
            string rootA = Path.GetPathRoot(a);
            string rootB = Path.GetPathRoot(b);
            while (a.Length > rootA.Length && (a.EndsWith("\\") || a.EndsWith("/"))) a = a.Substring(0, a.Length - 1);
            while (b.Length > rootB.Length && (b.EndsWith("\\") || b.EndsWith("/"))) b = b.Substring(0, b.Length - 1);
            return string.Equals(a, b, StringComparison.OrdinalIgnoreCase);
        }

        void Step(int percent, string text)
        {
            log.Write("== " + text);
            var h = Progress;
            if (h != null) h(percent, text);
        }

        public InstallRecord Run(InstallPlan plan, InstallRecord existing, CancellationToken cancel)
        {
            string dir = Path.GetFullPath(plan.ProgramDir);
            if (existing != null && !SameDirectory(dir, existing.ProgramDir))
                throw new InvalidOperationException("Отказ от замены: прежняя установка находится в другой папке. Она останется без изменений.");
            LongPathPolicy.EnsureSupportedForInstall(dir, LongPathPolicy.Probe());
            bool createdDir = !Directory.Exists(dir);
            InstallSwitch switchJournal = null;
            var rec = new InstallRecord
            {
                Version = BuildVersion.Text,
                Mode = plan.OwnPython ? "own" : "existing",
                ProgramDir = dir,
                UserDir = plan.UserDir ?? "",
                AllUsers = plan.AllUsers,
                ArpKeyName = plan.ArpKeyName,
                InstalledAt = DateTime.Now.ToString("s"),
            };
            rec.EnsureSeparateUserDir();
            if (existing != null) existing.EnsureSeparateUserDir();
            if (existing == null && !createdDir && Directory.EnumerateFileSystemEntries(dir).Any())
                throw new InvalidOperationException("Папка " + dir + " не пуста. Выберите пустую или новую папку.");
            try
            {
                if (existing != null)
                {
                    string workspace = Path.Combine(existing.ResolveUserDir(), "Обучение");
                    if (LearnTrayControl.IsRunning(existing.LauncherExe))
                    {
                        if (!plan.Quiet)
                        {
                            var answer = MessageBox.Show(
                                "Сейчас открыт учебный помощник Virtual Computer. Перед обновлением его нужно закрыть; запущенная программа также остановится. Продолжить?",
                                "Обновление Virtual Computer", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
                            if (answer != DialogResult.Yes)
                                throw new OperationCanceledException("Обновление отменено.");
                        }
                        bool notified = false;
                        var readyUntil = DateTime.UtcNow.AddSeconds(3);
                        while (DateTime.UtcNow < readyUntil && !notified)
                        {
                            notified = LearnTrayControl.Send(workspace, "shutdown", 500);
                            if (!notified) Thread.Sleep(100);
                        }
                        if (!notified)
                            throw new InvalidOperationException(
                                "Обнаружен работающий учебный помощник, но ему не удалось отправить команду завершения. Закройте его через значок в трее и повторите обновление.");
                        if (!LearnTrayControl.WaitForExit(existing.LauncherExe, 8000))
                            throw new InvalidOperationException(
                                "Учебный помощник не завершился. Закройте его через значок Virtual Computer в системном трее и повторите обновление.");
                    }
                    Step(2, "Сохраняю прежнюю версию " + existing.Version + " до завершения обновления");
                }
                cancel.ThrowIfCancellationRequested();
                Directory.CreateDirectory(dir);
                switchJournal = new InstallSwitch(dir);
                switchJournal.PrepareProgram();
                string setupTmp = Path.Combine(dir, ".setup");
                string wheels = Path.Combine(setupTmp, "wheels");
                Directory.CreateDirectory(wheels);

                // vcomputer всегда из комплекта
                payload.Extract("vcomputer/" + payload.VcomputerWheel, Path.Combine(wheels, payload.VcomputerWheel));

                EnsureVcRedist(setupTmp, cancel);

                if (plan.OwnPython)
                {
                    Step(5, "Переносимый Python " + payload.PythonVersion);
                    string tar = source.Get(payload.Python, setupTmp, DownloadProgress(5, 40, "Python"), cancel);
                    Step(40, "Распаковываю Python");
                    string pyDir = Path.Combine(dir, "python");
                    int n = TarGz.Extract(tar, pyDir, "python/");
                    log.Write("Распаковано файлов: " + n);
                    File.Delete(tar);
                    rec.Python = Path.Combine(pyDir, "python.exe");
                    rec.Pythonw = Path.Combine(pyDir, "pythonw.exe");
                    if (!File.Exists(rec.Python)) throw new InvalidOperationException("После распаковки нет python.exe");
                    GetWheels(payload.Python.PythonTag, wheels, 50, cancel, true);
                }
                else
                {
                    var py = plan.Existing;
                    rec.BasePython = py.Exe;
                    Step(10, "Виртуальное окружение на " + py.Title);
                    string env = Path.Combine(dir, "env");
                    int rc = Proc.Run(py.Exe, new[] { "-E", "-X", "utf8", "-s", "-m", "venv", env }, dir, log.Write);
                    if (rc != 0) throw new InvalidOperationException("python -m venv завершился с кодом " + rc);
                    rec.Python = Path.Combine(env, @"Scripts\python.exe");
                    rec.Pythonw = Path.Combine(env, @"Scripts\pythonw.exe");
                    GetWheels(py.Tag, wheels, 30, cancel, plan.AllowOnlineWheels);
                }
                cancel.ThrowIfCancellationRequested();

                Step(65, "Устанавливаю vcomputer и pygame-ce");
                PipInstall(rec.Python, wheels, plan.AllowOnlineWheels && !plan.OwnPython);
                int check = Proc.Run(rec.Python, new[] { "-E", "-X", "utf8", "-s", "-m", "vcomputer", "--version" }, dir, log.Write);
                if (check != 0) throw new InvalidOperationException("vcomputer не запускается после установки");

                cancel.ThrowIfCancellationRequested();
                Step(80, "Файлы программы");
                switchJournal.TrackFile(rec.LauncherExe);
                switchJournal.TrackFile(rec.UninstallExe);
                switchJournal.TrackFile(Path.Combine(dir, "vcomputer.ico"));
                switchJournal.TrackFile(Path.Combine(dir, "THIRD_PARTY_NOTICES.md"));
                switchJournal.TrackFile(Path.Combine(dir, InstallRecord.FileName));
                WriteResource("launcher.exe", rec.LauncherExe);
                WriteResource("launcher.exe", rec.UninstallExe);     // та же программа: без параметров удаляет
                payload.ExtractTree("docs/", rec.DocsDir);
                if (payload.Has("THIRD_PARTY_NOTICES.md"))
                    payload.Extract("THIRD_PARTY_NOTICES.md", Path.Combine(dir, "THIRD_PARTY_NOTICES.md"));
                payload.ExtractTree("examples/", Path.Combine(rec.ContentDir, "examples"));
                payload.ExtractTree("lessons/", Path.Combine(rec.ContentDir, "lessons"));
                WriteResource("app.ico", Path.Combine(dir, "vcomputer.ico"));
                Uninstaller.DeleteDir(setupTmp, log.Write);

                rec.VsCode = plan.VsCode ?? "";
                rec.Save();

                Step(85, "Папка «Мои программы»");
                UserData.Ensure(rec, log.Write);

                Step(90, "Ярлыки");
                CreateShortcuts(rec, plan, switchJournal);
                if (plan.RegisterArp)
                {
                    switchJournal.TrackRegistry(rec);
                    RegisterArp(rec);
                    rec.RegisteredArp = true;
                }
                rec.Save();
                switchJournal.Commit();
                if (existing != null)
                {
                    // Убираем только прежние ярлыки и регистрацию, которые больше не используются.
                    existing.Shortcuts.RemoveAll(path => rec.Shortcuts.Contains(path, StringComparer.OrdinalIgnoreCase));
                    if (rec.RegisteredArp && rec.AllUsers == existing.AllUsers &&
                        string.Equals(rec.ArpKeyName, existing.ArpKeyName, StringComparison.OrdinalIgnoreCase))
                        existing.RegisteredArp = false;
                    Uninstaller.Remove(existing, log.Write, false);
                }
                Step(100, "Готово");
                return rec;
            }
            catch (Exception)
            {
                log.Write("Откат установки");
                try
                {
                    if (switchJournal != null) switchJournal.Rollback();
                }
                catch (Exception eSwitch) { log.Write("Откат журнала переключения: " + eSwitch.Message); }
                try
                {
                    // Журнал уже восстановил старые ярлыки и ARP. Повторное удаление
                    // по rec здесь затронуло бы восстановленную установку.
                    if (createdDir && Directory.Exists(dir) && !Directory.EnumerateFileSystemEntries(dir).Any())
                        Directory.Delete(dir);
                }
                catch (Exception e2) { log.Write("Откат не удался: " + e2.Message); }
                throw;
            }
        }

        void EnsureVcRedist(string setupTmp, CancellationToken cancel)
        {
            string vcVer;
            if (Analysis.CheckVcRedist(out vcVer))
            {
                log.Write("VC++ x64 Runtime уже установлен (" + vcVer + ") — установка не требуется.");
                return;
            }
            if (payload.VcRedist == null)
            {
                log.Write("Внимание: VC++ x64 Runtime не найден и не указан в манифесте.");
                return;
            }
            Step(4, "Устанавливаю Microsoft Visual C++ Runtime (x64)");
            string exePath = Path.Combine(setupTmp, payload.VcRedist.File);
            if (payload.Has("vcredist/" + payload.VcRedist.File))
            {
                payload.Extract("vcredist/" + payload.VcRedist.File, exePath);
                string got = Downloader.Sha256(exePath);
                if (!string.IsNullOrEmpty(payload.VcRedist.Sha256) && got != payload.VcRedist.Sha256)
                    throw new InvalidOperationException("Контрольная сумма vc_redist.x64.exe не совпала.");
            }
            else
            {
                exePath = source.Get(payload.VcRedist, setupTmp, null, cancel);
            }
            var psi = new ProcessStartInfo(exePath, "/install /quiet /norestart")
            {
                UseShellExecute = true,
                Verb = "runas",
                WindowStyle = ProcessWindowStyle.Hidden,
            };
            using (var proc = Process.Start(psi))
            {
                if (proc == null) throw new InvalidOperationException("Не удалось запустить vc_redist.x64.exe.");
                proc.WaitForExit();
                // 0 — успех, 3010 — требуется перезагрузка, 1638 — уже установлена более новая версия
                if (proc.ExitCode != 0 && proc.ExitCode != 3010 && proc.ExitCode != 1638)
                    throw new InvalidOperationException("Установка VC++ Runtime завершилась с кодом " + proc.ExitCode + ".");
                log.Write("VC++ x64 Runtime установлен (код " + proc.ExitCode + ").");
            }
        }

        Action<long, long> DownloadProgress(int from, int to, string what)
        {
            int last = -1;
            return (done, total) =>
            {
                if (total <= 0) return;
                int pct = from + (int)((to - from) * done / total);
                if (pct == last) return;
                last = pct;
                var h = Progress;
                if (h != null) h(pct, what + ": " + (done >> 20) + " из " + (total >> 20) + " МБ");
            };
        }

        void GetWheels(string tag, string wheels, int pct, CancellationToken cancel, bool allowOnline)
        {
            var w = payload.WheelFor(tag);
            if (w == null)
            {
                if (!allowOnline) throw new InvalidOperationException("Нет колеса pygame-ce для " + tag);
                log.Write("Колеса pygame-ce для " + tag + " в комплекте нет — pip скачает его из интернета");
                return;
            }
            Step(pct, "pygame-ce для " + tag);
            source.Get(w, wheels, DownloadProgress(pct, pct + 10, "pygame-ce"), cancel);
            var markdown = payload.Markdown();
            if (markdown != null) source.Get(markdown, wheels, null, cancel);
            if (tag == "cp310")
            {
                var t = payload.Tomli();
                if (t != null) source.Get(t, wheels, null, cancel);
            }
        }

        void PipInstall(string python, string wheels, bool online)
        {
            var args = new List<string> { "-E", "-X", "utf8", "-s", "-m", "pip", "install", "--no-warn-script-location",
                                          "--find-links", wheels, "--no-index", "vcomputer" };
            int rc = Proc.Run(python, args, wheels, log.Write);
            if (rc == 0) return;
            if (!online) throw new InvalidOperationException("pip install завершился с кодом " + rc);
            log.Write("Без интернета не получилось — пробую с PyPI");
            args.Remove("--no-index");
            rc = Proc.Run(python, args, wheels, log.Write);
            if (rc != 0) throw new InvalidOperationException("pip install завершился с кодом " + rc);
        }

        static void WriteResource(string name, string dest)
        {
            using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream(name))
            {
                if (s == null) return;
                Directory.CreateDirectory(Path.GetDirectoryName(dest));
                using (var f = File.Create(dest)) s.CopyTo(f);
            }
        }

        // --- ярлыки ------------------------------------------------------------

        void CreateShortcuts(InstallRecord rec, InstallPlan plan, InstallSwitch switchJournal)
        {
            string programs = plan.StartMenuOverride ?? Environment.GetFolderPath(
                plan.AllUsers ? Environment.SpecialFolder.CommonPrograms : Environment.SpecialFolder.Programs);
            string menu = Path.Combine(programs, "Virtual Computer");
            rec.StartMenuDir = menu;
            string launcher = rec.LauncherExe;
            string icon = Path.Combine(rec.ProgramDir, "vcomputer.ico");
            // «@user» launcher.exe заменит папкой пользователя (для установки «для всех»)
            string user = plan.AllUsers || string.IsNullOrEmpty(plan.UserDir) ? "@user" : plan.UserDir;
            Action<string, string, string, string, string> lnk = (path, target, args, desc, ico) =>
            {
                if (switchJournal != null) switchJournal.TrackFile(path);
                Shortcut.Create(path, target, args, rec.ProgramDir, desc, ico);
                rec.Shortcuts.Add(path);
                log.Write("Ярлык: " + path);
            };

            string learnDir = Path.Combine(user, "Обучение");
            lnk(Path.Combine(menu, "Virtual Computer.lnk"), launcher, "learn " + Proc.Quote(learnDir),
                "Учебный помощник и программы Virtual Computer", icon);

            if (plan.Desktop)
            {
                string desktop = Environment.GetFolderPath(
                    plan.AllUsers ? Environment.SpecialFolder.CommonDesktopDirectory : Environment.SpecialFolder.DesktopDirectory);
                if (plan.StartMenuOverride != null) desktop = Path.Combine(plan.StartMenuOverride, "Desktop");
                lnk(Path.Combine(desktop, "Virtual Computer.lnk"), launcher, "learn " + Proc.Quote(learnDir),
                    "Открыть учебный помощник Virtual Computer", icon);
            }
        }

        // --- «Программы и компоненты» -----------------------------------------

        void RegisterArp(InstallRecord rec)
        {
            RegistryKey root = rec.AllUsers ? Registry.LocalMachine : Registry.CurrentUser;
            using (var k = root.CreateSubKey(Uninstaller.ArpPathFor(rec.ArpKeyName)))
            {
                k.SetValue("DisplayName", "Virtual Computer");
                k.SetValue("DisplayVersion", rec.Version);
                k.SetValue("Publisher", "Virtual Computer");
                k.SetValue("InstallLocation", rec.ProgramDir);
                k.SetValue("DisplayIcon", Path.Combine(rec.ProgramDir, "vcomputer.ico"));
                k.SetValue("UninstallString", Proc.Quote(rec.UninstallExe));
                k.SetValue("QuietUninstallString", Proc.Quote(rec.UninstallExe) + " /quiet");
                k.SetValue("URLInfoAbout", "https://github.com/Alexab/VirtualComputer");
                k.SetValue("InstallDate", DateTime.Now.ToString("yyyyMMdd"));
                k.SetValue("EstimatedSize", (int)(DirSize(rec.ProgramDir) / 1024), RegistryValueKind.DWord);
                k.SetValue("NoModify", 1, RegistryValueKind.DWord);
                k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            }
            log.Write("Записано в «Программы и компоненты»");
        }

        static long DirSize(string dir)
        {
            try { return new DirectoryInfo(dir).EnumerateFiles("*", SearchOption.AllDirectories).Sum(f => f.Length); }
            catch (Exception) { return 0; }
        }
    }

    /// <summary>Ярлыки .lnk через WScript.Shell.</summary>
    internal static class Shortcut
    {
        public static void Create(string path, string target, string args, string workDir, string description, string icon)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            Type t = Type.GetTypeFromProgID("WScript.Shell");
            dynamic shell = Activator.CreateInstance(t);
            try
            {
                dynamic lnk = shell.CreateShortcut(path);
                lnk.TargetPath = target;
                lnk.Arguments = args ?? "";
                lnk.WorkingDirectory = workDir ?? "";
                lnk.Description = description ?? "";
                if (!string.IsNullOrEmpty(icon)) lnk.IconLocation = icon + ",0";
                lnk.Save();
                System.Runtime.InteropServices.Marshal.FinalReleaseComObject(lnk);
            }
            finally
            {
                System.Runtime.InteropServices.Marshal.FinalReleaseComObject(shell);
            }
        }
    }
}
