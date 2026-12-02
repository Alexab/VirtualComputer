using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Web.Script.Serialization;

namespace VirtualComputer.Setup
{
    /// <summary>
    /// install.json в папке программы: что и как установлено. Читают установщик (обновление,
    /// удаление) и launcher.exe (запуск, создание папки пользователя).
    /// </summary>
    internal sealed class InstallRecord
    {
        public const string FileName = "install.json";
        public const string ArpKeyName = "VirtualComputer";

        public string Version = "";
        public string Mode = "own";              // own | existing
        public string ProgramDir = "";
        public string Python = "";               // python.exe, в который установлен vcomputer
        public string Pythonw = "";
        public string BasePython = "";           // для existing: исходный Python
        public string UserDir = "";              // пусто — «Документы\Virtual Computer» каждого пользователя
        public bool AllUsers;
        public bool RegisteredArp;
        public string StartMenuDir = "";
        public string VsCode = "";               // Code.exe, если ярлык VS Code создан
        public List<string> Shortcuts = new List<string>();
        public string InstalledAt = "";

        public static string PathIn(string programDir)
        {
            return System.IO.Path.Combine(programDir, FileName);
        }

        public void Save()
        {
            var d = new Dictionary<string, object>
            {
                { "version", Version }, { "mode", Mode }, { "program_dir", ProgramDir },
                { "python", Python }, { "pythonw", Pythonw }, { "base_python", BasePython },
                { "user_dir", UserDir }, { "all_users", AllUsers }, { "registered_arp", RegisteredArp },
                { "start_menu_dir", StartMenuDir }, { "vscode", VsCode },
                { "shortcuts", Shortcuts }, { "installed_at", InstalledAt },
            };
            string json = new JavaScriptSerializer().Serialize(d);
            File.WriteAllText(PathIn(ProgramDir), Json.Pretty(json), new UTF8Encoding(false));
        }

        public static InstallRecord Load(string programDir)
        {
            string path = PathIn(programDir);
            if (!File.Exists(path)) return null;
            var d = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(
                File.ReadAllText(path, Encoding.UTF8));
            var r = new InstallRecord
            {
                Version = Json.Str(d, "version"),
                Mode = Json.Str(d, "mode", "own"),
                ProgramDir = programDir,
                Python = Json.Str(d, "python"),
                Pythonw = Json.Str(d, "pythonw"),
                BasePython = Json.Str(d, "base_python"),
                UserDir = Json.Str(d, "user_dir"),
                AllUsers = Json.Bool(d, "all_users"),
                RegisteredArp = Json.Bool(d, "registered_arp"),
                StartMenuDir = Json.Str(d, "start_menu_dir"),
                VsCode = Json.Str(d, "vscode"),
                InstalledAt = Json.Str(d, "installed_at"),
            };
            object list;
            if (d.TryGetValue("shortcuts", out list) && list is System.Collections.ArrayList)
                foreach (var s in (System.Collections.ArrayList)list) r.Shortcuts.Add(Convert.ToString(s));
            return r;
        }

        /// <summary>Папка с работами пользователя: своя из install.json или «Документы\Virtual Computer».</summary>
        public string ResolveUserDir()
        {
            if (!string.IsNullOrEmpty(UserDir)) return UserDir;
            return DefaultUserDir();
        }

        public static string DefaultUserDir()
        {
            return System.IO.Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "Virtual Computer");
        }

        public string ContentDir { get { return System.IO.Path.Combine(ProgramDir, "content"); } }
        public string DocsDir { get { return System.IO.Path.Combine(ProgramDir, "docs"); } }
        public string LauncherExe { get { return System.IO.Path.Combine(ProgramDir, "launcher.exe"); } }
        public string UninstallExe { get { return System.IO.Path.Combine(ProgramDir, "uninstall.exe"); } }
    }

    /// <summary>Мелкие помощники для JSON (JavaScriptSerializer отдаёт словари и ArrayList).</summary>
    internal static class Json
    {
        public static string Str(IDictionary<string, object> d, string key, string def = "")
        {
            object v;
            return d != null && d.TryGetValue(key, out v) && v != null ? Convert.ToString(v) : def;
        }

        public static bool Bool(IDictionary<string, object> d, string key)
        {
            object v;
            return d != null && d.TryGetValue(key, out v) && v is bool && (bool)v;
        }

        public static long Long(IDictionary<string, object> d, string key)
        {
            object v;
            return d != null && d.TryGetValue(key, out v) && v != null ? Convert.ToInt64(v) : 0;
        }

        public static IDictionary<string, object> Obj(IDictionary<string, object> d, string key)
        {
            object v;
            return d != null && d.TryGetValue(key, out v) ? v as IDictionary<string, object> : null;
        }

        public static List<IDictionary<string, object>> List(IDictionary<string, object> d, string key)
        {
            var result = new List<IDictionary<string, object>>();
            object v;
            if (d != null && d.TryGetValue(key, out v) && v is System.Collections.ArrayList)
                foreach (var item in (System.Collections.ArrayList)v)
                    if (item is IDictionary<string, object>) result.Add((IDictionary<string, object>)item);
            return result;
        }

        public static List<string> Strings(IDictionary<string, object> d, string key)
        {
            var result = new List<string>();
            object v;
            if (d != null && d.TryGetValue(key, out v) && v is System.Collections.ArrayList)
                foreach (var item in (System.Collections.ArrayList)v) result.Add(Convert.ToString(item));
            return result;
        }

        public static IDictionary<string, object> Parse(string text)
        {
            return new JavaScriptSerializer { MaxJsonLength = int.MaxValue }
                .Deserialize<Dictionary<string, object>>(text);
        }

        /// <summary>Отступы для читаемости install.json (сериализатор пишет в одну строку).</summary>
        public static string Pretty(string json)
        {
            var sb = new StringBuilder();
            int indent = 0;
            bool inString = false;
            for (int i = 0; i < json.Length; i++)
            {
                char c = json[i];
                if (c == '"' && (i == 0 || json[i - 1] != '\\')) inString = !inString;
                if (inString) { sb.Append(c); continue; }
                switch (c)
                {
                    case '{':
                    case '[':
                        sb.Append(c).Append('\n').Append(' ', ++indent * 2);
                        break;
                    case '}':
                    case ']':
                        sb.Append('\n').Append(' ', --indent * 2).Append(c);
                        break;
                    case ',':
                        sb.Append(c).Append('\n').Append(' ', indent * 2);
                        break;
                    case ':':
                        sb.Append(": ");
                        break;
                    default:
                        sb.Append(c);
                        break;
                }
            }
            return sb.ToString() + "\n";
        }
    }
}
