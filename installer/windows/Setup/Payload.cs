using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;

namespace VirtualComputer.Setup
{
    /// <summary>Описание артефакта из manifest.json: файл, SHA-256, размер, адреса для скачивания.</summary>
    internal sealed class Artifact
    {
        public string Kind;          // python | wheel
        public string File;
        public string PythonTag;     // cp313 и т. п.
        public string Sha256;
        public long Size;
        public List<string> Urls = new List<string>();

        public static Artifact From(IDictionary<string, object> d)
        {
            return new Artifact
            {
                Kind = Json.Str(d, "kind"),
                File = Json.Str(d, "file"),
                PythonTag = Json.Str(d, "python"),
                Sha256 = Json.Str(d, "sha256").ToLowerInvariant(),
                Size = Json.Long(d, "size"),
                Urls = Json.Strings(d, "urls"),
            };
        }
    }

    /// <summary>Комплект, встроенный в установщик (payload-full.zip или payload-lite.zip) и его manifest.json.</summary>
    internal sealed class Payload : IDisposable
    {
        readonly ZipArchive zip;
        public readonly string Version;
        public readonly string PythonVersion;
        public readonly Artifact Python;
        public readonly Artifact VcRedist;
        public readonly List<Artifact> Wheels = new List<Artifact>();
        public readonly string VcomputerWheel;
        public readonly string FullInstallerFile, FullInstallerUrl, FullInstallerSha256, ReleasePage;

        public Payload()
        {
            Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip");
            if (s == null) throw new InvalidOperationException("В установщике нет комплекта (payload.zip).");
            zip = new ZipArchive(s, ZipArchiveMode.Read);
            var m = Json.Parse(ReadText("manifest.json"));
            Version = Json.Str(m, "version");
            var py = Json.Obj(m, "python");
            PythonVersion = Json.Str(py, "version");
            Python = Artifact.From(py);
            var vcObj = Json.Obj(m, "vcredist");
            if (vcObj != null && !string.IsNullOrEmpty(Json.Str(vcObj, "file")))
                VcRedist = Artifact.From(vcObj);
            foreach (var w in Json.List(m, "wheels")) Wheels.Add(Artifact.From(w));
            VcomputerWheel = Json.Str(Json.Obj(m, "vcomputer_wheel"), "file");
            var full = Json.Obj(m, "full_installer");
            FullInstallerFile = Json.Str(full, "file");
            FullInstallerUrl = Json.Str(full, "url");
            FullInstallerSha256 = Json.Str(full, "sha256").ToLowerInvariant();
            ReleasePage = Json.Str(m, "release_page");
        }

        /// <summary>Полный комплект несёт переносимый Python внутри; lite — нет.</summary>
        public bool IsFull { get { return Has("python/" + Python.File); } }

        public bool Has(string name) { return zip.GetEntry(name) != null; }

        public string ReadText(string name)
        {
            var e = zip.GetEntry(name);
            if (e == null) throw new FileNotFoundException("В комплекте нет " + name);
            using (var r = new StreamReader(e.Open(), Encoding.UTF8)) return r.ReadToEnd();
        }

        public void Extract(string name, string dest)
        {
            var e = zip.GetEntry(name);
            if (e == null) throw new FileNotFoundException("В комплекте нет " + name);
            Directory.CreateDirectory(System.IO.Path.GetDirectoryName(dest));
            using (var src = e.Open())
            using (var dst = File.Create(dest))
                src.CopyTo(dst, 1 << 20);
        }

        /// <summary>Распаковать все файлы с префиксом (например, «docs/») в папку.</summary>
        public int ExtractTree(string prefix, string destDir)
        {
            int n = 0;
            foreach (var e in zip.Entries)
            {
                if (!e.FullName.StartsWith(prefix, StringComparison.Ordinal) || e.FullName.EndsWith("/")) continue;
                string rel = e.FullName.Substring(prefix.Length).Replace('/', '\\');
                string dest = System.IO.Path.Combine(destDir, rel);
                Directory.CreateDirectory(System.IO.Path.GetDirectoryName(dest));
                using (var src = e.Open())
                using (var dst = File.Create(dest))
                    src.CopyTo(dst, 1 << 20);
                n++;
            }
            return n;
        }

        public Artifact WheelFor(string pythonTag)
        {
            foreach (var w in Wheels)
                if (w.File.StartsWith("pygame_ce", StringComparison.OrdinalIgnoreCase) && w.PythonTag == pythonTag)
                    return w;
            return null;
        }

        public Artifact Tomli()
        {
            foreach (var w in Wheels)
                if (w.File.StartsWith("tomli", StringComparison.OrdinalIgnoreCase)) return w;
            return null;
        }

        public Artifact Markdown()
        {
            foreach (var w in Wheels)
                if (w.File.StartsWith("markdown-", StringComparison.OrdinalIgnoreCase)) return w;
            return null;
        }

        public void Dispose() { zip.Dispose(); }
    }
}
