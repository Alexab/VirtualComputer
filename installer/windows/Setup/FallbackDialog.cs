using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace VirtualComputer.Setup
{
    /// <summary>
    /// Lite-установщик не смог скачать файлы: предложить полный установщик.
    /// 1) скачать его и запустить с теми же параметрами; 2) открыть страницу загрузки в браузере;
    /// 3) указать уже скачанный файл. FullInstaller — путь к проверенному полному установщику.
    /// </summary>
    internal sealed class FallbackDialog : Form
    {
        readonly Session s;
        readonly Label status;
        readonly ProgressBar bar;
        readonly Button bDownload, bBrowser, bFile, bCancel;
        CancellationTokenSource cts;
        public string FullInstaller;

        public FallbackDialog(Session session, string reason)
        {
            s = session;
            Text = "Не удалось скачать";
            Font = new Font("Segoe UI", 9f);
            AutoScaleMode = AutoScaleMode.Dpi;
            AutoScaleDimensions = new SizeF(96f, 96f);
            ClientSize = new Size(560, 300);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = MinimizeBox = false;
            StartPosition = FormStartPosition.CenterParent;

            var text = new Label
            {
                Left = 16, Top = 14, Width = 528, Height = 120,
                Text = reason + "\n\nПолный установщик (около 100 МБ) содержит всё нужное и работает без интернета. "
                     + "Его можно скачать отсюда, в браузере или принести на флешке.",
            };
            status = new Label { Left = 16, Top = 140, Width = 528, Height = 20, ForeColor = Color.DimGray };
            bar = new ProgressBar { Left = 16, Top = 164, Width = 528, Height = 16, Visible = false };
            bDownload = new Button { Text = "Скачать полный установщик", Left = 16, Top = 196, Width = 528, Height = 28 };
            bBrowser = new Button { Text = "Открыть страницу загрузки в браузере", Left = 16, Top = 230, Width = 260, Height = 28 };
            bFile = new Button { Text = "Указать скачанный файл…", Left = 284, Top = 230, Width = 260, Height = 28 };
            bCancel = new Button { Text = "Отмена", Left = 444, Top = 264, Width = 100, Height = 28, DialogResult = DialogResult.Cancel };
            Controls.AddRange(new Control[] { text, status, bar, bDownload, bBrowser, bFile, bCancel });
            CancelButton = bCancel;
            bDownload.Click += (o, e) => Download();
            bBrowser.Click += (o, e) => OpenPage();
            bFile.Click += (o, e) => PickFile();
            FormClosing += (o, e) => { if (cts != null) cts.Cancel(); };
        }

        void Download()
        {
            SetBusy(true);
            bar.Visible = true;
            status.Text = "Скачиваю " + s.Payload.FullInstallerFile + "…";
            cts = new CancellationTokenSource();
            var token = cts.Token;
            Task.Run(() => s.DownloadFull((done, total) => BeginInvoke((Action)(() =>
            {
                if (total > 0) bar.Value = (int)Math.Min(100, 100 * done / total);
                status.Text = "Скачано " + (done >> 20) + (total > 0 ? " из " + (total >> 20) : "") + " МБ";
            })), token), token).ContinueWith(t =>
            {
                cts = null;
                SetBusy(false);
                if (t.IsCanceled) return;
                if (t.Exception != null)
                {
                    status.Text = "";
                    bar.Visible = false;
                    MessageBox.Show(this, "Полный установщик тоже не скачался:\n" + t.Exception.InnerException.Message
                        + "\n\nОткройте страницу загрузки в браузере или принесите файл на флешке.",
                        Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    return;
                }
                FullInstaller = t.Result;
                DialogResult = DialogResult.OK;
            }, TaskScheduler.FromCurrentSynchronizationContext());
        }

        void OpenPage()
        {
            try { Process.Start(new ProcessStartInfo(s.Payload.ReleasePage) { UseShellExecute = true }); }
            catch (Exception e) { MessageBox.Show(this, e.Message, Text); }
            status.Text = "Скачайте " + s.Payload.FullInstallerFile + " и нажмите «Указать скачанный файл…»";
        }

        void PickFile()
        {
            using (var d = new OpenFileDialog
            {
                Filter = "Установщик Virtual Computer|VirtualComputerSetup*.exe|Все программы|*.exe",
                Title = "Полный установщик Virtual Computer",
            })
            {
                if (d.ShowDialog(this) != DialogResult.OK) return;
                string error;
                if (!s.CheckFullFile(d.FileName, out error))
                {
                    MessageBox.Show(this, error, Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    return;
                }
                FullInstaller = d.FileName;
                DialogResult = DialogResult.OK;
            }
        }

        void SetBusy(bool on)
        {
            bDownload.Enabled = bBrowser.Enabled = bFile.Enabled = !on;
        }
    }
}
