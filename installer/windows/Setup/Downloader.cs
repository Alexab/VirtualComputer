using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Security.Cryptography;
using System.Threading;

namespace VirtualComputer.Setup
{
    /// <summary>Не удалось получить файл ни из одного источника.</summary>
    internal sealed class DownloadFailedException : Exception
    {
        public DownloadFailedException(string message) : base(message) { }
    }

    /// <summary>
    /// Скачивание с проверкой SHA-256: системный прокси Windows, повторные попытки,
    /// докачка с места обрыва (файл .part), кэш в %LOCALAPPDATA%\Virtual Computer\cache.
    /// </summary>
    internal static class Downloader
    {
        public static readonly string CacheDir = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Virtual Computer", "cache");

        static Downloader()
        {
            // TLS 1.2 (и 1.3, где есть) — PyPI и GitHub другого не принимают
            ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12 | (SecurityProtocolType)12288;
            WebRequest.DefaultWebProxy.Credentials = CredentialCache.DefaultCredentials;
        }

        public static string Sha256(string path)
        {
            using (var sha = SHA256.Create())
            using (var f = File.OpenRead(path))
                return BitConverter.ToString(sha.ComputeHash(f)).Replace("-", "").ToLowerInvariant();
        }

        /// <summary>Проверить, отвечает ли адрес (короткий запрос HEAD).</summary>
        public static bool Reachable(string url, int timeoutMs, out string error)
        {
            error = null;
            try
            {
                var req = (HttpWebRequest)WebRequest.Create(url);
                req.Method = "HEAD";
                req.Timeout = timeoutMs;
                req.AllowAutoRedirect = true;
                req.UserAgent = "VirtualComputerSetup";
                using (var resp = (HttpWebResponse)req.GetResponse())
                    return (int)resp.StatusCode < 400;
            }
            catch (WebException e)
            {
                var r = e.Response as HttpWebResponse;
                error = r != null ? ((int)r.StatusCode + " " + r.StatusDescription) : e.Message;
                return false;
            }
            catch (Exception e)
            {
                error = e.Message;
                return false;
            }
        }

        /// <summary>
        /// Скачать файл по одному из адресов в dest и проверить SHA-256.
        /// progress(получено, всего). Бросает DownloadFailedException со списком причин.
        /// </summary>
        public static void Fetch(IList<string> urls, string sha256, long size, string dest,
                                 Action<string> log, Action<long, long> progress, CancellationToken cancel)
        {
            var reasons = new List<string>();
            foreach (string url in urls)
            {
                for (int attempt = 1; attempt <= 3; attempt++)
                {
                    cancel.ThrowIfCancellationRequested();
                    try
                    {
                        if (log != null) log("Скачиваю " + url + (attempt > 1 ? " (попытка " + attempt + ")" : ""));
                        DownloadTo(url, dest + ".part", size, progress, cancel);
                        string got = Sha256(dest + ".part");
                        if (sha256 != null && got != sha256)
                        {
                            File.Delete(dest + ".part");
                            reasons.Add(url + ": контрольная сумма не совпала (файл повреждён или подменён)");
                            break;          // повтор с того же адреса не поможет
                        }
                        if (File.Exists(dest)) File.Delete(dest);
                        File.Move(dest + ".part", dest);
                        return;
                    }
                    catch (OperationCanceledException) { throw; }
                    catch (Exception e)
                    {
                        string why = e is WebException ? Describe((WebException)e) : e.Message;
                        if (log != null) log("  не удалось: " + why);
                        if (attempt == 3) reasons.Add(url + ": " + why);
                        else Thread.Sleep(1500 * attempt);
                    }
                }
            }
            throw new DownloadFailedException(string.Join("\n", reasons));
        }

        static string Describe(WebException e)
        {
            var r = e.Response as HttpWebResponse;
            if (r != null) return "сервер ответил " + (int)r.StatusCode + " " + r.StatusDescription;
            switch (e.Status)
            {
                case WebExceptionStatus.NameResolutionFailure: return "адрес не найден (нет интернета или DNS)";
                case WebExceptionStatus.ProxyNameResolutionFailure: return "прокси не найден";
                case WebExceptionStatus.Timeout: return "сервер не ответил вовремя";
                case WebExceptionStatus.ConnectFailure: return "нет соединения с сервером";
                case WebExceptionStatus.TrustFailure:
                case WebExceptionStatus.SecureChannelFailure: return "не удалось установить защищённое соединение";
                default: return e.Message;
            }
        }

