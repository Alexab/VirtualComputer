using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace VirtualComputer.Setup
{
    /// <summary>
    /// Мастер установки: приветствие → анализ системы → выбор Python → папки и ярлыки → установка → готово.
    /// В режиме /passive (повторный запуск с правами администратора) сразу идёт установка.
    /// </summary>
    internal sealed class WizardForm : Form
    {
        readonly Session s;
        readonly Label header, subHeader;
        readonly Panel body;
        readonly Button back, next, cancel;
        int page;
        public int ExitCode = ExitCodes.Cancelled;
        CancellationTokenSource cts;
        bool busy;

        // страница выбора
        RadioButton rbOwn, rbExisting;
        ComboBox cbPython;
        // страница папок
        TextBox tbDir, tbUser;
        CheckBox chkAllUsers, chkDesktop, chkVsCode, chkLaunch;
        // установка
        ProgressBar bar;
        Label stage;
        TextBox logBox;
        InstallPlan plan;

        static readonly Font BaseFont = new Font("Segoe UI", 9f);

        public WizardForm(Session session)
        {
            s = session;
            Text = Program.Title + " " + BuildVersion.Text + (s.IsLite ? " (lite)" : "");
            Font = BaseFont;
            AutoScaleMode = AutoScaleMode.Dpi;
            AutoScaleDimensions = new SizeF(96f, 96f);
            ClientSize = new Size(680, 500);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            using (var ico = Assembly.GetExecutingAssembly().GetManifestResourceStream("app.ico"))
                if (ico != null) Icon = new Icon(ico);

            var top = new Panel { Dock = DockStyle.Top, Height = 64, BackColor = Color.White };
            header = new Label { Left = 16, Top = 10, Width = 640, Height = 26, Font = new Font("Segoe UI", 13f, FontStyle.Bold) };
            subHeader = new Label { Left = 18, Top = 38, Width = 640, Height = 20, ForeColor = Color.DimGray };
            top.Controls.Add(header);
            top.Controls.Add(subHeader);
            var line = new Label { Dock = DockStyle.Top, Height = 1, BackColor = Color.Silver };

            var bottom = new Panel { Dock = DockStyle.Bottom, Height = 52 };
            var line2 = new Label { Dock = DockStyle.Top, Height = 1, BackColor = Color.Silver };
            back = new Button { Text = "< Назад", Width = 96, Height = 28, Top = 13, Left = 360 };
            next = new Button { Text = "Далее >", Width = 110, Height = 28, Top = 13, Left = 460 };
            cancel = new Button { Text = "Отмена", Width = 96, Height = 28, Top = 13, Left = 576 };
            bottom.Controls.AddRange(new Control[] { line2, back, next, cancel });
            back.Click += (o, e) => Show(page - 1);
            next.Click += (o, e) => Next();
            cancel.Click += (o, e) => Close();
            AcceptButton = next;

            body = new Panel { Dock = DockStyle.Fill, Padding = new Padding(18, 12, 18, 8) };
            Controls.Add(body);
            Controls.Add(bottom);
            Controls.Add(line);
            Controls.Add(top);
            FormClosing += OnClosing;
            Shown += (o, e) => Show(s.Options.Passive ? 4 : 0);
        }

        void OnClosing(object sender, FormClosingEventArgs e)
        {
            if (busy)
            {
                if (MessageBox.Show(this, "Прервать установку? Уже сделанное будет отменено.", Text,
                        MessageBoxButtons.YesNo, MessageBoxIcon.Warning) != DialogResult.Yes)
                { e.Cancel = true; return; }
                if (cts != null) cts.Cancel();
                e.Cancel = true;
            }
        }

        void SetHeader(string h, string sub)
        {
            header.Text = h;
            subHeader.Text = sub;
        }

        Label Text_(string text, int top, int height = 0)
        {
            var l = new Label { Text = text, Left = 0, Top = top, Width = body.ClientSize.Width - 36, AutoSize = height == 0 };
            if (height == 0) l.MaximumSize = new Size(body.ClientSize.Width - 36, 0);
            else l.Height = height;
            body.Controls.Add(l);
            return l;
        }

        void Show(int p)
        {
            page = p;
            body.Controls.Clear();
            back.Enabled = p > 0 && p < 4;
            next.Enabled = true;
            next.Text = "Далее >";
            cancel.Enabled = true;
            switch (p)
            {
                case 0: PageWelcome(); break;
                case 1: PageAnalysis(); break;
                case 2: PageMode(); break;
                case 3: PageFolders(); break;
                case 4: PageInstall(); break;
                case 5: PageDone(); break;
            }
        }

        void Next()
        {
            switch (page)
            {
                case 0: Show(1); break;
                case 1: Show(2); break;
                case 2:
                    if (rbExisting.Checked && cbPython.SelectedItem == null) return;
                    Show(3);
                    break;
                case 3:
                    if (!BuildPlan()) return;
                    if (s.NeedsElevation(plan)) { Elevate(); return; }
                    Show(4);
                    break;
                case 5:
                    if (chkLaunch != null && chkLaunch.Checked && s.Installed != null)
                        TryStart(s.Installed.LauncherExe, "run");
                    Close();
                    break;
            }
        }

        // --- страницы ------------------------------------------------------------

        void PageWelcome()
        {
            SetHeader("Virtual Computer " + BuildVersion.Text, "Учебный виртуальный компьютер на Python");
            Text_("Установщик проверит систему, подберёт Python и поставит Virtual Computer: программу, примеры, "
                + "уроки, документацию и ярлыки в меню «Пуск».\n\n"
                + "По умолчанию ставится собственный Python " + s.Payload.PythonVersion + " — он ничего не меняет в системе "
                + "и не мешает другим установленным версиям. Можно выбрать и уже установленный Python 3.10 или новее.\n\n"
                + (s.IsLite
                    ? "Это lite-установщик: Python и pygame-ce (около 60 МБ) будут скачаны из интернета. Если скачать "
                      + "не получится, установщик предложит полный вариант, которому интернет не нужен."
                    : "Это полный установщик: всё нужное уже внутри, интернет не нужен.")
                + "\n\nПрава администратора не нужны (кроме установки для всех пользователей).", 4);
        }

        void PageAnalysis()
        {
            SetHeader("Анализ системы", "Ищем установленные Python и проверяем, подходят ли они");
            var box = new TextBox
            {
                Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical, Left = 0, Top = 0,
                Width = body.ClientSize.Width - 36, Height = body.ClientSize.Height - 20, BackColor = Color.White,
                Font = new Font("Consolas", 9f), Text = "Проверяю…",
            };
            body.Controls.Add(box);
            if (s.Report != null) { box.Text = s.Report.Describe(s.IsLite).Replace("\n", "\r\n"); return; }
            next.Enabled = back.Enabled = false;
            busy = true;
            Task.Run(() => s.Analyze()).ContinueWith(t =>
            {
                busy = false;
                back.Enabled = true;
                if (t.Exception != null)
                {
                    box.Text = "Ошибка анализа: " + t.Exception.InnerException.Message;
                    return;
                }
                box.Text = s.Report.Describe(s.IsLite).Replace("\n", "\r\n");
                next.Enabled = true;
                if (s.IsLite && s.Report.NetworkChecked && !s.Report.NetworkOk)
                    BeginInvoke((Action)(() => OfferFull("Нет доступа к серверам, с которых lite-установщик скачивает Python и pygame-ce.")));
            }, TaskScheduler.FromCurrentSynchronizationContext());
        }

        void PageMode()
        {
            SetHeader("Какой Python использовать", "Virtual Computer работает на Python 3.10 или новее");
            rbOwn = new RadioButton
            {
                Text = "Свой Python " + s.Payload.PythonVersion + " (рекомендуется)", Left = 0, Top = 4, Width = 600,
                Font = new Font(BaseFont, FontStyle.Bold), Checked = true,
            };
            body.Controls.Add(rbOwn);
            Text_("Отдельная копия Python внутри папки программы, с редактором IDLE. Систему не меняет, другие Python "
                + "не трогает, работает одинаково на любом компьютере.", 30).Left = 20;
            rbExisting = new RadioButton { Text = "Уже установленный Python", Left = 0, Top = 92, Width = 600, Font = new Font(BaseFont, FontStyle.Bold) };
            body.Controls.Add(rbExisting);
            Text_("Для Virtual Computer будет создано отдельное виртуальное окружение — установленные пакеты не изменятся.", 118).Left = 20;
            cbPython = new ComboBox { Left = 20, Top = 160, Width = 600, DropDownStyle = ComboBoxStyle.DropDownList };
            var suitable = s.Report.SuitablePythons.ToList();
            foreach (var p in suitable) cbPython.Items.Add(p);
            body.Controls.Add(cbPython);
            var info = Text_("", 192);
            info.Left = 20;
            info.ForeColor = Color.DimGray;
            if (suitable.Count == 0)
            {
                rbExisting.Enabled = cbPython.Enabled = false;
                int all = s.Report.Pythons.Count;
                info.Text = all == 0 ? "Python не найден." : "Найдено Python: " + all + ", но ни один не подходит (подробности — на предыдущей странице).";
            }
            else
            {
                cbPython.SelectedIndex = 0;
                Action showNotes = () =>
                {
                    var p = cbPython.SelectedItem as PythonInfo;
                    info.Text = p == null ? "" : string.Join("\n", p.Notes);
                };
                cbPython.SelectedIndexChanged += (o, e) => { showNotes(); rbExisting.Checked = true; };
                showNotes();
            }
            if (s.Options.Mode == "existing" && suitable.Count > 0) rbExisting.Checked = true;
        }

        void PageFolders()
        {
            SetHeader("Папки и ярлыки", "Куда поставить программу и где хранить ваши программы");
            bool allUsers = s.Options.AllUsers;
            string defDir = s.Options.Dir ?? (s.Report.Existing != null ? s.Report.ExistingDir : InstallPlan.DefaultProgramDir(allUsers));
            Text_("Папка программы:", 4);
            tbDir = new TextBox { Left = 0, Top = 26, Width = 520, Text = defDir };
            var bDir = new Button { Text = "Обзор…", Left = 528, Top = 24, Width = 90, Height = 26 };
            bDir.Click += (o, e) => Browse(tbDir);
            Text_("Ваши программы, примеры и уроки (не удаляются при удалении Virtual Computer):", 62);
            tbUser = new TextBox { Left = 0, Top = 84, Width = 520, Text = s.Options.UserDir ?? InstallRecord.DefaultUserDir() };
            var bUser = new Button { Text = "Обзор…", Left = 528, Top = 82, Width = 90, Height = 26 };
            bUser.Click += (o, e) => Browse(tbUser);
            chkAllUsers = new CheckBox { Text = "Для всех пользователей компьютера (нужны права администратора)", Left = 0, Top = 126, Width = 620, Checked = allUsers };
            chkAllUsers.CheckedChanged += (o, e) =>
            {
                tbDir.Text = InstallPlan.DefaultProgramDir(chkAllUsers.Checked);
                tbUser.Enabled = bUser.Enabled = !chkAllUsers.Checked;
                if (chkAllUsers.Checked) tbUser.Text = "«Документы\\Virtual Computer» каждого пользователя";
                else tbUser.Text = InstallRecord.DefaultUserDir();
            };
            chkDesktop = new CheckBox { Text = "Значок на рабочем столе", Left = 0, Top = 154, Width = 620, Checked = s.Options.Desktop };
            chkVsCode = new CheckBox
            {
                Text = s.Report.VsCode != null ? "Ярлык «Открыть в VS Code» и настройки Python для VS Code" : "VS Code не найден",
                Left = 0, Top = 182, Width = 620, Checked = s.Report.VsCode != null && s.Options.VsCode, Enabled = s.Report.VsCode != null,
            };
            body.Controls.AddRange(new Control[] { tbDir, bDir, tbUser, bUser, chkAllUsers, chkDesktop, chkVsCode });
            if (allUsers) { tbUser.Enabled = bUser.Enabled = false; tbUser.Text = "«Документы\\Virtual Computer» каждого пользователя"; }
            Text_("В меню «Пуск» появится папка «Virtual Computer»: запуск, редактор IDLE, командная строка, примеры, "
                + "уроки, документация и удаление.", 222).ForeColor = Color.DimGray;
            if (s.Report.Existing != null)
                Text_("Установленная версия " + s.Report.Existing.Version + " будет заменена новой; ваши программы останутся.", 270).ForeColor = Color.DarkGreen;
            next.Text = "Установить";
        }

        void Browse(TextBox tb)
        {
            using (var d = new FolderBrowserDialog { SelectedPath = Directory.Exists(tb.Text) ? tb.Text : "" })
                if (d.ShowDialog(this) == DialogResult.OK) tb.Text = d.SelectedPath;
        }

        bool BuildPlan()
        {
            string dir = tbDir.Text.Trim();
            if (dir.Length == 0 || !Path.IsPathRooted(dir))
            {
                MessageBox.Show(this, "Укажите полный путь к папке программы.", Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return false;
            }
            bool sameAsExisting = s.Report.Existing != null && string.Equals(Path.GetFullPath(dir).TrimEnd('\\'),
                Path.GetFullPath(s.Report.ExistingDir).TrimEnd('\\'), StringComparison.OrdinalIgnoreCase);
            if (!sameAsExisting && Directory.Exists(dir) && Directory.EnumerateFileSystemEntries(dir).Any())
            {
                MessageBox.Show(this, "Папка " + dir + " не пуста. Выберите пустую или новую папку.", Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return false;
            }
            plan = new InstallPlan
            {
                OwnPython = rbOwn.Checked,
                Existing = rbExisting.Checked ? cbPython.SelectedItem as PythonInfo : null,
                ProgramDir = dir,
                AllUsers = chkAllUsers.Checked,
                UserDir = chkAllUsers.Checked ? null : NullIfDefault(tbUser.Text.Trim()),
                Desktop = chkDesktop.Checked,
                VsCode = chkVsCode.Checked ? s.Report.VsCode : null,
                StartMenuOverride = s.Options.StartMenu,
                RegisterArp = !s.Options.NoArp,
            };
            // те же решения — в параметры (для повторного запуска с правами или полного установщика)
            s.Options.Mode = plan.OwnPython ? "own" : "existing";
            s.Options.Python = plan.Existing != null ? plan.Existing.Exe : null;
            s.Options.Dir = plan.ProgramDir;
            s.Options.UserDir = plan.UserDir;
            s.Options.AllUsers = plan.AllUsers;
            s.Options.Desktop = plan.Desktop;
            s.Options.VsCode = plan.VsCode != null;
            return true;
        }

        static string NullIfDefault(string dir)
        {
            return string.Equals(dir, InstallRecord.DefaultUserDir(), StringComparison.OrdinalIgnoreCase) ? null : dir;
        }

        void Elevate()
        {
            try
            {
                var p = Process.Start(new ProcessStartInfo(Assembly.GetExecutingAssembly().Location, s.Options.ToArgs(false, true))
                { UseShellExecute = true, Verb = "runas" });
                ExitCode = ExitCodes.Ok;
                Close();
            }
            catch (System.ComponentModel.Win32Exception)
            {
                MessageBox.Show(this, "Без прав администратора можно поставить Virtual Computer только для себя.",
                                Text, MessageBoxButtons.OK, MessageBoxIcon.Information);
            }
        }

        void PageInstall()
        {
            SetHeader("Установка", "Это займёт одну-две минуты");
            back.Enabled = next.Enabled = false;
            stage = Text_("Подготовка…", 4, 20);
            bar = new ProgressBar { Left = 0, Top = 28, Width = body.ClientSize.Width - 36, Height = 20 };
            logBox = new TextBox
            {
                Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical, Left = 0, Top = 58,
                Width = body.ClientSize.Width - 36, Height = body.ClientSize.Height - 70, BackColor = Color.White, Font = new Font("Consolas", 8.5f),
            };
            body.Controls.Add(bar);
            body.Controls.Add(logBox);
            Action<string> onLine = line => { if (IsHandleCreated) BeginInvoke((Action)(() => logBox.AppendText(line + "\r\n"))); };
            s.Log.Line += onLine;
            busy = true;
            cts = new CancellationTokenSource();
            var token = cts.Token;
            Task.Run(() =>
            {
                if (s.Report == null) s.Analyze();
                if (plan == null)
                {
                    string err;
                    plan = s.PlanFromOptions(out err);
                    if (plan == null) throw new InvalidOperationException(err);
                }
                return s.Install(plan, (pct, text) => BeginInvoke((Action)(() => { bar.Value = Math.Min(100, pct); stage.Text = text; })), token);
            }, token).ContinueWith(t =>
            {
                busy = false;
                s.Log.Line -= onLine;
                if (t.IsCanceled || (t.Exception != null && t.Exception.InnerException is OperationCanceledException))
                {
                    ExitCode = ExitCodes.Cancelled;
                    Close();
                    return;
                }
                if (t.Exception != null)
                {
                    var e = t.Exception.InnerException;
                    if (e is DownloadFailedException) { OfferFull("Не удалось скачать нужные файлы:\n" + e.Message); return; }
                    ExitCode = ExitCodes.Error;
                    ShowError(e.Message);
                    return;
                }
                ExitCode = ExitCodes.Ok;
                Show(5);
            }, TaskScheduler.FromCurrentSynchronizationContext());
        }

        void ShowError(string message)
        {
            SetHeader("Установка не удалась", "Всё, что успело установиться, удалено");
            body.Controls.Clear();
            string logCopy = Path.Combine(Path.GetTempPath(), "VirtualComputerSetup.log");
            s.Log.CopyTo(logCopy);
            Text_(message + "\n\nПодробности в журнале:\n" + logCopy, 4);
            next.Text = "Закрыть";
            next.Enabled = true;
            page = 5;
            chkLaunch = null;
        }

        void PageDone()
        {
            SetHeader("Virtual Computer установлен", "Всё готово");
            string user = s.Installed != null ? s.Installed.ResolveUserDir() : "";
            Text_("Virtual Computer " + BuildVersion.Text + " установлен.\n\n"
                + "• В меню «Пуск» → «Virtual Computer»: запуск, редактор IDLE, примеры, уроки и документация.\n"
                + "• Ваши программы: " + user + "\n"
                + "• Первая программа — «Мой компьютер\\main.py»: откройте её в редакторе и меняйте.", 4);
            chkLaunch = new CheckBox { Text = "Запустить Virtual Computer", Left = 0, Top = 150, Width = 400, Checked = true };
            body.Controls.Add(chkLaunch);
            next.Text = "Готово";
            back.Enabled = false;
            cancel.Enabled = false;
        }

        static void TryStart(string exe, string args)
        {
            try { Process.Start(new ProcessStartInfo(exe, args) { UseShellExecute = false }); } catch (Exception) { }
        }

        // --- переход на полный установщик ---------------------------------------------

        void OfferFull(string reason)
        {
            using (var d = new FallbackDialog(s, reason))
            {
                var r = d.ShowDialog(this);
                if (r == DialogResult.OK && d.FullInstaller != null)
                {
                    s.RunFull(d.FullInstaller, quiet: false, wait: false);
                    ExitCode = ExitCodes.Ok;
                    busy = false;
                    Close();
                }
                else if (page == 4)
                {
                    ExitCode = ExitCodes.DownloadFailed;
                    ShowError(reason);
                }
            }
        }
    }
}
