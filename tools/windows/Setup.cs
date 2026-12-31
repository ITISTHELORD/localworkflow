// Standalone per-user setup. The compiler embeds a pinned, hashed ZIP.
using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyTitle("LocalWorkflow Setup")]
[assembly: AssemblyDescription("Offline setup for LocalWorkflow on Windows x64")]
[assembly: AssemblyCompany("ITISTHELORD")]
[assembly: AssemblyVersion("5.1.0.0")]
[assembly: AssemblyFileVersion("5.1.0.0")]

internal static class Package {
    public const string Version = "5.1.0";
    public const string Leaf = "LocalWorkflow-" + Version;

    static string Hash(Stream stream) {
        using (var h = SHA256.Create())
            return BitConverter.ToString(h.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
    }

    static void Extract(string stage) {
        string prefix = Path.GetFullPath(stage) + Path.DirectorySeparatorChar;
        using (var zip = Assembly.GetExecutingAssembly().GetManifestResourceStream("Payload.zip")) {
            if (zip == null || Hash(zip) != Expected.Digest)
                throw new InvalidDataException("The package checksum failed. Download a fresh copy from the release.");
            zip.Position = 0;
            using (var archive = new ZipArchive(zip, ZipArchiveMode.Read)) {
                foreach (var item in archive.Entries) {
                    if (item.FullName.IndexOf(':') >= 0 || item.FullName.IndexOf('\\') >= 0 ||
                        item.FullName.Split('/').Any(s => s == "" || s == ".." || s == "."))
                        throw new InvalidDataException("Invalid package path.");
                    string dest = Path.GetFullPath(Path.Combine(stage, item.FullName));
                    if (!dest.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidDataException("Invalid package path.");
                    Directory.CreateDirectory(Path.GetDirectoryName(dest));
                    using (var input = item.Open())
                    using (var output = new FileStream(dest, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                        input.CopyTo(output);
                    using (var input = item.Open())
                    using (var copy = File.OpenRead(dest))
                        if (Hash(input) != Hash(copy)) throw new IOException("An extracted file did not verify.");
                }
            }
        }
    }

    static void SelfTest(string stage) {
        var start = new ProcessStartInfo(Path.Combine(stage, @"runtime\python.exe"),
            "-I -B -X utf8 flow.py codex --check");
        start.WorkingDirectory = stage;
        start.UseShellExecute = false;
        start.CreateNoWindow = true;
        start.RedirectStandardOutput = true;
        start.RedirectStandardError = true;
        start.EnvironmentVariables["LW_INTERNAL_BENCH"] = "1";
        start.EnvironmentVariables.Remove("LW_V4_FALLBACK");
        start.EnvironmentVariables.Remove("LW_RAW");
        using (var proc = Process.Start(start)) {
            var stdout = proc.StandardOutput.ReadToEndAsync();
            var stderr = proc.StandardError.ReadToEndAsync();
            if (!proc.WaitForExit(90000)) {
                proc.Kill();
                proc.WaitForExit();
                throw new IOException("The local self-test timed out.");
            }
            Task.WaitAll(stdout, stderr);
            if (proc.ExitCode != 0 || !stdout.Result.Contains("delivery_total") ||
                !stdout.Result.Contains("o200k_base") || !stdout.Result.Contains("recalled tokens"))
                throw new IOException("Local search or token measurement failed the self-test. Check Windows x64 support and free space.");
        }
    }

    public static string Install(string parent, bool meter) {
        if (!Environment.Is64BitOperatingSystem || !Environment.Is64BitProcess ||
            !String.Equals(Environment.GetEnvironmentVariable("PROCESSOR_ARCHITECTURE"), "AMD64", StringComparison.OrdinalIgnoreCase))
            throw new PlatformNotSupportedException("This build requires Windows x64.");
        if (String.IsNullOrWhiteSpace(parent) || !Path.IsPathRooted(parent) || parent.StartsWith(@"\\"))
            throw new IOException("Choose a local folder.");
        parent = Path.GetFullPath(parent);
        if (new DriveInfo(Path.GetPathRoot(parent)).DriveType != DriveType.Fixed)
            throw new IOException("Choose a folder on a local fixed drive.");
        var target = Path.Combine(parent, Leaf);
        if (target.Length > 165) throw new IOException("Choose a shorter folder path.");
        if (Directory.Exists(target) || File.Exists(target))
            throw new IOException("That version is already present. Choose another parent folder to keep both copies.");
        Directory.CreateDirectory(parent);
        string stage = Path.Combine(parent, ".lw-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(stage);
        try {
            Extract(stage);
            if (meter) {
                var sample = File.ReadAllText(Path.Combine(stage,"settings.example.json"));
                string settings = sample.Replace("\"measure_tokens\": false", "\"measure_tokens\": true");
                if (settings == sample) throw new InvalidDataException("Unexpected configuration format.");
                File.WriteAllText(Path.Combine(stage,"settings.json"), settings);
            }
            SelfTest(stage);
            Directory.Move(stage, target);
            return target;
        } finally {
            // Only our freshly allocated staging folder. Never remove an existing installation.
            if (Directory.Exists(stage) && (File.GetAttributes(stage) & FileAttributes.ReparsePoint) == 0)
                Directory.Delete(stage, true);
        }
    }

    public static void Shortcut(string target) {
        var desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
        string link = Path.Combine(desktop, "LocalWorkflow " + Version + ".lnk");
        if (File.Exists(link) || Directory.Exists(link)) throw new IOException("A desktop shortcut with that name already exists.");
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic shortcut = shell.CreateShortcut(link);
        shortcut.TargetPath = Path.Combine(target, @"runtime\pythonw.exe");
        shortcut.WorkingDirectory = target;
        shortcut.Arguments = "-I -B -X utf8 dashboard.py";
        shortcut.Description = "Open the LocalWorkflow dashboard";
        shortcut.IconLocation = Path.Combine(target, "LocalWorkflow.ico");
        shortcut.Save();
    }
}

internal sealed class Wizard : Form {
    static readonly Color Ink = Color.FromArgb(21, 37, 55);
    static readonly Color Muted = Color.FromArgb(66, 86, 107);
    static readonly Color Teal = Color.FromArgb(0, 111, 98);
    static readonly Color Mint = Color.FromArgb(111, 232, 199);
    readonly Panel rail = new Panel();
    readonly Panel body = new Panel();
    readonly string basePath = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
    string parent, installed;
    int step;
    bool busy;
    readonly bool preview;
    static Font Face(float size, bool bold) {
        return new Font("Segoe UI",size,bold ? FontStyle.Bold : FontStyle.Regular,GraphicsUnit.Point);
    }
    public Wizard(bool sample) {
        preview = sample;
        Text = "LocalWorkflow Setup";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        AutoScaleDimensions = new SizeF(96,96);
        AutoScaleMode = AutoScaleMode.Dpi;
        MaximizeBox = false;
        FormBorderStyle = FormBorderStyle.FixedSingle;
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(756,486);
        BackColor = Color.White;
        rail.SetBounds(0,0,222,486);
        rail.BackColor = Ink;
        rail.Paint += DrawRail;
        body.SetBounds(222,0,534,486);
        Controls.AddRange(new Control[]{rail,body});
        parent = sample ? @"C:\Local tools" : Path.Combine(basePath,"Programs");
        Welcome();
    }
    void DrawRail(object sender, PaintEventArgs e) {
        Graphics g = e.Graphics;
        float s = rail.Width/222f;
        g.ScaleTransform(s,s);
        g.SmoothingMode = SmoothingMode.AntiAlias;
        using (var brush = new SolidBrush(Mint))
        using (var quiet = new SolidBrush(Color.FromArgb(164,184,199)))
        using (var pen = new Pen(Mint,3))
        using (var muted = new Pen(Color.FromArgb(56,76,95),2))
        using (var regular = new Font("Segoe UI",14,FontStyle.Regular,GraphicsUnit.Pixel))
        using (var strong = new Font("Segoe UI",21,FontStyle.Bold,GraphicsUnit.Pixel)) {
            g.DrawLines(pen, new Point[]{new Point(30,35),new Point(30,61),new Point(64,61)});
            g.DrawLines(pen, new Point[]{new Point(30,47),new Point(48,47),new Point(58,36)});
            foreach(var p in new[]{new Point(30,35),new Point(58,36),new Point(64,61)})
                g.FillEllipse(brush,p.X-5,p.Y-5,10,10);
            g.DrawString("LocalWorkflow",strong,Brushes.White,24,81);
            g.DrawString("Windows x64   /   "+Package.Version,regular,quiet,25,114);
            string[] labels={"Welcome","Installation","Get started"};
            g.DrawLine(muted,37,200,37,304);
            for(int i=0;i<3;i++) {
                int y=201+50*i;
                g.FillEllipse(i<=step?brush:quiet,31,y-6,12,12);
                g.DrawString(labels[i],regular,i==step?Brushes.White:quiet,55,y-11);
            }
            g.DrawString("Offline setup",regular,brush,25,429);
            g.DrawString("No admin access needed",regular,quiet,25,450);
        }
    }
    T Add<T>(T c,int x,int y,int w,int h) where T:Control {
        float s=body.Width/534f;
        c.SetBounds((int)(x*s),(int)(y*s),(int)(w*s),(int)(h*s));
        body.Controls.Add(c);
        return c;
    }
    Label Words(string text,int y,int h,float size=10,bool bold=false) {
        return Add(new Label{Text=text,UseMnemonic=false,Font=Face(size,bold),ForeColor=bold?Ink:Muted},33,y,470,h);
    }
    Button ActionButton(string title,int x,int y,int w,bool primary,EventHandler click) {
        var b = new Button{Text=title,FlatStyle=FlatStyle.Flat,Font=Face(10,true),
            BackColor=primary?Teal:Color.FromArgb(239,244,248),ForeColor=primary?Color.White:Ink,
            Cursor=Cursors.Hand};
        b.FlatAppearance.BorderSize=0;
        b.Click+=click;
        return Add(b,x,y,w,40);
    }
    void Page(int n,string title) {
        step=n;
        AcceptButton=null;
        while(body.Controls.Count>0) body.Controls[0].Dispose();
        rail.Invalidate();
        Words(title,28,49,19,true);
    }
    void Welcome() {
        Page(0,"Set up LocalWorkflow");
        Words("Find a symbol, check the source and keep long test output manageable. Everything in this setup runs on this PC.",89,65,11);
        Words("Included in this version",170,32,12,true);
        Words("•   Rust file inventory and offline token counts\n•   A private Python runtime and a local dashboard\n•   Six examples with diagnostics and recovery",209,93,10.5f);
        Words("Your existing installation, project settings and Codex instructions stay in place. Setup adds no startup tasks.",319,69);
        ActionButton("Cancel",33,413,97,false,delegate{Close();});
        AcceptButton=ActionButton("Continue  →",355,413,146,true,delegate{Options();});
    }
    void Options() {
        Page(1,"Choose your setup");
        Words("Install a separate copy for this Windows account.",83,42);
        Words("Installation folder",128,26,10,true);
        var path=Add(new TextBox{ReadOnly=true,Font=Face(9,false),AccessibleName="Installation folder"},33,164,353,34);
        path.Text=Path.Combine(parent,Package.Leaf);
        ActionButton("Browse…",396,156,105,false,delegate {
            using(var folder=new FolderBrowserDialog{Description="Choose a local parent folder"}) {
                if(folder.ShowDialog(this)==DialogResult.OK) {
                    parent=folder.SelectedPath;
                    path.Text=Path.Combine(parent,Package.Leaf);
                }
            }
        });
        var measure=Add(new CheckBox{Text="Count tokens on every run and compact command",Font=Face(10,true),ForeColor=Ink},33,213,471,35);
        Words("Adds processing time. Only totals and temporary receipt hashes go to the meter. Chat usage import stays off.",253,57);
        var shortcut=Add(new CheckBox{Text="Create a desktop shortcut for the dashboard",Font=Face(10,true),ForeColor=Ink},33,314,470,32);
        Words("Install without selecting either option to keep both off.",357,43,9.5f);
        ActionButton("Back",33,413,97,false,delegate{Welcome();});
        AcceptButton=ActionButton("Install",355,413,146,true,delegate{DoInstall(measure.Checked,shortcut.Checked);});
    }
    async void DoInstall(bool meter,bool shortcut) {
        busy=true;
        Page(1,"Setting up LocalWorkflow");
        Words("Verifying files and testing search and token counts on a disposable project.",98,74,11);
        Add(new ProgressBar{Style=ProgressBarStyle.Marquee,MarqueeAnimationSpeed=24},33,184,465,9);
        try {
            installed=await Task.Run(()=>Package.Install(parent,meter));
        } catch(Exception e) {
            MessageBox.Show(this,e.Message,"Setup could not finish",MessageBoxButtons.OK,MessageBoxIcon.Warning);
            Options();
            return;
        } finally {busy=false;}
        if(shortcut) {
            try {Package.Shortcut(installed);}
            catch(Exception e) {MessageBox.Show(this,"Installed successfully. Shortcut skipped. "+e.Message);}
        }
        Done();
    }
    void Open(string path) {
        try {Process.Start(new ProcessStartInfo(path){UseShellExecute=true});}
        catch(Exception e) { MessageBox.Show(this,e.Message,"Could not open this item"); }
    }
    void Done() {
        Page(2,"LocalWorkflow is ready");
        Words("The package passed its file checks and the example project returned the expected match.",90,67,11);
        Words("Try a first search",174,32,12,true);
        Words("Open the folder in PowerShell and run this command.",211,43);
        Add(new TextBox{Text=@".\LocalWorkflow.cmd codex --check",ReadOnly=true,AccessibleName="Demo command",Font=new Font("Consolas",11)},33,257,461,35);
        Words("The quick start shows how to use it from Codex. You choose whether to add any project instructions.",314,65);
        ActionButton("Close",33,413,80,false,delegate{Close();});
        ActionButton("Open folder",157,413,137,false,delegate{Open(installed);});
        AcceptButton=ActionButton("Open quick start",304,413,197,true,delegate{Open(Path.Combine(installed,"Welcome.html"));});
    }
    protected override void OnFormClosing(FormClosingEventArgs e) {
        if(busy)e.Cancel=true;
        base.OnFormClosing(e);
    }
    void RenderPage(string path) {
        PerformLayout();
        Application.DoEvents();
        using (var img=new Bitmap(ClientSize.Width, ClientSize.Height)) {
            rail.DrawToBitmap(img,rail.Bounds);
            body.DrawToBitmap(img,body.Bounds);
            img.Save(path,System.Drawing.Imaging.ImageFormat.Png);
        }
    }
    internal void Render(string path) {
        if(!preview) throw new InvalidOperationException();
        ShowInTaskbar=false;
        Opacity=0;
        Show();
        RenderPage(path+".welcome.png");
        Options();
        RenderPage(path);
        Done();
        RenderPage(path+".ready.png");
        Hide();
    }
    [STAThread]
    static int Main(string[] args) {
        try {
            if(args.Length==2 && args[0]=="--verify") {Package.Install(args[1],false);return 0;}
            if(args.Length==2 && args[0]=="--verify-metered") {Package.Install(args[1],true);return 0;}
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            if(args.Length==2 && args[0]=="--preview") {
                using(var wizard=new Wizard(true)) wizard.Render(args[1]);
                return 0;
            }
            if(args.Length!=0)return 2;
            Application.Run(new Wizard(false));
            return 0;
        } catch(Exception e) {
            if(args.Length==0) MessageBox.Show(e.Message,"LocalWorkflow Setup");
            else Console.Error.WriteLine(e.Message);
            return 1;
        }
    }
}