        static void DownloadTo(string url, string part, long size, Action<long, long> progress, CancellationToken cancel)
        {
            long have = File.Exists(part) ? new FileInfo(part).Length : 0;
            if (size > 0 && have >= size) { File.Delete(part); have = 0; }
            var req = (HttpWebRequest)WebRequest.Create(url);
            req.Timeout = 30000;
            req.ReadWriteTimeout = 60000;
            req.UserAgent = "VirtualComputerSetup";
            req.AllowAutoRedirect = true;
            if (have > 0) req.AddRange(have);
            using (var resp = (HttpWebResponse)req.GetResponse())
            {
                bool resumed = have > 0 && resp.StatusCode == HttpStatusCode.PartialContent;
                if (!resumed) have = 0;
                long total = size > 0 ? size : (resp.ContentLength > 0 ? resp.ContentLength + have : -1);
                using (var src = resp.GetResponseStream())
                using (var dst = new FileStream(part, resumed ? FileMode.Append : FileMode.Create))
                {
                    var buf = new byte[1 << 16];
                    int n;
                    while ((n = src.Read(buf, 0, buf.Length)) > 0)
                    {
                        cancel.ThrowIfCancellationRequested();
                        dst.Write(buf, 0, n);
                        have += n;
                        if (progress != null) progress(have, total);
                    }
                }
            }
        }
    }

    /// <summary>
    /// Откуда установка берёт тяжёлые файлы: встроенный комплект → кэш → зеркало (/mirror) → интернет.
    /// Остальной код не знает, откуда пришёл файл.
    /// </summary>
    internal sealed class ArtifactSource
    {
        readonly Payload payload;
        readonly string mirror;
        readonly Action<string> log;

        public ArtifactSource(Payload payload, string mirror, Action<string> log)
        {
            this.payload = payload;
            this.mirror = mirror;
            this.log = log;
        }

        /// <summary>Положить артефакт в папку destDir (имя файла сохраняется) и вернуть путь.</summary>
        public string Get(Artifact a, string destDir, Action<long, long> progress, CancellationToken cancel)
        {
            Directory.CreateDirectory(destDir);
            string dest = Path.Combine(destDir, a.File);
            string inner = (a.Kind == "python" ? "python/" : "wheels/") + a.File;
            if (payload.Has(inner))
            {
                log("Из комплекта: " + a.File);
                payload.Extract(inner, dest);
                return Verified(dest, a);
            }
            string cached = Path.Combine(Downloader.CacheDir, a.File);
            if (File.Exists(cached) && Downloader.Sha256(cached) == a.Sha256)
            {
                log("Из кэша: " + a.File);
                File.Copy(cached, dest, true);
                return dest;
            }
            if (!string.IsNullOrEmpty(mirror) && !mirror.StartsWith("http", StringComparison.OrdinalIgnoreCase))
            {
                foreach (string name in new[] { a.File, MirrorName(a) })
                {
                    string local = Path.Combine(mirror, name);
                    if (File.Exists(local))
                    {
                        log("Из папки зеркала: " + local);
                        File.Copy(local, dest, true);
                        return Verified(dest, a);
                    }
                }
            }
            var urls = new List<string>();
            if (!string.IsNullOrEmpty(mirror) && mirror.StartsWith("http", StringComparison.OrdinalIgnoreCase))
                urls.Add(mirror.TrimEnd('/') + "/" + MirrorName(a));
            urls.AddRange(a.Urls);
            Directory.CreateDirectory(Downloader.CacheDir);
            Downloader.Fetch(urls, a.Sha256, a.Size, cached, log, progress, cancel);
            File.Copy(cached, dest, true);
            return dest;
        }

        static string MirrorName(Artifact a)
        {
            // имя файла в релизе проекта — последняя часть запасного адреса
            string last = a.Urls.Count > 0 ? a.Urls[a.Urls.Count - 1] : a.File;
            return Uri.UnescapeDataString(last.Substring(last.LastIndexOf('/') + 1));
        }

        string Verified(string path, Artifact a)
        {
            string got = Downloader.Sha256(path);
            if (got != a.Sha256)
                throw new DownloadFailedException(a.File + ": контрольная сумма не совпала (" + got + ")");
            return path;
        }
    }
}
