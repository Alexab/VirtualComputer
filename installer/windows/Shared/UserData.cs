using System;
using System.IO;
using System.Text;

namespace VirtualComputer.Setup
{
    /// <summary>
    /// Папка с работами пользователя («Документы\Virtual Computer»): «Мой компьютер», «Примеры», «Уроки».
    /// Создаётся установщиком для текущего пользователя и launcher.exe при первом запуске у других
    /// пользователей (установка «для всех»). Существующие файлы никогда не перезаписываются.
    /// </summary>
    internal static class UserData
    {
        public const string MyComputer = "Мой компьютер";
        public const string Examples = "Примеры";
        public const string Lessons = "Уроки";

        public static void Ensure(InstallRecord rec, Action<string> log)
        {
            string root = rec.ResolveUserDir();
            Directory.CreateDirectory(root);
            string pc = Path.Combine(root, MyComputer);
            if (!File.Exists(Path.Combine(pc, "vcomputer.toml")))
            {
                if (log != null) log("Создаю «" + MyComputer + "» в " + root);
                int rc = Proc.Run(rec.Python, new[] { "-E", "-X", "utf8", "-s", "-m", "vcomputer", "init", pc, "--name", MyComputer },
                                  root, log, 5 * 60 * 1000);
                if (rc != 0) throw new InvalidOperationException("vcomputer init завершился с кодом " + rc);
            }
            CopyNew(Path.Combine(rec.ContentDir, "examples"), Path.Combine(root, Examples));
            CopyNew(Path.Combine(rec.ContentDir, "lessons"), Path.Combine(root, Lessons));
            if (!string.IsNullOrEmpty(rec.VsCode)) WriteVsCodeSettings(pc, rec.Python);
        }

        static void CopyNew(string src, string dst)
        {
            if (!Directory.Exists(src)) return;
            foreach (string file in Directory.GetFiles(src, "*", SearchOption.AllDirectories))
            {
                string rel = file.Substring(src.Length).TrimStart('\\');
                string target = Path.Combine(dst, rel);
                if (File.Exists(target)) continue;
                Directory.CreateDirectory(Path.GetDirectoryName(target));
                File.Copy(file, target);
            }
        }

        /// <summary>.vscode/settings.json: VS Code сразу знает, каким Python запускать программы.</summary>
        static void WriteVsCodeSettings(string folder, string python)
        {
            string dir = Path.Combine(folder, ".vscode");
            string path = Path.Combine(dir, "settings.json");
            if (File.Exists(path)) return;
            Directory.CreateDirectory(dir);
            string json = "{\n  \"python.defaultInterpreterPath\": \"" + python.Replace("\\", "\\\\") + "\",\n"
                        + "  \"python.terminal.activateEnvironment\": false,\n"
                        + "  \"terminal.integrated.env.windows\": { \"PYTHONHOME\": null, \"PYTHONPATH\": null }\n}\n";
            File.WriteAllText(path, json, new UTF8Encoding(false));
        }
    }
}
