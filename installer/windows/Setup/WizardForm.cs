using System;
using System.Collections.Generic;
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
    /// Мастер установки: о программе → проверка компьютера → выбор Python → папки и ярлыки → установка → готово.
    /// В режиме /passive (повторный запуск с правами администратора) сразу идёт установка.
    ///
    /// Все размеры задаются для 96 точек на дюйм и пересчитываются функцией D() под масштаб экрана
    /// (125 %, 150 % …): шрифты Windows увеличивает сама, а координаты и размеры — нет.
    /// </summary>
    internal sealed class WizardForm : Form
    {
        readonly Session s;
        readonly float scale;
        readonly Label header, subHeader;
        readonly Panel body;
        readonly Button back, next, cancel;
        int page;
        public int ExitCode = ExitCodes.Cancelled;
        CancellationTokenSource cts;
        bool busy;

        RadioButton rbOwn, rbExisting;
        ComboBox cbPython;
        TextBox tbDir, tbUser;
        CheckBox chkAllUsers, chkDesktop, chkLaunch;
        ProgressBar bar;
        Label stage;
        TextBox logBox;
        InstallPlan plan;

        static readonly Font BaseFont = new Font("Segoe UI", 9f);

        int D(int px) { return (int)Math.Round(px * scale); }

        /// <summary>Масштаб экрана (1,0 = 100 %, 1,5 = 150 %). DeviceDpi до создания окна всегда 96, поэтому берём у экрана.</summary>
        public static float ScreenScale()
        {
            using (var g = Graphics.FromHwnd(IntPtr.Zero)) return Math.Max(1f, g.DpiX / 96f);
        }
        int BodyWidth { get { return body.ClientSize.Width - body.Padding.Horizontal; } }
        int BodyHeight { get { return body.ClientSize.Height - body.Padding.Vertical; } }

        public WizardForm(Session session)
        {
            s = session;
            AutoScaleMode = AutoScaleMode.None;
            scale = ScreenScale();
            Text = Program.Title + " " + BuildVersion.Text + (s.IsLite ? " (lite)" : "");
            Font = BaseFont;
            ClientSize = new Size(D(680), D(500));
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            using (var ico = Assembly.GetExecutingAssembly().GetManifestResourceStream("app.ico"))
                if (ico != null) Icon = new Icon(ico);

            // шапка: высота строк — по настоящему размеру шрифта, а не по фиксированным пикселям
            var headerFont = new Font("Segoe UI", 13f, FontStyle.Bold);
            int headerH = TextRenderer.MeasureText("Ву", headerFont).Height;
            int subH = TextRenderer.MeasureText("Ву", BaseFont).Height;
            header = new Label { Left = D(16), Top = D(10), Width = D(648), Height = headerH, Font = headerFont, AutoEllipsis = true };
            subHeader = new Label { Left = D(18), Top = header.Bottom + D(2), Width = D(648), Height = subH, ForeColor = Color.DimGray, AutoEllipsis = true };
            var top = new Panel { Dock = DockStyle.Top, Height = subHeader.Bottom + D(10), BackColor = Color.White };
            top.Controls.Add(header);
            top.Controls.Add(subHeader);
            var line = new Label { Dock = DockStyle.Top, Height = 1, BackColor = Color.Silver };

            var bottom = new Panel { Dock = DockStyle.Bottom, Height = D(54) };
            var line2 = new Label { Dock = DockStyle.Top, Height = 1, BackColor = Color.Silver };
            back = new Button { Text = "< Назад", Width = D(100), Height = D(30), Top = D(12), Left = D(348) };
            next = new Button { Text = "Далее >", Width = D(116), Height = D(30), Top = D(12), Left = D(452) };
            cancel = new Button { Text = "Отмена", Width = D(100), Height = D(30), Top = D(12), Left = D(572) };
            bottom.Controls.AddRange(new Control[] { line2, back, next, cancel });
            back.Click += (o, e) => Show(page - 1);
            next.Click += (o, e) => Next();
            cancel.Click += (o, e) => Close();
            AcceptButton = next;

            body = new Panel { Dock = DockStyle.Fill, Padding = new Padding(D(20), D(14), D(20), D(8)) };
            Controls.Add(body);
            Controls.Add(bottom);
            Controls.Add(line);
            Controls.Add(top);
            FormClosing += OnClosing;
            Shown += (o, e) => Show(s.Options.Passive ? 4 : 0);
        }

        void OnClosing(object sender, FormClosingEventArgs e)
        {
            if (!busy) return;
            if (MessageBox.Show(this, "Прервать установку? Уже сделанное будет отменено.", Text,
                    MessageBoxButtons.YesNo, MessageBoxIcon.Warning) == DialogResult.Yes && cts != null)
                cts.Cancel();
            e.Cancel = true;
        }

        void SetHeader(string h, string sub)
        {
            header.Text = h;
            subHeader.Text = sub;
        }

        /// <summary>Абзац текста с переносом строк; top и left — в точках при 96 dpi.</summary>
        Label Para(string text, int top, int left = 0, Color? color = null)
        {
            var l = new Label { Left = body.Padding.Left + D(left), Top = body.Padding.Top + D(top), Width = BodyWidth - D(left) };
            if (color.HasValue) l.ForeColor = color.Value;
            body.Controls.Add(l);
            SetText(l, text);
            return l;
        }

        /// <summary>Текст абзаца и высота по нему (с переносом по ширине).</summary>
        static void SetText(Label l, string text)
        {
            l.Text = text;
            l.Height = TextRenderer.MeasureText(text.Length == 0 ? " " : text, l.Font, new Size(l.Width, int.MaxValue),
                TextFormatFlags.WordBreak).Height + 2;
        }

        /// <summary>Поставить элемент под предыдущим с отступом gap (в точках при 96 dpi).</summary>
        static T Below<T>(T c, Control prev, int gap, float scale) where T : Control
        {
            c.Top = prev.Bottom + (int)Math.Round(gap * scale);
            return c;
        }

        T Below<T>(T c, Control prev, int gap) where T : Control { return Below(c, prev, gap, scale); }

        T Place<T>(T c, int left, int top, int width = -1, int height = -1) where T : Control
        {
            c.Left = body.Padding.Left + D(left);
            c.Top = body.Padding.Top + D(top);
            if (width >= 0) c.Width = D(width);
            if (height >= 0) c.Height = D(height);
            body.Controls.Add(c);
            return c;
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
                        TryStart(s.Installed.LauncherExe, "learn");
                    Close();
                    break;
            }
        }

        // --- страницы ------------------------------------------------------------

        void PageWelcome()
        {
            SetHeader("Virtual Computer " + BuildVersion.Text, "Учебный виртуальный компьютер для тех, кто учится программировать");
            var about = Para("Virtual Computer — простой компьютер внутри вашего компьютера. У него есть память, экран с "
               + "текстовым и графическим режимами, клавиатура, мышь, звук и диск.\n\n"
               + "Вы пишете обычные программы на Python и шаг за шагом проходите путь от первой буквы на экране "
               + "до своей игры — понимая, как всё устроено внутри.\n\n"
               + "Вместе с программой устанавливаются локальный учебный помощник, уроки, примеры (например, «Змейка»), редактор и документация.", 0);
            var net = Para(s.IsLite
                    ? "Нужные файлы (около 60 МБ) будут скачаны из интернета."
                    : "Интернет для установки не нужен.", 0, 0, Color.DimGray);
            net.Top = about.Bottom + D(18);
            Para("Нажмите «Далее», чтобы продолжить.", 0, 0, Color.DimGray).Top = net.Bottom + D(6);
        }

        void PageAnalysis()
        {
            SetHeader("Проверка компьютера", "Установщик смотрит, что уже есть на компьютере");
            var summary = Para("Проверяю…", 0);
            var details = new TextBox
            {
                Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Both, WordWrap = false,
                BackColor = Color.White, Font = new Font("Consolas", 8.5f), Visible = false,
            };
            Place(details, 0, 0);
            details.Width = BodyWidth;
            var more = Place(new Button { Text = "Подробности", Visible = false, AutoSize = true }, 0, 0);
            more.Click += (o, e) =>
            {
                details.Visible = !details.Visible;
                more.Text = details.Visible ? "Скрыть подробности" : "Подробности";
            };
            Action fill = () =>
            {
                SetText(summary, Summary(s.Report));
                Below(more, summary, 10);
                Below(details, more, 8);
                details.Height = body.ClientSize.Height - body.Padding.Bottom - details.Top;
                details.Text = s.Report.Describe(s.IsLite).Replace("\n", "\r\n");
                more.Visible = true;
            };
            if (s.Report != null) { fill(); return; }
            next.Enabled = back.Enabled = false;
            busy = true;
            Task.Run(() => s.Analyze()).ContinueWith(t =>
            {
                busy = false;
                back.Enabled = true;
                if (t.Exception != null)
                {
                    SetText(summary, "Не удалось проверить компьютер: " + t.Exception.InnerException.Message);
                    return;
                }
                fill();
                next.Enabled = true;
                if (s.IsLite && s.Report.NetworkChecked && !s.Report.NetworkOk)
                    BeginInvoke((Action)(() => OfferFull("Нет доступа к серверам, с которых скачиваются нужные файлы.")));
            }, TaskScheduler.FromCurrentSynchronizationContext());
        }

        /// <summary>Короткий понятный итог проверки (подробности — под кнопкой).</summary>
        string Summary(SystemReport r)
        {
            var lines = new List<string>();
            if (r.Existing != null)
                lines.Add("• Уже установлен Virtual Computer " + r.Existing.Version + " — он будет обновлён, ваши программы сохранятся.");
            var good = r.SuitablePythons.ToList();
            if (good.Count == 0)
                lines.Add("• Будет установлен собственный Python " + s.Payload.PythonVersion + " — ничего дополнительно ставить не нужно.");
            else
                lines.Add("• Найден подходящий Python " + good[0].Version + ". Рекомендуем всё же собственный Python — "
                        + "он не зависит от того, что установлено в системе.");
            if (s.IsLite && r.NetworkChecked)
                lines.Add(r.NetworkOk ? "• Интернет доступен — нужные файлы будут скачаны."
                                      : "• Интернет недоступен — понадобится полный установщик.");
            if (r.FreeBytes > 0 && r.FreeBytes < 500L << 20)
                lines.Add("• Мало места на диске: нужно около 200 МБ.");
            lines.Add("");
            lines.Add("Всё готово к установке.");
            return string.Join("\n", lines);
        }

        void PageMode()
        {
            SetHeader("Python для Virtual Computer", "Virtual Computer работает на языке Python");
            rbOwn = Place(new RadioButton
            {
                Text = "Собственный Python " + s.Payload.PythonVersion + " (рекомендуется)",
                Font = new Font(BaseFont, FontStyle.Bold), Checked = true, AutoSize = true,
            }, 0, 0);
            var ownText = Below(Para("Отдельная копия Python с редактором IDLE внутри папки программы. Ничего не меняет "
               + "в системе и не мешает другим программам.", 0, 20), rbOwn, 2);
            rbExisting = Below(Place(new RadioButton { Text = "Уже установленный Python", Font = new Font(BaseFont, FontStyle.Bold), AutoSize = true }, 0, 0), ownText, 16);
            var existingText = Below(Para("Для Virtual Computer будет создано отдельное окружение — установленные пакеты "
               + "не изменятся.", 0, 20), rbExisting, 2);
            cbPython = Below(Place(new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList }, 20, 0), existingText, 8);
            cbPython.Width = BodyWidth - D(20);
            var info = Below(Para("", 0, 20, Color.DimGray), cbPython, 8);
            var suitable = s.Report.SuitablePythons.ToList();
            foreach (var p in suitable) cbPython.Items.Add(p);
            if (suitable.Count == 0)
            {
                rbExisting.Enabled = cbPython.Enabled = false;
                SetText(info, "Подходящий Python (3.10 или новее, 64 бит) не найден.");
            }
            else
            {
                cbPython.SelectedIndex = 0;
                Action showNotes = () =>
                {
                    var p = cbPython.SelectedItem as PythonInfo;
                    SetText(info, p == null ? "" : string.Join("\n", p.Notes));
                };
                cbPython.SelectedIndexChanged += (o, e) => { showNotes(); rbExisting.Checked = true; };
                showNotes();
            }
            if (s.Options.Mode == "existing" && suitable.Count > 0) rbExisting.Checked = true;
        }

        void PageFolders()
        {
            SetHeader("Папки и ярлыки", "Куда поставить программу и где хранить ваши программы");
            bool allUsers = s.Options.AllUsers || (s.Report.Existing != null && s.Report.Existing.AllUsers);
            string defDir = s.Options.Dir ?? (s.Report.Existing != null ? s.Report.ExistingDir : InstallPlan.DefaultProgramDir(allUsers));
            int browseW = 96, gap = 8;
            int boxW = (int)Math.Round((BodyWidth - D(browseW + gap)) / scale);

            var l1 = Para("Папка программы:", 0);
            tbDir = Below(Place(new TextBox { Text = defDir }, 0, 0, boxW), l1, 4);
            var bDir = Place(new Button { Text = "Обзор…" }, boxW + gap, 0, browseW);
            bDir.Height = tbDir.Height + D(2);
            bDir.Top = tbDir.Top - D(1);
            bDir.Click += (o, e) => Browse(tbDir);
            var l2 = Below(Para("Ваши программы, примеры и уроки (остаются при удалении Virtual Computer):", 0), tbDir, 14);
            tbUser = Below(Place(new TextBox { Text = s.Options.UserDir ?? s.Report.Existing?.ResolveUserDir()
                ?? InstallRecord.DefaultUserDir() }, 0, 0, boxW), l2, 4);
            var bUser = Place(new Button { Text = "Обзор…" }, boxW + gap, 0, browseW);
            bUser.Height = tbUser.Height + D(2);
            bUser.Top = tbUser.Top - D(1);
            bUser.Click += (o, e) => Browse(tbUser);

            chkAllUsers = Below(Place(new CheckBox { Text = "Для всех пользователей компьютера (нужны права администратора)", AutoSize = true, Checked = allUsers }, 0, 0), tbUser, 16);
            chkDesktop = Below(Place(new CheckBox { Text = "Значок на рабочем столе", AutoSize = true, Checked = s.Options.Desktop }, 0, 0), chkAllUsers, 6);
            const string everyUser = "«Документы\\Virtual Computer» каждого пользователя";
            chkAllUsers.CheckedChanged += (o, e) =>
            {
                tbDir.Text = InstallPlan.DefaultProgramDir(chkAllUsers.Checked);
                tbUser.Enabled = bUser.Enabled = !chkAllUsers.Checked;
                tbUser.Text = chkAllUsers.Checked ? everyUser : InstallRecord.DefaultUserDir();
            };
            if (allUsers) { tbUser.Enabled = bUser.Enabled = false; tbUser.Text = everyUser; }
            var menuText = Below(Para("В меню «Пуск» появится одна точка входа: «Virtual Computer» откроет учебный помощник. "
               + "Ярлык на рабочем столе можно включить отдельно.", 0, 0, Color.DimGray), chkDesktop, 16);
            if (s.Report.Existing != null)
                Below(Para("Найдена версия " + s.Report.Existing.Version + ". Она будет заменена, только если оставить ту же папку программы; ваши работы останутся.",
                     0, 0, Color.DarkGreen), menuText, 8);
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
            var selected = Analysis.LoadExisting(dir);
            if (selected == null && Directory.Exists(dir) && Directory.EnumerateFileSystemEntries(dir).Any())
            {
                MessageBox.Show(this, "Папка " + dir + " не пуста. Выберите пустую или новую папку.", Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return false;
            }
            if (selected != null && !Engine.SameDirectory(dir, s.Report.ExistingDir))
            {
                // При выборе другой установленной копии сначала показать её настройки.
                s.Report.Existing = selected;
                s.Report.ExistingDir = selected.ProgramDir;
                chkAllUsers.Checked = selected.AllUsers;
                tbDir.Text = selected.ProgramDir;
                if (!selected.AllUsers) tbUser.Text = selected.ResolveUserDir();
                MessageBox.Show(this, "В выбранной папке найдена версия " + selected.Version +
                    ". Проверьте папку ваших работ и нажмите «Установить» ещё раз для обновления.",
                    Text, MessageBoxButtons.OK, MessageBoxIcon.Information);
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
                ArpKeyName = s.Options.ArpKeyName,
                VsCode = s.Options.VsCode ? s.Report.VsCode : null,
                StartMenuOverride = s.Options.StartMenu,
                RegisterArp = !s.Options.NoArp,
                Quiet = s.Options.Quiet,
            };
            // те же решения — в параметры (для повторного запуска с правами или полного установщика)
            s.Options.Mode = plan.OwnPython ? "own" : "existing";
            s.Options.Python = plan.Existing != null ? plan.Existing.Exe : null;
            s.Options.Dir = plan.ProgramDir;
            s.Options.UserDir = plan.UserDir;
            s.Options.AllUsers = plan.AllUsers;
            s.Options.Desktop = plan.Desktop;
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
                Process.Start(new ProcessStartInfo(Assembly.GetExecutingAssembly().Location, s.Options.ToArgs(false, true))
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
            stage = Place(new Label { Text = "Подготовка…", AutoEllipsis = true }, 0, 0, -1, 22);
            stage.Width = BodyWidth;
            bar = Place(new ProgressBar(), 0, 26, -1, 20);
            bar.Width = BodyWidth;
            logBox = Place(new TextBox
            {
                Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical,
                BackColor = Color.White, Font = new Font("Consolas", 8.5f),
            }, 0, 56);
            logBox.Width = BodyWidth;
            logBox.Height = BodyHeight - D(56);
            Action<string> onLine = text => { if (IsHandleCreated) BeginInvoke((Action)(() => logBox.AppendText(text + "\r\n"))); };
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
            Para(message + "\n\nПодробности в журнале:\n" + logCopy, 0);
            next.Text = "Закрыть";
            next.Enabled = true;
            back.Enabled = false;
            page = 5;
            chkLaunch = null;
        }

        void PageDone()
        {
            SetHeader("Virtual Computer установлен", "Всё готово");
            string user = s.Installed != null ? s.Installed.ResolveUserDir() : "";
            var done = Para("Virtual Computer " + BuildVersion.Text + " установлен.\n\n"
               + "• Откройте меню «Пуск» → «Virtual Computer», чтобы перейти к урокам и программам.\n"
               + "• Ваши программы: " + user + "\n"
               + "• Первое действие — изменить программу в открывшемся учебном помощнике.\n"
               + "• Удалить программу можно в разделе «Установленные приложения» Windows.", 0);
            chkLaunch = Below(Place(new CheckBox { Text = "Открыть учебный помощник", AutoSize = true, Checked = true }, 0, 0), done, 16);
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
