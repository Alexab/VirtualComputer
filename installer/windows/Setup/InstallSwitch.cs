using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Web.Script.Serialization;
using Microsoft.Win32;

namespace VirtualComputer.Setup
{
    /// <summary>
    /// Журнал упреждающего резервного копирования (write-ahead journal) для переключения
    /// видимых файлов установки, ярлыков и записи реестра ARP с откатом при сбое.
    /// </summary>
    internal sealed class InstallSwitch
    {
        readonly string directory;
        readonly string journal;
        readonly JavaScriptSerializer serializer = new JavaScriptSerializer();
        readonly List<Dictionary<string, object>> files = new List<Dictionary<string, object>>();
        // Перемещение внутри одного тома сохраняет прежний Python без копирования.
        // Имена заданы установщиком. Ни путь из журнала, ни пользовательские работы
        // не должны попадать в рекурсивную очистку.
        static readonly string[] Trees = { "python", "env", "docs", "content", ".setup" };
        readonly Dictionary<string, bool> trees = new Dictionary<string, bool>();
        Dictionary<string, object> registry;
        bool committed;

        public InstallSwitch(string programDir)
        {
            directory = Path.Combine(programDir, ".install-switch");
            journal = Path.Combine(directory, "journal.json");
            if (Directory.Exists(directory))
                Recover(programDir);
            Directory.CreateDirectory(directory);
            Save();
        }

        void Save()
        {
            var value = new Dictionary<string, object>
            {
                { "product", "VirtualComputer" },
                { "files", files },
                { "trees", trees },
                { "registry", registry },
                { "committed", committed },
            };
            string temp = journal + ".tmp";
            using (var stream = new FileStream(temp, FileMode.Create, FileAccess.Write, FileShare.None))
            {
                byte[] bytes = Encoding.UTF8.GetBytes(serializer.Serialize(value));
                stream.Write(bytes, 0, bytes.Length);
                stream.Flush(true);
            }
            if (File.Exists(journal)) File.Replace(temp, journal, null);
            else File.Move(temp, journal);
        }

