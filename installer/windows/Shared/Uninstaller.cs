using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using Microsoft.Win32;

namespace VirtualComputer.Setup
{
    /// <summary>
    /// Удаление программы: ярлыки, запись в «Программы и компоненты», папка программы.
    /// Работы пользователя («Документы\Virtual Computer») не трогаются.
    /// </summary>
    internal static class Uninstaller
    {
        public static bool Remove(InstallRecord rec, Action<string> log, bool deleteProgramDir = true)
        {
            if (deleteProgramDir && Directory.Exists(rec.ProgramDir))
            {
                rec.EnsureSeparateUserDir();
                if (log != null) log("Удаляю " + rec.ProgramDir);
                // Сначала полностью убираем файлы. При занятой DLL или другом сбое сохраняем
                // install.json, запись установщика и ярлыки, чтобы следующий запуск мог повторить очистку.
                if (!DeleteDir(rec.ProgramDir, log)) return false;
            }
            foreach (string lnk in rec.Shortcuts)
                TryDelete(lnk, log);
            if (!string.IsNullOrEmpty(rec.StartMenuDir)) DeleteEmptyTree(rec.StartMenuDir, log);
            if (rec.RegisteredArp) RemoveArp(rec.AllUsers, rec.ArpKeyName, rec.ProgramDir, log);
            return true;
        }

        public static void RemoveArp(bool allUsers, string keyName, string installDir, Action<string> log)
        {
            try
            {
                RegistryKey root = allUsers ? Registry.LocalMachine : Registry.CurrentUser;
                string path = ArpPathFor(keyName);
                using (var k = root.OpenSubKey(path))
                {
                    if (k == null) return;
                    string registeredDir = Convert.ToString(k.GetValue("InstallLocation"));
                    if (string.IsNullOrWhiteSpace(registeredDir) || !SameDirectory(registeredDir, installDir))
                    {
                        if (log != null) log("Запись «Программы и компоненты» сохранена: она не указывает на " + installDir);
                        return;
                    }
                }
                root.DeleteSubKeyTree(path, false);
                if (log != null) log("Удалена запись в «Программах и компонентах»");
            }
            catch (Exception e)
            {
                if (log != null) log("Не удалось удалить запись реестра: " + e.Message);
            }
        }

        public const string ArpPath = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\" + InstallRecord.DefaultArpKeyName;

        public static string ArpPathFor(string keyName)
        {
            if (!IsValidArpKeyName(keyName)) throw new ArgumentException("Недопустимое имя ключа ARP", "keyName");
            return @"Software\Microsoft\Windows\CurrentVersion\Uninstall\" + keyName;
        }

        public static bool IsValidArpKeyName(string keyName)
        {
            if (string.IsNullOrWhiteSpace(keyName) || keyName.Length > 80) return false;
            return keyName.All(c => char.IsLetterOrDigit(c) || c == '-' || c == '_' || c == '.');
        }

        static bool SameDirectory(string left, string right)
        {
            if (string.IsNullOrWhiteSpace(left) || string.IsNullOrWhiteSpace(right)) return false;
            try
            {
                string a = Path.GetFullPath(left), b = Path.GetFullPath(right);
                string rootA = Path.GetPathRoot(a), rootB = Path.GetPathRoot(b);
                while (a.Length > rootA.Length && (a.EndsWith("\\") || a.EndsWith("/"))) a = a.Substring(0, a.Length - 1);
                while (b.Length > rootB.Length && (b.EndsWith("\\") || b.EndsWith("/"))) b = b.Substring(0, b.Length - 1);
                return string.Equals(a, b, StringComparison.OrdinalIgnoreCase);
            }
            catch (Exception) { return false; }
        }

