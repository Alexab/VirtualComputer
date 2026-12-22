using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Principal;
using System.Text;
using System.Text.RegularExpressions;
using Microsoft.Win32;

namespace VirtualComputer.Setup
{
    /// <summary>Найденный Python и результат его проверки (probe.py).</summary>
    internal sealed class PythonInfo
    {
        public string Exe;
        public string Source;            // откуда узнали: py, реестр, PATH
        public string Version = "";
        public string Tag = "";
        public string Implementation = "";
        public int Bits;
        public bool IsVenv, Conda, Store, HasVenv, HasEnsurepip, HasTk;
        public string Pip, Pygame, PygameCe;
        public bool Suitable;
        public bool OfflineWheel;        // колесо pygame-ce для него есть в комплекте/манифесте
        public readonly List<string> Problems = new List<string>();
        public readonly List<string> Notes = new List<string>();

        public string Title
        {
            get { return "Python " + Version + " (" + Bits + " бит) — " + Exe; }
        }

        public override string ToString() { return Title; }
    }

    /// <summary>Результат анализа системы.</summary>
    internal sealed class SystemReport
    {
        public string Windows = "";
        public bool Is64, IsAdmin;
        public bool HasVcRedist;
        public string VcRedistVersion = "";
        public LongPathStatus LongPaths;
        public long FreeBytes;
        public string FreeDrive = "";
        public readonly Dictionary<string, string> PythonEnv = new Dictionary<string, string>();
        public readonly List<PythonInfo> Pythons = new List<PythonInfo>();
        public InstallRecord Existing;
        public string ExistingDir;
        public string VsCode;
        public bool NetworkChecked;
        public readonly Dictionary<string, string> Network = new Dictionary<string, string>();   // хост -> null (ок) или причина
        public bool NetworkOk { get { return NetworkChecked && Network.Values.Any(v => v == null); } }

        public IEnumerable<PythonInfo> SuitablePythons { get { return Pythons.Where(p => p.Suitable); } }

        public string Describe(bool lite)
        {
            var sb = new StringBuilder();
            sb.AppendLine("Windows: " + Windows + (Is64 ? ", 64 бит" : ", 32 бит") + (IsAdmin ? ", права администратора" : ""));
            sb.AppendLine("VC++ x64 Runtime: " + (HasVcRedist ? ("установлен (" + VcRedistVersion + ")") : "не найден (потребуется установка)"));
            if (LongPaths != null) sb.AppendLine("Длинные пути Windows: " + LongPaths.Detail);
            if (FreeBytes > 0) sb.AppendLine("Свободно на " + FreeDrive + ": " + (FreeBytes / (1 << 30)) + " ГБ");
            if (Existing != null) sb.AppendLine("Найдена установка Virtual Computer " + Existing.Version + " в " + ExistingDir
                + " — она будет заменена только при выборе этой же папки");
            foreach (var kv in PythonEnv)
                sb.AppendLine("Внимание: задана переменная " + kv.Key + "=" + kv.Value
                              + " — на установленный Virtual Computer она не повлияет (ярлыки её убирают)");
            sb.AppendLine();
            if (Pythons.Count == 0) sb.AppendLine("Python не найден — будет установлен свой.");
            foreach (var p in Pythons)
            {
                sb.AppendLine((p.Suitable ? "✓ " : "✗ ") + p.Title + "  [" + p.Source + "]");
                foreach (var note in p.Notes) sb.AppendLine("     " + note);
                foreach (var prob in p.Problems) sb.AppendLine("     не подходит: " + prob);
            }
            sb.AppendLine();
            sb.AppendLine(VsCode != null ? "VS Code: " + VsCode : "VS Code: не найден");
            if (lite)
            {
                sb.AppendLine();
                if (!NetworkChecked) sb.AppendLine("Интернет: не проверялся");
                foreach (var kv in Network)
                    sb.AppendLine("Интернет: " + kv.Key + " — " + (kv.Value == null ? "доступен" : "недоступен (" + kv.Value + ")"));
            }
            return sb.ToString();
        }
    }

    /// <summary>Анализ системы перед установкой: Windows, Python, прежняя установка, VS Code, сеть.</summary>
    internal static class Analysis
    {
        public static SystemReport Run(Payload payload, string probePath, bool checkNetwork,
            string preferredInstallDir, string arpKeyName, Action<string> log)
        {
            var r = new SystemReport();
            r.Is64 = Environment.Is64BitOperatingSystem;
            r.IsAdmin = new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator);
            r.Windows = WindowsName();
            r.HasVcRedist = CheckVcRedist(out r.VcRedistVersion);
            r.LongPaths = LongPathPolicy.Probe();
            try
            {
                var drive = new DriveInfo(Path.GetPathRoot(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData)));
                r.FreeBytes = drive.AvailableFreeSpace;
                r.FreeDrive = drive.Name;
            }
            catch (Exception) { }
            foreach (string v in Proc.PythonVars)
            {
                string value = Environment.GetEnvironmentVariable(v);
                if (!string.IsNullOrEmpty(value) && v.StartsWith("PYTHON")) r.PythonEnv[v] = value;
            }
            log("Windows: " + r.Windows);