        public void PrepareProgram()
        {
            string programDir = Path.GetDirectoryName(directory);
            foreach (string name in Trees)
            {
                string path = Path.Combine(programDir, name);
                bool existed = Directory.Exists(path);
                if (existed && (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("Папка программы является ссылкой: " + path);
                trees.Add(name, existed);
                Save();
                if (existed) Directory.Move(path, Path.Combine(directory, name));
            }
        }

        public void TrackFile(string target)
        {
            target = Path.GetFullPath(target);
            if (files.Any(item => string.Equals((string)item["target"], target, StringComparison.OrdinalIgnoreCase))) return;
            if (File.Exists(target) && (File.GetAttributes(target) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("Отказ сохранять резервную копию ссылки: " + target);
            bool existed = File.Exists(target);
            string backup = files.Count.ToString("D4") + ".bak";
            if (existed) File.Copy(target, Path.Combine(directory, backup), false);
            files.Add(new Dictionary<string, object> { { "target", target }, { "backup", backup }, { "existed", existed } });
            Save();
        }

        public void TrackRegistry(InstallRecord record)
        {
            RegistryKey root = record.AllUsers ? Registry.LocalMachine : Registry.CurrentUser;
            string path = Uninstaller.ArpPathFor(record.ArpKeyName);
            var values = new List<Dictionary<string, object>>();
            bool existed;
            using (var key = root.OpenSubKey(path))
            {
                existed = key != null;
                if (key != null)
                {
                    foreach (string name in key.GetValueNames())
                    {
                        values.Add(new Dictionary<string, object>
                        {
                            { "name", name },
                            { "kind", (int)key.GetValueKind(name) },
                            { "value", key.GetValue(name, null, RegistryValueOptions.DoNotExpandEnvironmentNames) },
                        });
                    }
                }
            }
            registry = new Dictionary<string, object>
            {
                { "all_users", record.AllUsers },
                { "path", path },
                { "existed", existed },
                { "values", values },
            };
            Save();
        }

        public void Commit()
        {
            committed = true;
            Save();
            try { CleanupDirectory(directory, trees.Keys); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        public void Rollback()
        {
            Recover(Path.GetDirectoryName(directory));
        }

        public static void Recover(string programDir)
        {
            if (string.IsNullOrWhiteSpace(programDir)) return;
            string directory = Path.Combine(programDir, ".install-switch");
            string journal = Path.Combine(directory, "journal.json");
            if (!Directory.Exists(directory)) return;
            if ((File.GetAttributes(directory) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("Каталог резервной копии является ссылкой: " + directory);
            if (!File.Exists(journal))
            {
                CleanupDirectory(directory, null);
                return;
            }
            var serializer = new JavaScriptSerializer();
            var value = serializer.Deserialize<Dictionary<string, object>>(File.ReadAllText(journal, Encoding.UTF8));
            if (Json.Str(value, "product") != "VirtualComputer")
                throw new IOException("Неизвестный журнал переключения установки.");
            var savedTrees = Json.Obj(value, "trees");
            if (!Convert.ToBoolean(value["committed"]))
            {
                foreach (string name in Trees)
                {
                    if (savedTrees == null || !savedTrees.ContainsKey(name)) continue;
                    string path = Path.Combine(programDir, name);
                    string backup = Path.Combine(directory, name);
                    bool existed = Convert.ToBoolean(savedTrees[name]);
                    // Сбой до Directory.Move или повторное восстановление. Старая
                    // папка на месте, поэтому удалять её нельзя.
                    if (existed && !Directory.Exists(backup)) continue;
                    RemoveTree(path);
                    if (existed) Directory.Move(backup, path);
                }
                var trackedFiles = ((System.Collections.IEnumerable)value["files"]).Cast<Dictionary<string, object>>().Reverse();
                foreach (var item in trackedFiles)
                {
                    string target = (string)item["target"];
                    string name = Path.GetFileName(target);
                    bool isShortcut = name.StartsWith("Virtual Computer", StringComparison.OrdinalIgnoreCase)
                                   && name.EndsWith(".lnk", StringComparison.OrdinalIgnoreCase);
                    bool isMetadata = Engine.SameDirectory(Path.GetDirectoryName(target), programDir)
                                   && new[] { InstallRecord.FileName, "launcher.exe", "uninstall.exe", "vcomputer.ico", "THIRD_PARTY_NOTICES.md" }
                                       .Contains(name, StringComparer.OrdinalIgnoreCase);
                    if (!isShortcut && !isMetadata) continue;
                    if (Convert.ToBoolean(item["existed"]))
                    {
                        Directory.CreateDirectory(Path.GetDirectoryName(target));
                        string backup = Path.Combine(directory, Path.GetFileName((string)item["backup"]));
                        if (File.Exists(backup))
                        {
                            string temp = target + ".restore-" + Guid.NewGuid().ToString("N");
                            File.Copy(backup, temp);
                            if (File.Exists(target)) File.Replace(temp, target, null);
                            else File.Move(temp, target);
                        }
                    }
                    else if (File.Exists(target))
                    {
                        File.Delete(target);
                    }
                }
                var reg = value["registry"] as Dictionary<string, object>;
                if (reg != null)
                {
                    RegistryKey root = Convert.ToBoolean(reg["all_users"]) ? Registry.LocalMachine : Registry.CurrentUser;
                    string path = (string)reg["path"];
                    if (path != null && path.StartsWith(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\VirtualComputer", StringComparison.OrdinalIgnoreCase))
                    {
                        root.DeleteSubKeyTree(path, false);
                        if (Convert.ToBoolean(reg["existed"]))
                        {
                            using (var key = root.CreateSubKey(path))
                            {
                                foreach (Dictionary<string, object> entry in (System.Collections.IEnumerable)reg["values"])
                                {
                                    var kind = (RegistryValueKind)Convert.ToInt32(entry["kind"]);
                                    object data = entry["value"];
                                    if (kind == RegistryValueKind.MultiString) data = ((System.Collections.IEnumerable)data).Cast<object>().Select(Convert.ToString).ToArray();
                                    if (kind == RegistryValueKind.Binary) data = ((System.Collections.IEnumerable)data).Cast<object>().Select(Convert.ToByte).ToArray();
                                    if (kind == RegistryValueKind.DWord) data = Convert.ToInt32(data);
                                    if (kind == RegistryValueKind.QWord) data = Convert.ToInt64(data);
                                    key.SetValue((string)entry["name"], data, kind);
                                }
                            }
                        }
                    }
                }
            }
            CleanupDirectory(directory, savedTrees?.Keys);
        }

        static void RemoveTree(string path)
        {
            if (!Directory.Exists(path)) return;
            if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0 ||
                !Uninstaller.DeleteDir(path, null))
                throw new IOException("Не удалось очистить папку программы: " + path);
        }

        static void CleanupDirectory(string directory, IEnumerable<string> savedTrees)
        {
            foreach (string name in Trees)
                if (savedTrees != null && savedTrees.Contains(name)) RemoveTree(Path.Combine(directory, name));
            foreach (string file in Directory.GetFiles(directory))
            {
                if ((File.GetAttributes(file) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("Ссылка в резервной копии: " + file);
                if (Path.GetExtension(file) == ".bak"
                    || file == Path.Combine(directory, "journal.json")
                    || file == Path.Combine(directory, "journal.json.tmp"))
                    File.Delete(file);
            }
            Directory.Delete(directory);
        }
    }
}
