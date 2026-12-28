using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Threading;
using System.Windows.Forms;
using System.Drawing;
using System.Runtime.InteropServices;

[assembly: AssemblyTitle("Teyvat Trail")]
[assembly: AssemblyDescription("Portable Windows exploration companion")]
[assembly: AssemblyProduct("Teyvat Trail")]
[assembly: AssemblyVersion("0.1.0.0")]
[assembly: AssemblyFileVersion("0.1.0.0")]

internal static class TrailLauncher
{
    // The taskbar process owns the Python overlay and every native GPS worker.
    // Terminating the launcher closes the job handle, stopping the entire tree.
    [DllImport("kernel32.dll", SetLastError=true)] static extern IntPtr CreateJobObject(IntPtr attrs, string name);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool SetInformationJobObject(IntPtr job, int cls, IntPtr info, uint len);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool AssignProcessToJobObject(IntPtr job, IntPtr proc);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);
    static IntPtr CreateKillJob(Process child)
    {
        IntPtr job=CreateJobObject(IntPtr.Zero,null);
        if(job==IntPtr.Zero)return job;
        // JOBOBJECT_EXTENDED_LIMIT_INFORMATION, x64. LimitFlags is at offset 16.
        IntPtr info=Marshal.AllocHGlobal(144);
        try {
            for(int i=0;i<144;i++)Marshal.WriteByte(info,i,0);
            Marshal.WriteInt32(info,16,0x2000); // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if(!SetInformationJobObject(job,9,info,144)||!AssignProcessToJobObject(job,child.Handle)) { CloseHandle(job);return IntPtr.Zero; }
            return job;
        } finally {Marshal.FreeHGlobal(info);}
    }
    static void RunTaskbar(Process child,string exe)
    {
        using(var form=new Form())
        {
            form.Text="Teyvat Trail";form.Icon=Icon.ExtractAssociatedIcon(exe);form.ShowInTaskbar=true;
            form.StartPosition=FormStartPosition.CenterScreen;form.FormBorderStyle=FormBorderStyle.FixedSingle;
            form.MaximizeBox=false;form.ClientSize=new Size(340,192);form.BackColor=Color.FromArgb(37,46,64);form.ForeColor=Color.FromArgb(247,238,219);
            form.Font=new Font("Segoe UI",10);form.WindowState=FormWindowState.Minimized;
            var icon=new PictureBox(){Image=form.Icon.ToBitmap(),Location=new Point(20,20),Size=new Size(48,48),SizeMode=PictureBoxSizeMode.Zoom};form.Controls.Add(icon);
            var title=new Label(){Text="Teyvat Trail",Font=new Font("Segoe UI",16,FontStyle.Bold),Location=new Point(80,19),AutoSize=true};form.Controls.Add(title);
            var status=new Label(){Text="Overlay running",ForeColor=Color.FromArgb(131,207,199),Location=new Point(82,51),AutoSize=true};form.Controls.Add(status);
            var hint=new Label(){Text="Alt+0 in Genshin opens overlay settings.",Location=new Point(21,88),AutoSize=true};form.Controls.Add(hint);
            var minimize=new Button(){Text="Minimize",Location=new Point(20,132),Size=new Size(135,38),FlatStyle=FlatStyle.Flat,ForeColor=Color.FromArgb(247,238,219),BackColor=Color.FromArgb(56,70,90)};
            var exit=new Button(){Text="Exit tracker",Location=new Point(170,132),Size=new Size(150,38),FlatStyle=FlatStyle.Flat,ForeColor=Color.FromArgb(37,46,64),BackColor=Color.FromArgb(233,208,154)};
            minimize.Click+=(sender,e)=>form.WindowState=FormWindowState.Minimized;exit.Click+=(sender,e)=>form.Close();form.Controls.Add(minimize);form.Controls.Add(exit);
            using(var timer=new System.Windows.Forms.Timer()) { timer.Interval=300;timer.Tick+=(sender,e)=>{if(child.HasExited)form.Close();};timer.Start();Application.Run(form); }
        }
    }
    [STAThread]
    private static int Main(string[] args)
    {
        bool test = Array.IndexOf(args, "--self-test") >= 0;
        try
        {
            string exe = Assembly.GetExecutingAssembly().Location;
            string home = Path.GetDirectoryName(exe);
            string profile = Path.Combine(home, "TeyvatTrail-user");
            Directory.CreateDirectory(profile);
            string version;
            using (var sha = SHA256.Create())
            using (var data = Assembly.GetExecutingAssembly().GetManifestResourceStream("TeyvatTrail.payload"))
                version = BitConverter.ToString(sha.ComputeHash(data)).Replace("-", "").Substring(0, 16).ToLowerInvariant();
            string cache = Path.Combine(home, "TeyvatTrail.runtime", version);
            string ready = Path.Combine(cache, ".complete");
            using (var mutex = new Mutex(false, @"Local\TeyvatTrail-" + version))
            {
                if (!mutex.WaitOne(TimeSpan.FromMinutes(2))) throw new TimeoutException("Runtime extraction is busy.");
                try
                {
                    if (!File.Exists(ready))
                    {
                        Directory.CreateDirectory(cache);
                        string prefix = Path.GetFullPath(cache) + Path.DirectorySeparatorChar;
                        using (var data = Assembly.GetExecutingAssembly().GetManifestResourceStream("TeyvatTrail.payload"))
                        using (var zip = new ZipArchive(data, ZipArchiveMode.Read))
                        {
                            foreach (var entry in zip.Entries)
                            {
                                if (String.IsNullOrEmpty(entry.Name)) continue;
                                string dest = Path.GetFullPath(Path.Combine(cache, entry.FullName));
                                if (!dest.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException("Unsafe embedded path.");
                                Directory.CreateDirectory(Path.GetDirectoryName(dest));
                                using (var source = entry.Open())
                                using (var output = new FileStream(dest, FileMode.Create, FileAccess.Write))
                                    source.CopyTo(output);
                            }
                        }
                        File.WriteAllText(ready, version);
                    }
                }
                finally { mutex.ReleaseMutex(); }
            }
            string app = Path.Combine(cache, "app");
            string python = Path.Combine(cache, "python");
            var info = new ProcessStartInfo();
            info.FileName = Path.Combine(python, test ? "python.exe" : "pythonw.exe");
            info.Arguments = "-E -s \"" + Path.Combine(app, "main.py") + "\"" + (test ? " --self-test" : "");
            info.WorkingDirectory = app;
            info.UseShellExecute = false;
            info.CreateNoWindow = test;
            info.EnvironmentVariables["TEYVAT_TRAIL_USER_DIR"] = profile;
            if(!test)info.EnvironmentVariables["TEYVAT_TRAIL_PARENT_PID"]=Process.GetCurrentProcess().Id.ToString();
            info.EnvironmentVariables["TCL_LIBRARY"] = Path.Combine(python, "tcl", "tcl8.6");
            info.EnvironmentVariables["TK_LIBRARY"] = Path.Combine(python, "tcl", "tk8.6");
            if (test)
            {
                info.RedirectStandardOutput = true;
                info.RedirectStandardError = true;
                using (var proc = Process.Start(info))
                {
                    string stdout = proc.StandardOutput.ReadToEnd();
                    string stderr = proc.StandardError.ReadToEnd();
                    proc.WaitForExit();
                    File.WriteAllText(Path.Combine(profile,"self-test.log"), stdout + Environment.NewLine + stderr);
                    return proc.ExitCode;
                }
            }
            using (var proc = Process.Start(info))
            {
                IntPtr job=CreateKillJob(proc);
                try { RunTaskbar(proc,exe);
                    if(proc.HasExited && proc.ExitCode!=0)
                        File.AppendAllText(Path.Combine(profile,"launch.log"),DateTime.Now.ToString("o")+" Worker exited unexpectedly: 0x"+unchecked((uint)proc.ExitCode).ToString("X8")+Environment.NewLine);
                }
                finally {
                    if(job!=IntPtr.Zero)CloseHandle(job);
                    else if(!proc.HasExited)proc.Kill();
                }
                proc.WaitForExit();return 0;
            }
        }
        catch (Exception e)
        {
            try { File.WriteAllText(Path.Combine(Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location),"TeyvatTrail-error.log"),e.ToString()); } catch {}
            if (!test) MessageBox.Show(e.Message, "Teyvat Trail", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