        public static bool DeleteDir(string dir, Action<string> log)
        {
            const int attempts = 30;
            const int delayMs = 500;
            string installRecord = Path.Combine(dir, InstallRecord.FileName);
            bool preserveInstallRecord = File.Exists(installRecord);
            for (int attempt = 0; attempt < attempts; attempt++)
            {
                try
                {
                    if (!Directory.Exists(dir)) return true;
                    var failures = new System.Collections.Generic.List<Exception>();
                    DeleteContents(dir, preserveInstallRecord ? installRecord : null, failures);
                    if (failures.Count > 0) throw new IOException(failures[0].Message);
                    if (preserveInstallRecord && File.Exists(installRecord))
                    {
                        File.SetAttributes(installRecord, FileAttributes.Normal);
                        File.Delete(installRecord);
                    }
                    Directory.Delete(dir, false);
                    return !Directory.Exists(dir);
                }
                catch (Exception e)
                {
                    if (attempt == attempts - 1 && log != null) log("Не удалось удалить " + dir + ": " + e.Message);
                    if (attempt < attempts - 1) System.Threading.Thread.Sleep(delayMs);
                }
            }
            return !Directory.Exists(dir);
        }

        static void DeleteContents(string dir, string preservedFile, System.Collections.Generic.List<Exception> failures)
        {
            foreach (string file in Directory.GetFiles(dir))
            {
                if (preservedFile != null && string.Equals(Path.GetFullPath(file),
                        Path.GetFullPath(preservedFile), StringComparison.OrdinalIgnoreCase))
                    continue;
                try
                {
                    File.SetAttributes(file, FileAttributes.Normal);
                    File.Delete(file);
                }
                catch (Exception e) { failures.Add(e); }
            }
            foreach (string subdir in Directory.GetDirectories(dir))
            {
                try
                {
                    FileAttributes attributes = File.GetAttributes(subdir);
                    if ((attributes & FileAttributes.ReparsePoint) == 0)
                        DeleteContents(subdir, preservedFile, failures);
                    Directory.Delete(subdir, false);
                }
                catch (Exception e) { failures.Add(e); }
            }
        }

        static void TryDelete(string file, Action<string> log)
        {
            try
            {
                if (File.Exists(file)) File.Delete(file);
            }
            catch (Exception e)
            {
                if (log != null) log("Не удалось удалить " + file + ": " + e.Message);
            }
        }

        static void DeleteEmptyTree(string dir, Action<string> log)
        {
            try
            {
                if (!Directory.Exists(dir)) return;
                foreach (string sub in Directory.GetDirectories(dir)) DeleteEmptyTree(sub, log);
                if (Directory.GetFileSystemEntries(dir).Length == 0) Directory.Delete(dir);
            }
            catch (Exception e)
            {
                if (log != null) log("Не удалось удалить " + dir + ": " + e.Message);
            }
        }

        /// <summary>
        /// Удаление программы, запущенное из её же папки: копируем себя во временную папку,
        /// запускаем копию и выходим, чтобы папку можно было удалить.
        /// </summary>
        public static bool RelaunchFromTemp(string exePath, string args)
        {
            string tmp = Path.Combine(Path.GetTempPath(), "vcomputer-uninstall-" + Guid.NewGuid().ToString("N").Substring(0, 8) + ".exe");
            File.Copy(exePath, tmp, true);
            Process.Start(new ProcessStartInfo(tmp, args) { UseShellExecute = false });
            return true;
        }

        /// <summary>Удалить папку через несколько секунд (когда освободятся занятые файлы).</summary>
        public static void ScheduleDirDelete(string dir)
        {
            try
            {
                Process.Start(new ProcessStartInfo("cmd.exe",
                    "/c ping 127.0.0.1 -n 5 > nul & rmdir /s /q " + Proc.Quote(dir))
                { CreateNoWindow = true, UseShellExecute = false, WorkingDirectory = Path.GetTempPath() });
            }
            catch (Exception) { }
        }

        /// <summary>Удалить временную копию после выхода (через cmd с задержкой).</summary>
        public static void ScheduleSelfDelete(string exePath)
        {
            try
            {
                Process.Start(new ProcessStartInfo("cmd.exe",
                    "/c ping 127.0.0.1 -n 3 > nul & del /f /q " + Proc.Quote(exePath))
                { CreateNoWindow = true, UseShellExecute = false });
            }
            catch (Exception) { }
        }
    }
}