            FindExisting(r, preferredInstallDir, arpKeyName, log);
            foreach (var p in FindPythons(log))
            {
                Probe(p, probePath, log);
                Judge(p, payload);
                r.Pythons.Add(p);
            }
            r.VsCode = FindVsCode();
            if (checkNetwork) CheckNetwork(r, payload, log);
            return r;
        }

        public static bool CheckVcRedist(out string version)
        {
            version = "";
            var views = Environment.Is64BitOperatingSystem
                ? new[] { RegistryView.Registry64, RegistryView.Registry32 }
                : new[] { RegistryView.Default };
            string[] paths =
            {
                @"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64",
                @"SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x64",
            };
            foreach (var view in views)
            {
                foreach (string subPath in paths)
                {
                    try
                    {
                        using (var root = RegistryKey.OpenBaseKey(RegistryHive.LocalMachine, view))
                        using (var key = root.OpenSubKey(subPath))
                        {
                            if (key == null) continue;
                            int installed = Convert.ToInt32(key.GetValue("Installed", 0));
                            int major = Convert.ToInt32(key.GetValue("Major", 0));
                            int minor = Convert.ToInt32(key.GetValue("Minor", 0));
                            int bld = Convert.ToInt32(key.GetValue("Bld", 0));
                            if (installed == 1 && major >= 14 && (minor >= 30 || bld >= 31000))
                            {
                                string v = Convert.ToString(key.GetValue("Version"));
                                version = string.IsNullOrEmpty(v) ? (major + "." + minor + "." + bld) : v;
                                return true;
                            }
                        }
                    }
                    catch (Exception) { }
                }
            }
            return false;
        }

        static string WindowsName()
        {
            try
            {
                using (var k = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Windows NT\CurrentVersion"))
                {
                    string name = Convert.ToString(k.GetValue("ProductName"));
                    string build = Convert.ToString(k.GetValue("CurrentBuild"));
                    string disp = Convert.ToString(k.GetValue("DisplayVersion"));
                    int b;
                    if (int.TryParse(build, out b) && b >= 22000) name = name.Replace("Windows 10", "Windows 11");
                    return name + (disp.Length > 0 ? " " + disp : "") + " (сборка " + build + ")";
                }
            }
            catch (Exception)
            {
                return Environment.OSVersion.VersionString;
            }
        }

        static void FindExisting(SystemReport r, string preferredInstallDir, string arpKeyName, Action<string> log)
        {
            var keyNames = new List<string> { InstallRecord.DefaultArpKeyName };
            if (Uninstaller.IsValidArpKeyName(arpKeyName) &&
                !keyNames.Contains(arpKeyName, StringComparer.OrdinalIgnoreCase)) keyNames.Add(arpKeyName);
            var registered = new List<InstallRecord>();

            foreach (var hive in new[] { RegistryHive.CurrentUser, RegistryHive.LocalMachine })
            {
                var views = Environment.Is64BitOperatingSystem
                    ? new[] { RegistryView.Registry64, RegistryView.Registry32 }
                    : new[] { RegistryView.Default };
                foreach (var view in views)
                {
                    try
                    {
                        using (var root = RegistryKey.OpenBaseKey(hive, view))
                        foreach (string keyName in keyNames)
                        using (var k = root.OpenSubKey(Uninstaller.ArpPathFor(keyName)))
                        {
                            if (k == null) continue;
                            string dir = Convert.ToString(k.GetValue("InstallLocation"));
                            var rec = LoadExisting(dir);
                            if (rec != null && !registered.Any(x => Engine.SameDirectory(x.ProgramDir, rec.ProgramDir)))
                                registered.Add(rec);
                        }
                    }
                    catch (Exception) { }
                }
            }

            // Старые или повреждённые записи «Программы и компоненты» могли исчезнуть
            // (например, после сбоя удаления). В стандартных каталогах и указанной через
            // /dir папке проверяем целостный install.json этой установки.
            var candidates = new List<string>();
            if (!string.IsNullOrWhiteSpace(preferredInstallDir)) candidates.Add(preferredInstallDir);
            candidates.Add(InstallPlan.DefaultProgramDir(false));
            candidates.Add(InstallPlan.DefaultProgramDir(true));
            var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var orderedCandidates = new List<string>();
            foreach (string dir in candidates)
            {
                string full;
                try { full = Path.GetFullPath(dir); } catch (Exception) { continue; }
                if (seen.Add(full)) orderedCandidates.Add(full);
            }

            // Если задана папка /dir, в ней может находиться другая установка, чем та,
            // которая зарегистрирована для текущего пользователя. Сопоставляем записи
            // с выбранным каталогом до применения стандартного приоритета.
            // Если пользователь указал /dir, сначала проверяем именно эту папку:
            // запись реестра, затем маркер. Другая копия не должна блокировать её обновление.
            if (!string.IsNullOrWhiteSpace(preferredInstallDir) && orderedCandidates.Count > 0)
            {
                string preferred = orderedCandidates[0];
                var match = registered.FirstOrDefault(x => Engine.SameDirectory(x.ProgramDir, preferred));
                if (match != null) { SetExisting(r, match, log); return; }
                var rec = LoadExisting(preferred);
                if (rec != null) { SetExisting(r, rec, log); return; }
            }

            // Без явного /dir приоритет у зарегистрированной установки; это предотвращает
            // выбор устаревшей копии из стандартной папки.
            if (registered.Count > 0) { SetExisting(r, registered[0], log); return; }

            // Если запись реестра пропала, восстанавливаем обнаружение по штатному маркеру.
            foreach (string candidate in orderedCandidates)
            {
                var rec = LoadExisting(candidate);
                if (rec != null) { SetExisting(r, rec, log); return; }
            }
        }

        static InstallRecord LoadExisting(string dir)
        {
            if (string.IsNullOrWhiteSpace(dir)) return null;
            try
            {
                string fullDir = Path.GetFullPath(dir);
                var rec = InstallRecord.Load(fullDir);
                // install.json намеренно сохраняется при неудачном удалении, чтобы повторный
                // запуск мог убрать остатки даже если launcher.exe или python.exe уже удалены.
                return rec != null && !string.IsNullOrWhiteSpace(rec.Version) ? rec : null;
            }
            catch (Exception) { return null; }
        }

        static void SetExisting(SystemReport report, InstallRecord rec, Action<string> log)
        {
            report.Existing = rec;
            report.ExistingDir = rec.ProgramDir;
            if (log != null) log("Найдена установка Virtual Computer " + rec.Version + " в " + rec.ProgramDir);
        }

        // --- поиск Python ---------------------------------------------------

        static List<PythonInfo> FindPythons(Action<string> log)
        {
            var found = new Dictionary<string, PythonInfo>(StringComparer.OrdinalIgnoreCase);
            Action<string, string> add = (exe, source) =>
            {
                if (string.IsNullOrEmpty(exe)) return;
                try { exe = Path.GetFullPath(exe.Trim().Trim('"')); } catch (Exception) { return; }
                if (!File.Exists(exe) || IsStoreAlias(exe)) return;
                PythonInfo p;
                if (found.TryGetValue(exe, out p)) { if (!p.Source.Contains(source)) p.Source += ", " + source; return; }
                found[exe] = new PythonInfo { Exe = exe, Source = source };
            };

            // 1) лаунчер py
            int rc;
            string py = Proc.Capture("py", new[] { "--list-paths" }, 15000, out rc);
            if (py != null && rc == 0)
                foreach (string line in py.Split('\n'))
                {
                    var m = Regex.Match(line, @"(\S:\\.*?python[w]?\.exe)\s*$", RegexOptions.IgnoreCase);
                    if (m.Success) add(m.Groups[1].Value, "py");
                }

            // 2) реестр по PEP 514
            foreach (var hive in new[] { RegistryHive.CurrentUser, RegistryHive.LocalMachine })
                foreach (var view in new[] { RegistryView.Registry64, RegistryView.Registry32 })
                {
                    try
                    {
                        using (var baseKey = RegistryKey.OpenBaseKey(hive, view))
                        using (var pyKey = baseKey.OpenSubKey(@"Software\Python"))
                        {
                            if (pyKey == null) continue;
                            foreach (string company in pyKey.GetSubKeyNames())
                            {
                                if (company == "PyLauncher") continue;
                                using (var ck = pyKey.OpenSubKey(company))
                                    foreach (string tag in ck.GetSubKeyNames())
                                        using (var ip = ck.OpenSubKey(tag + @"\InstallPath"))
                                        {
                                            if (ip == null) continue;
                                            string exe = Convert.ToString(ip.GetValue("ExecutablePath"));
                                            if (string.IsNullOrEmpty(exe))
                                            {
                                                string dir = Convert.ToString(ip.GetValue(""));
                                                if (!string.IsNullOrEmpty(dir)) exe = Path.Combine(dir, "python.exe");
                                            }
                                            add(exe, "реестр");
                                        }
                            }
                        }
                    }
                    catch (Exception) { }
                }

            // 3) PATH
            foreach (string dir in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';'))
            {
                if (string.IsNullOrWhiteSpace(dir)) continue;
                try { add(Path.Combine(dir.Trim(), "python.exe"), "PATH"); } catch (Exception) { }
            }
            log("Найдено Python: " + found.Count);
            return found.Values.ToList();
        }

        /// <summary>Заглушка Microsoft Store (python.exe в WindowsApps нулевого размера).</summary>
        static bool IsStoreAlias(string exe)
        {
            if (exe.IndexOf(@"\Microsoft\WindowsApps\", StringComparison.OrdinalIgnoreCase) < 0) return false;
            try { return new FileInfo(exe).Length == 0; } catch (Exception) { return true; }
        }

        static void Probe(PythonInfo p, string probePath, Action<string> log)
        {
            int rc;
            string output = Proc.Capture(p.Exe, new[] { "-E", "-s", probePath }, 20000, out rc);
            if (output == null || rc != 0)
            {
                p.Problems.Add("не запускается или слишком старый (код " + rc + ")");
                return;
            }
            try
            {
                string json = output.Trim().Split('\n').Last();
                var d = Json.Parse(json);
                p.Version = Json.Str(d, "version");
                p.Tag = Json.Str(d, "tag");
                p.Implementation = Json.Str(d, "implementation");
                p.Bits = (int)Json.Long(d, "bits");
                p.IsVenv = Json.Bool(d, "is_venv");
                p.Conda = Json.Bool(d, "conda");
                p.Store = Json.Bool(d, "store");
                p.HasVenv = Json.Bool(d, "venv");
                p.HasEnsurepip = Json.Bool(d, "ensurepip");
                p.HasTk = Json.Bool(d, "tkinter");
                p.Pip = Json.Str(d, "pip");
                p.Pygame = Json.Str(d, "pygame");
                p.PygameCe = Json.Str(d, "pygame_ce");
                log("Проверен " + p.Title);
            }
            catch (Exception e)
            {
                p.Problems.Add("непонятный ответ проверки: " + e.Message);
            }
        }

        static void Judge(PythonInfo p, Payload payload)
        {
            if (p.Problems.Count > 0) return;
            Version v;
            if (!System.Version.TryParse(p.Version, out v) || v < new Version(3, 10)) p.Problems.Add("нужен Python 3.10 или новее");
            if (p.Implementation != "CPython") p.Problems.Add("нужен CPython, а это " + p.Implementation);
            if (p.Bits != 64) p.Problems.Add("нужен 64-битный Python");
            if (!p.HasVenv || !p.HasEnsurepip) p.Problems.Add("нет модуля venv/ensurepip");
            if (p.IsVenv) p.Problems.Add("это виртуальное окружение — выберите исходный Python");
            p.OfflineWheel = payload.WheelFor(p.Tag) != null;
            if (p.Problems.Count == 0 && !p.OfflineWheel)
                p.Notes.Add("для этой версии pygame-ce будет скачан из интернета");
            if (!p.HasTk) p.Notes.Add("нет tkinter — редактор IDLE работать не будет");
            if (p.Conda) p.Notes.Add("Anaconda: подходит, но рекомендуется свой Python");
            if (p.Store) p.Notes.Add("Python из Microsoft Store");
            if (!string.IsNullOrEmpty(p.Pygame)) p.Notes.Add("установлен классический pygame " + p.Pygame + " — не помешает (будет отдельное окружение)");
            p.Suitable = p.Problems.Count == 0;
        }

        static string FindVsCode()
        {
            var candidates = new List<string>
            {
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Programs\Microsoft VS Code\Code.exe"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), @"Microsoft VS Code\Code.exe"),
            };
            foreach (string dir in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';'))
            {
                if (string.IsNullOrWhiteSpace(dir)) continue;
                try
                {
                    if (File.Exists(Path.Combine(dir, "code.cmd")))
                        candidates.Add(Path.GetFullPath(Path.Combine(dir, @"..\Code.exe")));
                }
                catch (Exception) { }
            }
            return candidates.FirstOrDefault(File.Exists);
        }

        static void CheckNetwork(SystemReport r, Payload payload, Action<string> log)
        {
            r.NetworkChecked = true;
            var urls = new List<string>();
            urls.AddRange(payload.Python.Urls);
            var wheel = payload.WheelFor(payload.Python.PythonTag);
            if (wheel != null) urls.AddRange(wheel.Urls);
            foreach (string url in urls)
            {
                string host = new Uri(url).Host;
                if (r.Network.ContainsKey(host) && r.Network[host] == null) continue;
                string err;
                bool ok = Downloader.Reachable(url, 8000, out err);
                r.Network[host] = ok ? null : err;
                log("Сеть: " + host + (ok ? " доступен" : " недоступен: " + err));
            }
        }
    }
}
