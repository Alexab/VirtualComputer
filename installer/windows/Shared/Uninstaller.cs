using System;
using System.Diagnostics;
using System.IO;
using Microsoft.Win32;

namespace VirtualComputer.Setup
{
    /// <summary>
    /// Удаление программы: ярлыки, запись в «Программы и компоненты», папка программы.
    /// Работы пользователя («Документы\Virtual Computer») не трогаются.
    /// </summary>
    internal static class Uninstaller
    {
        public static void Remove(InstallRecord rec, Action<string> log, bool deleteProgramDir = true)
        {
            foreach (string lnk in rec.Shortcuts)
                TryDelete(lnk, log);
            if (!string.IsNullOrEmpty(rec.StartMenuDir)) DeleteEmptyTree(rec.StartMenuDir, log);
            if (rec.RegisteredArp) RemoveArp(rec.AllUsers, log);
            if (deleteProgramDir && Directory.Exists(rec.ProgramDir))
            {
                if (log != null) log("Удаляю " + rec.ProgramDir);
                DeleteDir(rec.ProgramDir, log);
            }
        }

        public static void RemoveArp(bool allUsers, Action<string> log)
        {
            try
            {
                RegistryKey root = allUsers ? Registry.LocalMachine : Registry.CurrentUser;
                root.DeleteSubKeyTree(ArpPath, false);
                if (log != null) log("Удалена запись в «Программах и компонентах»");
            }
            catch (Exception e)
            {
                if (log != null) log("Не удалось удалить запись реестра: " + e.Message);
            }
        }

        public const string ArpPath = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\" + InstallRecord.ArpKeyName;

        public static void DeleteDir(string dir, Action<string> log)
        {
            for (int attempt = 0; attempt < 5; attempt++)
            {
                try
                {
                    if (!Directory.Exists(dir)) return;
                    foreach (string f in Directory.GetFiles(dir, "*", SearchOption.AllDirectories))
                        File.SetAttributes(f, FileAttributes.Normal);
                    Directory.Delete(dir, true);
                    return;
                }
                catch (Exception e)
                {
                    if (attempt == 4 && log != null) log("Не удалось удалить " + dir + ": " + e.Message);
                    System.Threading.Thread.Sleep(400);
                }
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
