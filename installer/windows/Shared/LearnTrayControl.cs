using System;
using System.Diagnostics;
using System.IO.Pipes;
using System.Security.Cryptography;
using System.Text;
using System.Threading;

namespace VirtualComputer.Setup
{
    /// <summary>Локальное управление tray-сеансом учебного помощника при обновлении.</summary>
    internal static class LearnTrayControl
    {
        public static string PipeName(string workspace)
        {
            using (var sha = SHA256.Create())
            {
                byte[] hash = sha.ComputeHash(Encoding.UTF8.GetBytes(
                    System.IO.Path.GetFullPath(workspace).TrimEnd('\\').ToUpperInvariant()));
                return "VirtualComputerLearn-" + BitConverter.ToString(hash, 0, 10).Replace("-", "");
            }
        }

        public static bool Send(string workspace, string command, int timeoutMs)
        {
            try
            {
                using (var pipe = new NamedPipeClientStream(".", PipeName(workspace), PipeDirection.Out))
                {
                    pipe.Connect(timeoutMs);
                    using (var writer = new System.IO.StreamWriter(pipe, Encoding.UTF8, 1024, true))
                    { writer.WriteLine(command); writer.Flush(); }
                }
                return true;
            }
            catch (TimeoutException) { return false; }
            catch (InvalidOperationException) { return false; }
            catch (System.IO.IOException) { return false; }
        }

        public static bool WaitForExit(string executable, int timeoutMs)
        {
            string expected = System.IO.Path.GetFullPath(executable);
            var until = DateTime.UtcNow.AddMilliseconds(timeoutMs);
            do
            {
                if (!IsRunning(expected)) return true;
                Thread.Sleep(100);
            } while (DateTime.UtcNow < until);
            return false;
        }

        public static bool IsRunning(string executable)
        {
            string expected = System.IO.Path.GetFullPath(executable);
            foreach (var process in Process.GetProcessesByName("launcher"))
            {
                try
                {
                    if (string.Equals(process.MainModule.FileName, expected, StringComparison.OrdinalIgnoreCase))
                        return true;
                }
                catch (Exception) { }
                finally { process.Dispose(); }
            }
            return false;
        }
    }
}
