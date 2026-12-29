using System;
using System.Collections.Generic;
using System.Text;

namespace VirtualComputer.Setup
{
    /// <summary>
    /// Параметры командной строки установщика:
    ///   /quiet                     без окон (массовая установка)
    ///   /passive                   только окно хода установки (используется при повторном запуске с правами)
    ///   /mode=own|existing         свой Python (по умолчанию) или существующий
    ///   /python=путь\python.exe    какой существующий Python использовать
    ///   /dir=путь                  папка программы
    ///   /user=путь                 папка работ пользователя (по умолчанию «Документы\Virtual Computer»)
    ///   /allusers                  для всех пользователей (нужны права администратора)
    ///   /desktop=0|1               дополнительный значок на рабочем столе (по умолчанию 0)
    ///   /vscode=0|1                разрешить команду launcher.exe code (по умолчанию 1)
    ///   /mirror=адрес|папка        зеркало артефактов (lite)
    ///   /fallback=full             lite: при неудаче скачать и запустить полный установщик
    ///   /log=файл                  журнал
    ///   /startmenu=папка           (для проверки) куда класть ярлыки меню «Пуск»
    ///   /noarp                     (для проверки) не регистрировать в «Программах и компонентах»
    /// </summary>
    internal sealed class Options
    {
        public bool Quiet;
        public bool Passive;
        public string Action = "install"; // install | repair | modify | uninstall
        public string Mode;              // null — выбрать в мастере (в тихом режиме — own)
        public string Python;
        public string Dir;
        public string UserDir;
        public bool AllUsers;
        public bool Desktop;
        public bool VsCode = true;
        public string Mirror;
        public bool FallbackFull;
        public string LogFile;
        public string StartMenu;
        public string ArpKeyName = InstallRecord.DefaultArpKeyName;
        public bool NoArp;
        public readonly List<string> Errors = new List<string>();

        public static Options Parse(string[] args)
        {
            var o = new Options();
            foreach (string raw in args)
            {
                string a = raw.Trim();
                if (a.Length == 0) continue;
                if (a[0] == '-') a = "/" + a.TrimStart('-');
                string key = a, value = null;
                int eq = a.IndexOf('=');
                if (eq > 0) { key = a.Substring(0, eq); value = a.Substring(eq + 1).Trim('"'); }
                switch (key.ToLowerInvariant())
                {
                    case "/quiet": case "/q": case "/s": o.Quiet = true; break;
                    case "/passive": o.Passive = true; break;
                    case "/action":
                        string act = (value ?? "").ToLowerInvariant();
                        if (act == "install" || act == "repair" || act == "modify" || act == "uninstall") o.Action = act;
                        else o.Errors.Add("/action: нужно install, repair, modify или uninstall");
                        break;
                    case "/mode":
                        if (value == "own" || value == "existing") o.Mode = value;
                        else o.Errors.Add("/mode: нужно own или existing");
                        break;
                    case "/python": o.Python = value; break;
                    case "/dir":
                        if (string.IsNullOrWhiteSpace(value)) o.Errors.Add("/dir: укажите папку программы");
                        else o.Dir = value;
                        break;
                    case "/user": o.UserDir = value; break;
                    case "/allusers": o.AllUsers = true; break;
                    case "/desktop": o.Desktop = value != "0"; break;
                    case "/vscode": o.VsCode = value != "0"; break;
                    case "/mirror": o.Mirror = value; break;
                    case "/fallback": o.FallbackFull = value == "full"; break;
                    case "/log": o.LogFile = value; break;
                    case "/startmenu": o.StartMenu = value; break;
                    case "/arpkey":
                        if (Uninstaller.IsValidArpKeyName(value)) o.ArpKeyName = value;
                        else o.Errors.Add("/arpkey: недопустимое имя ключа реестра");
                        break;
                    case "/noarp": o.NoArp = true; break;
                    case "/?": case "/help": o.Errors.Add("help"); break;
                    default: o.Errors.Add("Неизвестный параметр: " + raw); break;
                }
            }
            return o;
        }

        /// <summary>Те же выбранные параметры — для повторного запуска (с правами, полным установщиком).</summary>
        public string ToArgs(bool quiet, bool passive)
        {
            var sb = new List<string>();
            if (quiet) sb.Add("/quiet");
            else if (passive) sb.Add("/passive");
            if (!string.IsNullOrEmpty(Action) && Action != "install") sb.Add("/action=" + Action);
            if (Mode != null) sb.Add("/mode=" + Mode);
            if (!string.IsNullOrEmpty(Python)) sb.Add("/python=" + Python);
            if (!string.IsNullOrEmpty(Dir)) sb.Add("/dir=" + Dir);
            if (!string.IsNullOrEmpty(UserDir)) sb.Add("/user=" + UserDir);
            if (AllUsers) sb.Add("/allusers");
            sb.Add("/desktop=" + (Desktop ? "1" : "0"));
            sb.Add("/vscode=" + (VsCode ? "1" : "0"));
            if (!string.IsNullOrEmpty(LogFile)) sb.Add("/log=" + LogFile);
            if (!string.IsNullOrEmpty(StartMenu)) sb.Add("/startmenu=" + StartMenu);
            if (!string.Equals(ArpKeyName, InstallRecord.DefaultArpKeyName, StringComparison.Ordinal)) sb.Add("/arpkey=" + ArpKeyName);
            if (NoArp) sb.Add("/noarp");
            return Proc.Join(sb);
        }

        public const string Help =
            "VirtualComputerSetup.exe [/quiet | /passive] [/action=install|repair|modify|uninstall]\n" +
            "    [/mode=own|existing] [/python=путь] [/dir=папка] [/user=папка]\n" +
            "    [/allusers] [/desktop=0|1] [/vscode=0|1] [/mirror=адрес|папка] [/fallback=full] [/log=файл]\n\n" +
            "Коды возврата: 0 — готово, 1 — ошибка, 2 — неверные параметры, 3 — не удалось скачать,\n" +
            "4 — нет подходящего Python, 5 — отменено, 6 — нужны права администратора.";
    }

    internal static class ExitCodes
    {
        public const int Ok = 0, Error = 1, BadArgs = 2, DownloadFailed = 3, NoPython = 4, Cancelled = 5, NeedAdmin = 6;
    }

    /// <summary>Журнал установки: файл + обработчик для окна.</summary>
    internal sealed class Log
    {
        readonly object sync = new object();
        public string Path { get; private set; }
        public event Action<string> Line;

        public Log(string path)
        {
            Path = path;
            try
            {
                System.IO.Directory.CreateDirectory(System.IO.Path.GetDirectoryName(path));
                System.IO.File.WriteAllText(path, "", new UTF8Encoding(false));
            }
            catch (Exception) { Path = null; }
        }

        public void Write(string text)
        {
            string line = DateTime.Now.ToString("HH:mm:ss") + "  " + text;
            lock (sync)
            {
                if (Path != null)
                {
                    try { System.IO.File.AppendAllText(Path, line + "\r\n", Encoding.UTF8); }
                    catch (Exception) { }
                }
            }
            var h = Line;
            if (h != null) h(text);
        }

        public void CopyTo(string path)
        {
            try { if (Path != null) System.IO.File.Copy(Path, path, true); } catch (Exception) { }
        }
    }
}
