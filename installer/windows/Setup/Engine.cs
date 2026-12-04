using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Threading;
using Microsoft.Win32;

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
        public bool Desktop = true;
        public string VsCode;             // null — без ярлыка VS Code
        public string StartMenuOverride;  // для проверки
        public bool RegisterArp = true;
        public bool AllowOnlineWheels = true;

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
            string dir = plan.ProgramDir;
            if (existing != null && !SameDirectory(dir, existing.ProgramDir))
                throw new InvalidOperationException("Отказ от замены: прежняя установка находится в другой папке. Она останется без изменений.");
            bool createdDir = false;
            var rec = new InstallRecord
            {
                Version = BuildVersion.Text,
                Mode = plan.OwnPython ? "own" : "existing",
                ProgramDir = dir,
                UserDir = plan.UserDir ?? "",
                AllUsers = plan.AllUsers,
                InstalledAt = DateTime.Now.ToString("s"),
            };
            try
            {
                if (existing != null)
                {
                    Step(2, "Удаляю прежнюю версию " + existing.Version + " (ваши программы остаются)");
                    Uninstaller.Remove(existing, log.Write);
                }
                if (Directory.Exists(dir) && Directory.EnumerateFileSystemEntries(dir).Any())
                    throw new InvalidOperationException("Папка " + dir + " не пуста. Выберите другую папку или удалите её.");
                Directory.CreateDirectory(dir);
                createdDir = true;
                string setupTmp = Path.Combine(dir, ".setup");
                string wheels = Path.Combine(setupTmp, "wheels");
                Directory.CreateDirectory(wheels);

                // vcomputer всегда из комплекта
                payload.Extract("vcomputer/" + payload.VcomputerWheel, Path.Combine(wheels, payload.VcomputerWheel));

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

                Step(80, "Файлы программы");
                WriteResource("launcher.exe", rec.LauncherExe);
                WriteResource("launcher.exe", rec.UninstallExe);     // та же программа: без параметров удаляет
                payload.ExtractTree("docs/", rec.DocsDir);
                payload.ExtractTree("examples/", Path.Combine(rec.ContentDir, "examples"));
                payload.ExtractTree("lessons/", Path.Combine(rec.ContentDir, "lessons"));
                WriteResource("app.ico", Path.Combine(dir, "vcomputer.ico"));
                Uninstaller.DeleteDir(setupTmp, log.Write);

                rec.VsCode = plan.VsCode ?? "";
                rec.Save();

                Step(85, "Папка «Мои программы»");
                UserData.Ensure(rec, log.Write);

                Step(90, "Ярлыки");
                CreateShortcuts(rec, plan);
                if (plan.RegisterArp)
                {
                    RegisterArp(rec);
                    rec.RegisteredArp = true;
                }
                rec.Save();
                Step(100, "Готово");
                return rec;
            }
            catch (Exception)
            {
                log.Write("Откат установки");
                try
                {
                    rec.ProgramDir = dir;
                    Uninstaller.Remove(rec, log.Write, createdDir);
                }
                catch (Exception e2) { log.Write("Откат не удался: " + e2.Message); }
                throw;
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

        void CreateShortcuts(InstallRecord rec, InstallPlan plan)
        {
            string programs = plan.StartMenuOverride ?? Environment.GetFolderPath(
                plan.AllUsers ? Environment.SpecialFolder.CommonPrograms : Environment.SpecialFolder.Programs);
            string menu = Path.Combine(programs, "Virtual Computer");
            rec.StartMenuDir = menu;
            string launcher = rec.LauncherExe;
            string icon = Path.Combine(rec.ProgramDir, "vcomputer.ico");
            // «@user» launcher.exe заменит папкой пользователя (для установки «для всех»)
            string user = plan.AllUsers || string.IsNullOrEmpty(plan.UserDir) ? "@user" : plan.UserDir;
            string userReal = rec.ResolveUserDir();
            string pc = user + "\\" + UserData.MyComputer;

            Action<string, string, string, string, string> lnk = (path, target, args, desc, ico) =>
            {
                Shortcut.Create(path, target, args, rec.ProgramDir, desc, ico);
                rec.Shortcuts.Add(path);
                log.Write("Ярлык: " + path);
            };

            lnk(Path.Combine(menu, "Virtual Computer.lnk"), launcher, "run " + Proc.Quote(pc),
                "Запустить «Мой компьютер»", icon);
            lnk(Path.Combine(menu, "Редактор IDLE.lnk"), launcher, "idle " + Proc.Quote(pc + "\\main.py"),
                "Открыть программу в редакторе IDLE", null);
            if (!string.IsNullOrEmpty(rec.VsCode))
                lnk(Path.Combine(menu, "Открыть в VS Code.lnk"), launcher, "code " + Proc.Quote(pc),
                    "Открыть «Мой компьютер» в VS Code", rec.VsCode);
            lnk(Path.Combine(menu, "Командная строка Virtual Computer.lnk"), launcher, "console " + Proc.Quote(pc),
                "Консоль с командами vcomputer и python", null);
            string learnDir = Path.Combine(user, "Обучение");
            lnk(Path.Combine(menu, "Учебный помощник.lnk"), launcher, "learn " + Proc.Quote(learnDir),
                "Уроки Python в локальном браузере", null);

            // примеры: по ярлыку на каждый
            foreach (string py in Directory.GetFiles(Path.Combine(rec.ContentDir, "examples"), "*.py").OrderBy(x => x))
            {
                string name = Path.GetFileNameWithoutExtension(py);
                string title = ExampleTitle(py, name);
                lnk(Path.Combine(menu, "Примеры", title + ".lnk"), launcher,
                    "script " + Proc.Quote(user + "\\" + UserData.Examples + "\\" + name + ".py"), title, icon);
            }

            // уроки: страница урока и его стартовая программа
            foreach (string lessonDir in Directory.GetDirectories(Path.Combine(rec.ContentDir, "lessons")).OrderBy(x => x))
            {
                string id = Path.GetFileName(lessonDir);
                string title = LessonTitle(Path.Combine(lessonDir, "lesson.md"), id);
                string html = Path.Combine(rec.DocsDir, "lessons", id + ".html");
                if (File.Exists(html)) lnk(Path.Combine(menu, "Уроки", title + ".lnk"), html, "", title, null);
                lnk(Path.Combine(menu, "Уроки", title + " — программа.lnk"), launcher,
                    "script " + Proc.Quote(user + "\\" + UserData.Lessons + "\\" + id + "\\start.py"), title, icon);
            }

            lnk(Path.Combine(menu, "Документация", "Virtual Computer.lnk"), Path.Combine(rec.DocsDir, "index.html"), "",
                "Описание и быстрый старт", null);
            lnk(Path.Combine(menu, "Документация", "Руководство программиста.lnk"), Path.Combine(rec.DocsDir, "guide.html"), "",
                "Функции vc.*, память, регистры, устройства", null);
            if (!plan.AllUsers)
                lnk(Path.Combine(menu, "Мои программы.lnk"), userReal, "", "Папка с вашими программами", null);
            lnk(Path.Combine(menu, "Удалить Virtual Computer.lnk"), rec.UninstallExe, "", "Удалить Virtual Computer", null);

            if (plan.Desktop)
            {
                string desktop = Environment.GetFolderPath(
                    plan.AllUsers ? Environment.SpecialFolder.CommonDesktopDirectory : Environment.SpecialFolder.DesktopDirectory);
                if (plan.StartMenuOverride != null) desktop = Path.Combine(plan.StartMenuOverride, "Desktop");
                lnk(Path.Combine(desktop, "Virtual Computer.lnk"), launcher, "run " + Proc.Quote(pc),
                    "Запустить «Мой компьютер»", icon);
            }
        }

        static string ExampleTitle(string py, string name)
        {
            // первая строка докстринга: «Змейка в текстовом режиме: ...» -> «Змейка в текстовом режиме»
            try
            {
                string first = File.ReadLines(py).FirstOrDefault() ?? "";
                first = first.Trim().Trim('"').Trim();
                int cut = first.IndexOfAny(new[] { ':', '.', '—' });
                if (cut > 0) first = first.Substring(0, cut).Trim();
                if (first.Length > 0) return SafeName(first);
            }
            catch (Exception) { }
            return name;
        }

        static string LessonTitle(string md, string id)
        {
            try
            {
                string first = File.ReadLines(md).FirstOrDefault() ?? "";
                first = first.TrimStart('#').Trim();
                if (first.Length > 0) return SafeName(first);
            }
            catch (Exception) { }
            return id;
        }

        static string SafeName(string s)
        {
            foreach (char c in Path.GetInvalidFileNameChars()) s = s.Replace(c, ' ');
            return s.Trim();
        }

        // --- «Программы и компоненты» -----------------------------------------

        void RegisterArp(InstallRecord rec)
        {
            RegistryKey root = rec.AllUsers ? Registry.LocalMachine : Registry.CurrentUser;
            using (var k = root.CreateSubKey(Uninstaller.ArpPath))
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
