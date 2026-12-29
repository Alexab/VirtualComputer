// Тесты на временном дереве. Вход в Setup.Program, запуск Python, ARP и системное меню не используются.
using System;
using System.IO;

namespace VirtualComputer.Setup
{
    static class InstallSwitchTest
    {
        static void Require(bool ok, string description)
        {
            if (!ok) throw new InvalidOperationException(description);
        }

        static void Write(string path, string value)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            File.WriteAllText(path, value);
        }

        static void Main(string[] args)
        {
            string dir = Path.Combine(args[0], "Программа 1");
            string user = Path.Combine(args[0], "Мои работы");
            string progress = Path.Combine(user, "Обучение", "progress.json");
            string link = Path.Combine(args[0], "Меню", "Virtual Computer.lnk");
            string dll = Path.Combine(dir, "python", "DLLs", "test.dll");
            string env = Path.Combine(dir, "env", "Scripts", "python.exe");
            string docs = Path.Combine(dir, "docs", "index.html");
            string foreign = Path.Combine(dir, "note.txt");
            var old = new InstallRecord {
                ProgramDir = dir, UserDir = user, Python = Path.Combine(dir, "python", "python.exe"),
                Version = "0.1.1", StartMenuDir = Path.GetDirectoryName(link)
            };
            foreach (string path in new[] { old.Python, dll, old.LauncherExe, docs, link, foreign, progress })
                Write(path, "old");
            old.Shortcuts.Add(link);
            old.Save();
            var loaded = Analysis.LoadExisting(dir);
            Require(loaded != null && loaded.ResolveUserDir() == user && loaded.Shortcuts.Count == 1, "read 0.1.1");
            Require(Analysis.LoadExisting(user) == null, "foreign directory");
            Require(Options.Parse(new[] { "/action=uninstall", "/dir=" }).Errors.Count > 0, "empty /dir");
            loaded.EnsureSeparateUserDir();
            loaded.UserDir = Path.Combine(dir, "work");
            bool refused = false;
            try { loaded.EnsureSeparateUserDir(); }
            catch (IOException) { refused = true; }
            Require(refused, "workspace inside program");

            // Сбой перемещения: запись в журнале уже есть, резервной копии ещё нет.
            using (var locked = File.Open(dll, FileMode.Open, FileAccess.Read, FileShare.None))
            {
                var journal = new InstallSwitch(dir);
                bool blocked = false;
                try { journal.PrepareProgram(); }
                catch (IOException) { blocked = true; }
                catch (UnauthorizedAccessException) { blocked = true; }
                journal.Rollback();
                Require(blocked, "locked directory");
            }
            Require(File.ReadAllText(dll) == "old", "locked runtime survived");

            // Сбой до и после записи метаданных. Вторая попытка имитирует новый процесс.
            for (int attempt = 0; attempt < 2; ++attempt)
            {
                var journal = new InstallSwitch(dir);
                journal.PrepareProgram();
                Require(!File.Exists(old.Python), "runtime moved");
                Write(env, "new");
                Write(docs, "new");
                if (attempt == 0) journal.Rollback();
                else
                {
                    foreach (string path in new[] { old.LauncherExe, InstallRecord.PathIn(dir), link })
                    {
                        journal.TrackFile(path);
                        Write(path, "new");
                    }
                    InstallSwitch.Recover(dir);
                }
                InstallSwitch.Recover(dir);
                Require(Analysis.LoadExisting(dir).Version == "0.1.1", "restore old version");
                foreach (string path in new[] { old.Python, dll, old.LauncherExe, docs, link, foreign, progress })
                    Require(File.ReadAllText(path) == "old", "restore " + path);
                Require(!File.Exists(env), "remove failed replacement");
            }

            // Успех, затем повторное обновление на месте.
            for (int attempt = 0; attempt < 2; ++attempt)
            {
                var journal = new InstallSwitch(dir);
                journal.PrepareProgram();
                journal.TrackFile(InstallRecord.PathIn(dir));
                old.Version = "0.1.2";
                old.Python = env;
                Write(env, "new");
                old.Save();
                journal.Commit();
                InstallSwitch.Recover(dir);
                Require(Analysis.LoadExisting(dir).Version == "0.1.2", "commit");
                Require(!Directory.Exists(Path.Combine(dir, ".install-switch")), "cleanup");
                Require(File.ReadAllText(env) == "new" && !File.Exists(dll), "replace runtime");
                Require(File.ReadAllText(foreign) == "old" && File.ReadAllText(progress) == "old", "preserve work");
            }
        }
    }
}
