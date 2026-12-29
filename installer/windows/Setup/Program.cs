using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading;
using System.Windows.Forms;

namespace VirtualComputer.Setup
{
    internal static class Program
    {
        public const string Title = "Установка Virtual Computer";

        [STAThread]
        static int Main(string[] args)
        {
            var opt = Options.Parse(args);
            if (!opt.Quiet && opt.Errors.Count == 0)
            {
                int? dpiExit = DpiBootstrap.Run(args);
                if (dpiExit.HasValue) return dpiExit.Value;
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            if (opt.Errors.Count > 0)
            {
                string msg = opt.Errors.Contains("help") ? Options.Help : string.Join("\n", opt.Errors) + "\n\n" + Options.Help;
                if (!opt.Quiet) MessageBox.Show(msg, Title);
                Console.Error.WriteLine(msg);
                return opt.Errors.Contains("help") ? 0 : ExitCodes.BadArgs;
            }
            var session = new Session(opt);
            try
            {
                if (opt.Action == "uninstall") return session.RunUninstall();
                if (opt.Quiet) return session.RunQuiet();
                using (var form = new WizardForm(session))
                {
                    Application.Run(form);
                    return form.ExitCode;
                }
            }
            catch (Exception e)
            {
                session.Log.Write("Ошибка: " + e);
                if (!opt.Quiet) MessageBox.Show(e.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
                return ExitCodes.Error;
            }
            finally
            {
                session.Dispose();
            }
        }
    }

    /// <summary>Общее для мастера и тихого режима: комплект, журнал, анализ, установка, переход на полный.</summary>
    internal sealed class Session : IDisposable
    {
        public readonly Options Options;
        public readonly Log Log;
        public readonly Payload Payload;
        public readonly string TempDir;
        public readonly string ProbePath;
        public SystemReport Report;
        public InstallRecord Installed;

        public Session(Options options)
        {
            Options = options;
            TempDir = Path.Combine(Path.GetTempPath(), "vcomputer-setup-" + Process.GetCurrentProcess().Id);
            Directory.CreateDirectory(TempDir);
            Log = new Log(options.LogFile ?? Path.Combine(TempDir, "install.log"));
            Payload = new Payload();
            ProbePath = Path.Combine(TempDir, "probe.py");
            Payload.Extract("probe.py", ProbePath);
            Log.Write("Virtual Computer " + BuildVersion.Text + (Payload.IsFull ? " (полный установщик)" : " (lite-установщик)"));
        }

        public bool IsLite { get { return !Payload.IsFull; } }

        public SystemReport Analyze()
        {
            bool needNetwork = IsLite && string.IsNullOrEmpty(Options.Mirror);
            Report = Analysis.Run(Payload, ProbePath, needNetwork, Options.Dir, Options.ArpKeyName, Log.Write);
            Log.Write(Report.Describe(IsLite));
            return Report;
        }

        /// <summary>План из параметров командной строки (тихий режим, повторный запуск).</summary>
        public InstallPlan PlanFromOptions(out string error)
        {
            error = null;
            var plan = new InstallPlan
            {
                AllUsers = Options.AllUsers || (Report.Existing != null && Report.Existing.AllUsers),
                ProgramDir = Options.Dir ?? (Report.Existing != null ? Report.ExistingDir : InstallPlan.DefaultProgramDir(Options.AllUsers)),
                UserDir = Options.UserDir ?? Report.Existing?.UserDir,
                Desktop = Options.Desktop,
                ArpKeyName = Options.ArpKeyName,
                VsCode = Options.VsCode ? Report.VsCode : null,
                StartMenuOverride = Options.StartMenu,
                RegisterArp = !Options.NoArp,
                Quiet = Options.Quiet,
            };
            if (plan.AllUsers) plan.UserDir = null;
            if (Options.Mode == "existing")
            {
                plan.OwnPython = false;
                plan.Existing = string.IsNullOrEmpty(Options.Python)
                    ? Report.SuitablePythons.FirstOrDefault()
                    : Report.Pythons.FirstOrDefault(p => string.Equals(p.Exe, Path.GetFullPath(Options.Python), StringComparison.OrdinalIgnoreCase));
                if (plan.Existing == null) { error = "Подходящий Python не найден"; return null; }
                if (!plan.Existing.Suitable) { error = "Python не подходит: " + string.Join("; ", plan.Existing.Problems); return null; }
            }
            return plan;
        }

        public bool NeedsElevation(InstallPlan plan)
        {
            bool replacingAllUsers = ExistingForPlan(plan) != null && Report.Existing.AllUsers;
            return !Report.IsAdmin && (plan.AllUsers || replacingAllUsers);
        }

        InstallRecord ExistingForPlan(InstallPlan plan)
        {
            return Report.Existing != null && Engine.SameDirectory(plan.ProgramDir, Report.ExistingDir)
                ? Report.Existing : null;
        }

        public InstallRecord Install(InstallPlan plan, Action<int, string> progress, CancellationToken cancel)
        {
            InstallSwitch.Recover(plan.ProgramDir);
            // После восстановления install.json может снова указывать на прежнюю версию.
            Report.Existing = Analysis.LoadExisting(plan.ProgramDir);
            Report.ExistingDir = Report.Existing?.ProgramDir;
            var engine = new Engine(Payload, new ArtifactSource(Payload, Options.Mirror, Log.Write), Log);
            if (progress != null) engine.Progress += progress;
            Installed = engine.Run(plan, ExistingForPlan(plan), cancel);
            Log.CopyTo(Path.Combine(plan.ProgramDir, "install.log"));
            return Installed;
        }

        public int RunUninstall()
        {
            Analyze();
            var existing = Report.Existing;
            if (existing == null)
            {
                Log.Write("Установленная версия Virtual Computer не найдена.");
                return ExitCodes.Error;
            }
            if (existing.AllUsers && !Report.IsAdmin)
            {
                Log.Write("Для удаления установки для всех пользователей нужны права администратора.");
                return ExitCodes.NeedAdmin;
            }
            string workspace = Path.Combine(existing.ResolveUserDir(), "Обучение");
            if (LearnTrayControl.IsRunning(existing.LauncherExe))
            {
                LearnTrayControl.Send(workspace, "shutdown", 1000);
                if (!LearnTrayControl.WaitForExit(existing.LauncherExe, 8000))
                {
                    Log.Write("Учебный помощник не завершился. Закройте его через значок в трее и повторите удаление.");
                    return ExitCodes.Error;
                }
            }
            InstallSwitch.Recover(existing.ProgramDir);
            bool ok = Uninstaller.Remove(existing, Log.Write);
            Log.Write(ok ? "Удаление завершено." : "Не удалось удалить часть файлов.");
            return ok ? ExitCodes.Ok : ExitCodes.Error;
        }

        // --- тихий режим ---------------------------------------------------------

        public int RunQuiet()
        {
            Analyze();
            string error;
            var plan = PlanFromOptions(out error);
            if (plan == null) { Log.Write(error); return ExitCodes.NoPython; }
            if (NeedsElevation(plan)) { Log.Write("Для установки для всех пользователей нужны права администратора"); return ExitCodes.NeedAdmin; }
            try
            {
                Install(plan, null, CancellationToken.None);
                Log.Write("Установлено в " + plan.ProgramDir);
                return ExitCodes.Ok;
            }
            catch (DownloadFailedException e)
            {
                Log.Write("Не удалось скачать: " + e.Message);
                if (!Options.FallbackFull) return ExitCodes.DownloadFailed;
                Log.Write("Перехожу на полный установщик (/fallback=full)");
                try
                {
                    string full = DownloadFull(null, CancellationToken.None);
                    return RunFull(full, quiet: true, wait: true);
                }
                catch (Exception e2)
                {
                    Log.Write("Полный установщик скачать не удалось: " + e2.Message);
                    return ExitCodes.DownloadFailed;
                }
            }
            catch (Exception e)
            {
                Log.Write("Ошибка: " + e.Message);
                return ExitCodes.Error;
            }
        }

        // --- переход на полный установщик (lite) ------------------------------------

        public string DownloadFull(Action<long, long> progress, CancellationToken cancel)
        {
            if (string.IsNullOrEmpty(Payload.FullInstallerUrl)) throw new DownloadFailedException("Адрес полного установщика неизвестен");
            string dest = Path.Combine(Downloader.CacheDir, Payload.FullInstallerFile);
            Directory.CreateDirectory(Downloader.CacheDir);
            if (File.Exists(dest) && Downloader.Sha256(dest) == Payload.FullInstallerSha256) return dest;
            var urls = new[] { Payload.FullInstallerUrl };
            Downloader.Fetch(urls, string.IsNullOrEmpty(Payload.FullInstallerSha256) ? null : Payload.FullInstallerSha256,
                             0, dest, Log.Write, progress, cancel);
            return dest;
        }

        /// <summary>Проверить выбранный пользователем файл полного установщика.</summary>
        public bool CheckFullFile(string path, out string error)
        {
            error = null;
            if (string.IsNullOrEmpty(Payload.FullInstallerSha256)) return true;
            string got = Downloader.Sha256(path);
            if (got == Payload.FullInstallerSha256) return true;
            error = "Это не тот полный установщик (контрольная сумма не совпадает). Нужен " + Payload.FullInstallerFile;
            return false;
        }

        public int RunFull(string exe, bool quiet, bool wait)
        {
            var psi = new ProcessStartInfo(exe, Options.ToArgs(quiet, false)) { UseShellExecute = true };
            var p = Process.Start(psi);
            if (!wait || p == null) return ExitCodes.Ok;
            p.WaitForExit();
            return p.ExitCode;
        }

        public void Dispose()
        {
            Payload.Dispose();
            try { Directory.Delete(TempDir, true); } catch (Exception) { }
        }
    }
}
