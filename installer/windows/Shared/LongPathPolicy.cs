using System;
using System.Diagnostics;
using System.IO;
using Microsoft.Win32;

namespace VirtualComputer.Setup
{
    internal sealed class LongPathStatus
    {
        public bool RegistryEnabled;
        public bool ProbeSucceeded;
        public string Detail;
        public bool Usable { get { return RegistryEnabled && ProbeSucceeded; } }
    }

    internal sealed class LongPathException : Exception
    {
        public LongPathException(string message) : base(message) { }
    }

    /// <summary>Проверка поддержки длинных путей Windows до распаковки Python и колёс.</summary>
    internal static class LongPathPolicy
    {
        const int SafePathLimit = 240;

        public static LongPathStatus Probe()
        {
            var status = new LongPathStatus();
            try
            {
                using (var key = Registry.LocalMachine.OpenSubKey(
                    @"SYSTEM\CurrentControlSet\Control\FileSystem", false))
                    status.RegistryEnabled = key != null && Convert.ToInt32(key.GetValue("LongPathsEnabled", 0)) == 1;
            }
            catch (Exception e)
            {
                status.Detail = "Не удалось прочитать LongPathsEnabled: " + e.Message;
            }

            string root = Path.Combine(Path.GetTempPath(), "vcomputer-long-path-" + Guid.NewGuid().ToString("N"));
            string path = root;
            int index = 0;
            while (path.Length < 275 && index++ < 10)
                path = Path.Combine(path, "probe-segment-0123456789-" + index.ToString("00"));
            string file = Path.Combine(path, "probe.txt");
            try
            {
                Directory.CreateDirectory(path);
                File.WriteAllText(file, "ok");
                status.ProbeSucceeded = File.ReadAllText(file) == "ok";
                if (!status.ProbeSucceeded) status.Detail = "Пробный файл длинного пути прочитан неверно.";
            }
            catch (Exception e)
            {
                status.ProbeSucceeded = false;
                status.Detail = "Проверка фактического создания длинного пути не прошла: " + e.Message;
            }
            finally
            {
                try { if (Directory.Exists(root)) Directory.Delete(root, true); }
                catch (Exception) { }
            }

            if (status.Detail == null)
                status.Detail = status.Usable
                    ? "создание файла длинного пути прошло."
                    : "фактический тест " + (status.ProbeSucceeded ? "прошёл" : "не прошёл") + ".";
            status.Detail = "LongPathsEnabled=" + (status.RegistryEnabled ? "1" : "0") + "; " + status.Detail;
            return status;
        }

        public static int EstimateLongestManagedPath(string programDir, int packagePathChars = 95)
        {
            string program = Path.GetFullPath(programDir).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            return program.Length + 1 + "python".Length + 1 + "Lib".Length + 1 + "site-packages".Length + 1 + packagePathChars;
        }

        public static void EnsureSupportedForInstall(string programDir, LongPathStatus status, int packagePathChars = 95)
        {
            int estimate = EstimateLongestManagedPath(programDir, packagePathChars);
            if (estimate <= SafePathLimit || (status != null && status.Usable)) return;
            throw new LongPathException(
                "Выбранный каталог программы слишком длинный для пакетов Virtual Computer (около "
                + estimate + " символов). "
                + "Выберите более короткий путь (например, C:\\Users\\...\\Virtual Computer) "
                + "или включите поддержку длинных путей Windows.");
        }

        /// <summary>Явное включение LongPathsEnabled с повышением прав; никогда не вызывается в тихом режиме.</summary>
        public static void EnableWithElevation()
        {
            string reg = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "reg.exe");
            var info = new ProcessStartInfo(reg,
                "add \"HKLM\\SYSTEM\\CurrentControlSet\\Control\\FileSystem\" /v LongPathsEnabled /t REG_DWORD /d 1 /f /reg:64")
            {
                UseShellExecute = true,
                Verb = "runas",
                WindowStyle = ProcessWindowStyle.Hidden,
            };
            using (var process = Process.Start(info))
            {
                if (process == null) throw new InvalidOperationException("Не удалось запустить reg.exe.");
                process.WaitForExit();
                if (process.ExitCode != 0)
                    throw new InvalidOperationException("Windows не включила поддержку длинных путей (код " + process.ExitCode + ").");
            }
        }
    }
}
